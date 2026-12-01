#!/usr/bin/env python3
"""Vérifie une instance BizSense sans jamais afficher la valeur d'un secret.

Exemples :
    python scripts/verify_production.py
    BIZSENSE_URL=https://bizsense-backend.onrender.com \
    WHATSAPP_VERIFY_TOKEN=... WHATSAPP_APP_SECRET=... \
    python scripts/verify_production.py

Les contrôles qui nécessitent un secret sont ignorés proprement s'il est absent.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys

import httpx

DEFAULT_URL = "https://bizsense-backend.onrender.com"
TIMEOUT = 30.0


class Report:
    def __init__(self) -> None:
        self.failures = 0
        self.skipped = 0

    def ok(self, label: str, detail: str = "") -> None:
        print(f"[OK]   {label}" + (f" — {detail}" if detail else ""))

    def fail(self, label: str, detail: str = "") -> None:
        self.failures += 1
        print(f"[FAIL] {label}" + (f" — {detail}" if detail else ""))

    def skip(self, label: str, reason: str) -> None:
        self.skipped += 1
        print(f"[SKIP] {label} — {reason}")


def _get(client: httpx.Client, url: str, **kwargs) -> httpx.Response:
    return client.get(url, timeout=TIMEOUT, **kwargs)


def check_health(client: httpx.Client, base: str, report: Report) -> None:
    response = _get(client, f"{base}/health")
    if response.status_code == 200 and response.json().get("status") == "ok":
        report.ok("/health")
    else:
        report.fail("/health", f"HTTP {response.status_code}")


def check_privacy(client: httpx.Client, base: str, report: Report) -> None:
    response = _get(client, f"{base}/privacy")
    text = response.text
    if response.status_code == 200 and "Politique de confidentialité" in text:
        report.ok("/privacy", "page publique")
    else:
        report.fail("/privacy", f"HTTP {response.status_code}")
        return
    if "mailto:" in text or "WhatsApp" in text:
        report.ok("contact de confidentialité", "présent")
    else:
        report.fail("contact de confidentialité", "aucun contact visible")


SCHEMA_FAILURE_HINT = (
    "révision Alembic en retard ou indéterminable — appliquer `python -m scripts.migrate`"
)


def check_readiness(client: httpx.Client, base: str, report: Report) -> None:
    response = _get(client, f"{base}/health/ready")
    try:
        body = response.json()
    except ValueError:
        body = {}
    checks = body.get("checks") or {}

    if response.status_code != 200:
        report.fail("/health/ready", f"HTTP {response.status_code}")
        # `schema` n'est pas un réglage : le signaler hors du bloc « config: ».
        if checks.get("schema") is False:
            report.fail("schéma de base", SCHEMA_FAILURE_HINT)
        for name in body.get("missing") or []:
            if name != "schema":
                report.fail(f"config:{name}", "manquant")
        return

    report.ok("/health/ready", f"statut {body.get('status')}")
    for name, ok in checks.items():
        if name == "schema":
            if ok:
                report.ok("schéma de base", "à jour")
            else:
                report.fail("schéma de base", SCHEMA_FAILURE_HINT)
            continue
        if ok:
            report.ok(f"config:{name}")
        else:
            report.fail(f"config:{name}", "manquant")
    if body.get("missing"):
        print(f"       éléments à renseigner : {', '.join(body['missing'])}")


def check_webhook_verify(client: httpx.Client, base: str, report: Report) -> None:
    token = (os.getenv("WHATSAPP_VERIFY_TOKEN") or "").strip()
    if not token:
        report.skip("vérification du webhook", "WHATSAPP_VERIFY_TOKEN absent")
        return
    challenge = "bizsense-verification-123"
    response = _get(
        client,
        f"{base}/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": token,
            "hub.challenge": challenge,
        },
    )
    if response.status_code == 200 and response.text == challenge:
        report.ok("vérification du webhook", "challenge renvoyé")
    else:
        report.fail("vérification du webhook", f"HTTP {response.status_code}")


def check_webhook_signature(client: httpx.Client, base: str, report: Report) -> None:
    secret = (os.getenv("WHATSAPP_APP_SECRET") or "").strip()
    if not secret:
        report.skip("signature du webhook", "WHATSAPP_APP_SECRET absent")
        return
    body = json.dumps({"object": "whatsapp_business_account", "entry": []}).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    response = client.post(
        f"{base}/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": signature},
        timeout=TIMEOUT,
    )
    if response.status_code == 200 and response.json().get("handled") == 0:
        report.ok("signature du webhook", "payload signé accepté")
    else:
        report.fail("signature du webhook", f"HTTP {response.status_code}")


def check_authenticated_status(client: httpx.Client, base: str, report: Report) -> None:
    token = (os.getenv("BIZSENSE_TOKEN") or "").strip()
    if not token:
        report.skip("statut WhatsApp authentifié", "BIZSENSE_TOKEN absent")
        return
    response = client.get(
        f"{base}/api/whatsapp/status",
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT,
    )
    if response.status_code != 200:
        report.fail("statut WhatsApp authentifié", f"HTTP {response.status_code}")
        return
    body = response.json()
    report.ok(
        "statut WhatsApp authentifié",
        f"cloud={body.get('cloud_configured')} transcription={body.get('transcription_enabled')}",
    )
    if body.get("cloud_configured"):
        report.ok("envoi WhatsApp", "identifiants présents")
    else:
        report.fail("envoi WhatsApp", "canal cloud incomplet")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default=os.getenv("BIZSENSE_URL", DEFAULT_URL),
        help="URL publique du backend",
    )
    args = parser.parse_args()
    base = args.url.rstrip("/")

    print(f"Vérification de {base}\n")
    report = Report()
    with httpx.Client(follow_redirects=True) as client:
        check_health(client, base, report)
        check_privacy(client, base, report)
        check_readiness(client, base, report)
        check_webhook_verify(client, base, report)
        check_webhook_signature(client, base, report)
        check_authenticated_status(client, base, report)

    print()
    if report.failures:
        print(f"{report.failures} contrôle(s) en échec, {report.skipped} ignoré(s).")
        return 1
    print(f"Tous les contrôles disponibles sont passés ({report.skipped} ignoré(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
