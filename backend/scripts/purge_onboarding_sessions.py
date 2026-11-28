"""Purge périodique des sessions d'inscription WhatsApp abandonnées.

Usage :
    cd backend
    PYTHONPATH=. .venv/bin/python -m scripts.purge_onboarding_sessions

La commande est idempotente : elle peut être exécutée par un cron/Render Cron
Job sans dépendre de la réception d'un nouveau message WhatsApp.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.db.session import SessionLocal  # noqa: E402
from app.services.whatsapp_onboarding_service import purge_abandoned_onboarding_sessions  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--batch-size",
        type=int,
        default=200,
        help="Nombre maximum de sessions traitées par catégorie (défaut : 200).",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        stats = purge_abandoned_onboarding_sessions(db, batch_size=max(1, args.batch_size))
    finally:
        db.close()

    total = sum(stats.values())
    print(
        "onboarding_purge "
        f"expired_inactive={stats['expired_inactive']} "
        f"expired_max_age={stats['expired_max_age']} "
        f"pii_cleared={stats['pii_cleared']} "
        f"total={total}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
