#!/usr/bin/env python3
"""Mesures de performance réelles sur une API BizSense isolée.

Mesure la latence (p50/p95/p99) des lectures courantes et vérifie la cohérence
financière sous écritures concurrentes. Aucune donnée réelle : la cible doit
être une instance locale avec un commerce de démonstration.

Usage :
    python scripts/bench_api.py --base-url http://127.0.0.1:8011 \
        --email demo@bizsense.example --password 'DemoBizSense2026!'

Les chiffres sont ceux de la machine locale ; ils ne préjugent pas de la
production (réseau, Neon, taille de la base).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx


def percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(ratio * (len(ordered) - 1))))
    return ordered[index]


def summarize(name: str, latencies: list[float], errors: int) -> dict:
    return {
        "endpoint": name,
        "requests": len(latencies),
        "errors": errors,
        "p50_ms": round(percentile(latencies, 0.50), 1),
        "p95_ms": round(percentile(latencies, 0.95), 1),
        "p99_ms": round(percentile(latencies, 0.99), 1),
        "mean_ms": round(statistics.fmean(latencies), 1) if latencies else 0.0,
    }


def login(client: httpx.Client, email: str, password: str) -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    response.raise_for_status()
    return response.json()["access_token"]


def business_id(client: httpx.Client, headers: dict) -> str:
    response = client.get("/api/auth/me", headers=headers)
    response.raise_for_status()
    ids = response.json().get("business_ids") or []
    if not ids:
        raise SystemExit("Aucun commerce associé au compte de test.")
    return ids[0]


def measure(client: httpx.Client, headers: dict, path: str, iterations: int) -> tuple[list[float], int]:
    latencies: list[float] = []
    errors = 0
    for _ in range(iterations):
        started = time.perf_counter()
        try:
            response = client.get(path, headers=headers)
            if response.status_code >= 400:
                errors += 1
        except httpx.HTTPError:
            errors += 1
        latencies.append((time.perf_counter() - started) * 1000)
    return latencies, errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8011")
    parser.add_argument("--email", default="demo@bizsense.example")
    parser.add_argument("--password", default="DemoBizSense2026!")
    parser.add_argument("--iterations", type=int, default=120)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--writes", type=int, default=20)
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url, timeout=30.0) as client:
        token = login(client, args.email, args.password)
        headers = {"Authorization": f"Bearer {token}"}
        bid = business_id(client, headers)
        scope = f"?business_id={bid}"

        # Échauffement : évite de mesurer la compilation des premières requêtes.
        for path in ("/api/transactions", "/api/reports/weekly-summary", "/api/receivables"):
            client.get(path + scope, headers=headers)

        report = []
        for name, path in (
            ("GET /api/transactions", "/api/transactions" + scope),
            ("GET /api/reports/weekly-summary", "/api/reports/weekly-summary" + scope),
            ("GET /api/receivables", "/api/receivables" + scope),
            ("GET /api/financial-accounts", "/api/financial-accounts" + scope),
        ):
            latencies, errors = measure(client, headers, path, args.iterations)
            report.append(summarize(name, latencies, errors))

        # Lecture concurrente : plusieurs commerçants simulés sur les mêmes
        # endpoints, sans écriture.
        concurrent: list[float] = []
        concurrent_errors = 0

        def read_once(_: int) -> tuple[float, int]:
            started = time.perf_counter()
            try:
                response = client.get("/api/transactions" + scope, headers=headers)
                return (time.perf_counter() - started) * 1000, 0 if response.status_code < 400 else 1
            except httpx.HTTPError:
                return (time.perf_counter() - started) * 1000, 1

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for latency, error in pool.map(read_once, range(args.iterations)):
                concurrent.append(latency)
                concurrent_errors += error
        report.append(
            summarize(
                f"GET /api/transactions x{args.workers} concurrents",
                concurrent,
                concurrent_errors,
            )
        )

        # Écritures concurrentes : chaque vente doit être enregistrée une seule
        # fois, avec sa propre clé d'idempotence.
        before = client.get("/api/financial-accounts" + scope, headers=headers).json()
        start_balance = sum(
            account.get("current_balance", 0)
            for account in (before if isinstance(before, list) else before.get("items", []))
        )

        amount = 100
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")

        def sell(index: int) -> int:
            response = client.post(
                "/api/transactions" + scope,
                headers={
                    **headers,
                    "Idempotency-Key": f"bench-{stamp}-{index}",
                },
                json={
                    "transaction_type": "cash_sale",
                    "amount": amount,
                    "currency": "XOF",
                    "payment_method": "cash",
                    "description": f"Mesure de charge {index}",
                },
            )
            return response.status_code

        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            statuses = list(pool.map(sell, range(args.writes)))
        elapsed = time.perf_counter() - started

        after = client.get("/api/financial-accounts" + scope, headers=headers).json()
        end_balance = sum(
            account.get("current_balance", 0)
            for account in (after if isinstance(after, list) else after.get("items", []))
        )
        created = sum(1 for status in statuses if status in (200, 201))

        print(json.dumps(
            {
                "base_url": args.base_url,
                "reads": report,
                "writes": {
                    "concurrent_writes": args.writes,
                    "workers": args.workers,
                    "elapsed_s": round(elapsed, 2),
                    "writes_per_second": round(args.writes / elapsed, 1) if elapsed else None,
                    "created": created,
                    "statuses": sorted(set(statuses)),
                    "balance_before": start_balance,
                    "balance_after": end_balance,
                    "expected_delta": created * amount,
                    "actual_delta": end_balance - start_balance,
                    "consistent": (end_balance - start_balance) == created * amount,
                },
            },
            indent=2,
            ensure_ascii=False,
        ))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
