#!/usr/bin/env python3
"""Garde au plus 12 enregistrements de déploiement GitHub.

Conserve les 10 plus récents + le dernier déploiement de chaque
environnement (pour ne jamais casser le pointeur « courant » d'un
environnement). Les autres sont d'abord passés au statut `inactive`
(exigence GitHub : un déploiement actif ne peut pas être supprimé),
puis supprimés.

Usage :
    GH_TOKEN=... python3 cleanup_deployments.py [--dry-run] [--keep-total 12]

Variables : GH_TOKEN ou GITHUB_TOKEN (obligatoire hors dry-run lecture),
REPO ou GITHUB_REPOSITORY (défaut : sibirinestor/BizSense-AI).
Aucun service externe n'est touché : seuls les enregistrements
GitHub sont supprimés, jamais les environnements ni les services.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
KEEP_TOTAL = 12


def api(method: str, path: str, token: str, payload: dict | None = None):
    url = f"{API}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode()
            return resp.status, json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        return exc.code, body[:300]


def list_all_deployments(repo: str, token: str) -> list[dict]:
    deployments: list[dict] = []
    page = 1
    while True:
        status, body = api("GET", f"/repos/{repo}/deployments?per_page=100&page={page}", token)
        if status != 200 or not isinstance(body, list):
            raise SystemExit(f"Liste des déploiements impossible (HTTP {status}) : {body}")
        deployments.extend(body)
        if len(body) < 100:
            return deployments
        page += 1


def plan_keep(deployments: list[dict]) -> tuple[set[int], list[dict]]:
    ordered = sorted(deployments, key=lambda d: (d["created_at"], d["id"]), reverse=True)
    keep: set[int] = {d["id"] for d in ordered[:10]}
    latest_per_env: dict[str, int] = {}
    for dep in ordered:
        latest_per_env.setdefault(dep["environment"], dep["id"])
    keep.update(latest_per_env.values())
    # Plafond dur : si les derniers par environnement dépassent le total,
    # on garde les plus récents jusqu'au plafond (les environnements
    # concernés repartiront au prochain déploiement réel).
    if len(keep) > KEEP_TOTAL:
        keep = {d["id"] for d in ordered[:KEEP_TOTAL]}
    delete = [d for d in ordered if d["id"] not in keep]
    return keep, delete


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    repo = os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or "sibirinestor/BizSense-AI"
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if not token and not dry_run:
        print("GH_TOKEN/GITHUB_TOKEN manquant", file=sys.stderr)
        return 2

    deployments = list_all_deployments(repo, token)
    keep, delete = plan_keep(deployments)
    print(f"Déploiements GitHub : {len(deployments)} (conservés : {len(keep)}, à supprimer : {len(delete)})")
    for dep in deployments:
        marker = "KEEP" if dep["id"] in keep else "DEL "
        print(f"  {marker} {dep['id']}  {dep['environment']}  {dep['created_at']}")

    if dry_run:
        print("Dry-run : aucune suppression.")
        return 0

    failures = 0
    for dep in delete:
        dep_id = dep["id"]
        status, body = api("POST", f"/repos/{repo}/deployments/{dep_id}/statuses", token, {"state": "inactive"})
        if status not in (200, 201):
            failures += 1
            print(f"Échec statut inactive {dep_id} (HTTP {status}) : {body}")
            continue
        status, body = api("DELETE", f"/repos/{repo}/deployments/{dep_id}", token)
        if status not in (200, 204):
            failures += 1
            print(f"Échec suppression {dep_id} (HTTP {status}) : {body}")
    print(f"Nettoyage terminé : {len(delete) - failures}/{len(delete)} supprimés, {failures} échec(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
