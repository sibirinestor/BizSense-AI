#!/usr/bin/env python3
"""Enregistrement du numéro WhatsApp sur la Cloud API Meta, en une seule fois.

Contexte : Meta limite fortement les demandes de code de vérification par
numéro (erreur 136024, sous-code 2388367 lorsque le plafond est atteint).
Chaque demande compte, y compris celles qui échouent. Ce script refuse donc
toute demande de code sans confirmation explicite (--confirm) et ne doit être
lancé qu'une seule fois, une fois le délai de refroidissement de Meta passé.

Séquence prévue, dans cet ordre, dès que le code arrive sur le téléphone :
  1. request   --confirm [--method SMS|VOICE|WHATSAPP] [--language fr]
  2. verify    --code <code reçu>
  3. register  [--pin <pin en deux étapes si le numéro en a un>]
  4. subscribe (abonne l'application au webhook de la WABA)

Configuration lue depuis l'environnement (jamais en dur, jamais affichée) :
  WHATSAPP_ACCESS_TOKEN ou META_WHATSAPP_ACCESS_TOKEN      (jeton, côté Render)
  WHATSAPP_PHONE_NUMBER_ID ou META_WHATSAPP_PHONE_NUMBER_ID
  WHATSAPP_BUSINESS_ACCOUNT_ID ou META_WHATSAPP_BUSINESS_ACCOUNT_ID
  WHATSAPP_GRAPH_BASE_URL (défaut https://graph.facebook.com)
  WHATSAPP_API_VERSION ou META_GRAPH_API_VERSION (défaut v26.0)

Exemples :
  WHATSAPP_ACCESS_TOKEN=... WHATSAPP_PHONE_NUMBER_ID=... \\
      python3 backend/scripts/meta_phone_registration.py status
  ... python3 backend/scripts/meta_phone_registration.py request --confirm
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def env_first(*names: str) -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def call(method: str, path: str, token: str, payload: dict | None = None) -> tuple[int, dict]:
    base = env_first("WHATSAPP_GRAPH_BASE_URL") or "https://graph.facebook.com"
    version = env_first("WHATSAPP_API_VERSION", "META_GRAPH_API_VERSION") or "v26.0"
    url = f"{base.rstrip('/')}/{version.strip('/')}/{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore")
        try:
            body = json.loads(raw or "{}")
        except json.JSONDecodeError:
            body = {"error": {"message": raw[:500]}}
        return exc.code, body


def report(status: int, body: dict) -> int:
    if status >= 400:
        error = body.get("error") or {}
        print(
            f"Erreur Meta {status} code={error.get('code')} "
            f"subcode={error.get('error_subcode')}: {error.get('message', '')}",
            file=sys.stderr,
        )
        if error.get("code") == 136024:
            print(
                "Plafond de demandes de code atteint chez Meta : "
                "attendre le refroidissement avant toute nouvelle demande.",
                file=sys.stderr,
            )
        return 1
    print(json.dumps(body, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    req = sub.add_parser("request", help="Demander un code de vérification (une seule fois)")
    req.add_argument("--method", choices=("SMS", "VOICE", "WHATSAPP"), default="SMS")
    req.add_argument("--language", default="fr")
    req.add_argument(
        "--confirm",
        action="store_true",
        help="Confirme que le délai Meta est passé et qu'il s'agit de la seule demande.",
    )

    ver = sub.add_parser("verify", help="Vérifier le code reçu sur le téléphone")
    ver.add_argument("--code", required=True)

    reg = sub.add_parser("register", help="Enregistrer le numéro sur la Cloud API")
    reg.add_argument("--pin", default="", help="PIN de la vérification en deux étapes, si défini")

    sub.add_parser("subscribe", help="Abonner l'application au webhook de la WABA")
    sub.add_parser("phones", help="Lister les numéros WhatsApp de la WABA (identifiants Cloud)")
    sub.add_parser("status", help="Afficher l'état du numéro et de la WABA")

    args = parser.parse_args(argv)

    if args.command == "request" and not args.confirm:
        print(
            "Refus : --confirm est requis. Meta limite les demandes de code "
            "(erreur 136024) et chaque tentative compte, même échouée.",
            file=sys.stderr,
        )
        return 2

    token = env_first("WHATSAPP_ACCESS_TOKEN", "META_WHATSAPP_ACCESS_TOKEN")
    if not token:
        print(
            "Jeton manquant : définir WHATSAPP_ACCESS_TOKEN ou "
            "META_WHATSAPP_ACCESS_TOKEN (valeur présente côté Render). "
            "Ne jamais coller un jeton dans un dépôt.",
            file=sys.stderr,
        )
        return 2

    phone_id = env_first("WHATSAPP_PHONE_NUMBER_ID", "META_WHATSAPP_PHONE_NUMBER_ID")
    waba_id = env_first(
        "WHATSAPP_BUSINESS_ACCOUNT_ID", "META_WHATSAPP_BUSINESS_ACCOUNT_ID"
    )

    if args.command == "subscribe":
        if not waba_id:
            print("Identifiant WABA manquant (WHATSAPP_BUSINESS_ACCOUNT_ID).", file=sys.stderr)
            return 2
        return report(*call("POST", f"{waba_id}/subscribed_apps", token, {}))

    if args.command == "phones":
        if not waba_id:
            print("Identifiant WABA manquant (WHATSAPP_BUSINESS_ACCOUNT_ID).", file=sys.stderr)
            return 2
        phone_fields = urllib.parse.urlencode(
            {"fields": "display_phone_number,quality_rating,status,verified_name,platform_type"}
        )
        return report(*call("GET", f"{waba_id}/phone_numbers?{phone_fields}", token))

    if not phone_id:
        print("Identifiant de numéro manquant (WHATSAPP_PHONE_NUMBER_ID).", file=sys.stderr)
        return 2

    if args.command == "request":
        return report(
            *call(
                "POST",
                f"{phone_id}/request_code",
                token,
                {"code_method": args.method, "language": args.language},
            )
        )
    if args.command == "verify":
        return report(*call("POST", f"{phone_id}/verify_code", token, {"code": args.code}))
    if args.command == "register":
        payload: dict = {"messaging_product": "whatsapp"}
        if args.pin:
            payload["pin"] = args.pin
        return report(*call("POST", f"{phone_id}/register", token, payload))

    fields = urllib.parse.urlencode(
        {"fields": "display_phone_number,quality_rating,status,verified_name"}
    )
    status, body = call("GET", f"{phone_id}?{fields}", token)
    if status >= 400:
        return report(status, body)
    print(json.dumps(body, ensure_ascii=False))
    if waba_id:
        waba_fields = urllib.parse.urlencode({"fields": "name,timezone_id,message_template_count"})
        wstatus, wbody = call("GET", f"{waba_id}?{waba_fields}", token)
        if wstatus < 400:
            print(json.dumps(wbody, ensure_ascii=False))
        phones_fields = urllib.parse.urlencode(
            {"fields": "display_phone_number,quality_rating,status,verified_name,platform_type"}
        )
        pstatus, pbody = call("GET", f"{waba_id}/phone_numbers?{phones_fields}", token)
        if pstatus < 400:
            print(json.dumps(pbody, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
