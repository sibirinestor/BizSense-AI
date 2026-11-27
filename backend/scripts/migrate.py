"""Applique les migrations Alembic une seule fois, avant le déploiement.

Pourquoi ce script existe : `init_db()` migrait la base à chaque démarrage. Une
seule instance ne pose pas de problème, mais deux instances qui redémarrent en
même temps lancent deux `alembic upgrade head` concurrents. En production, le
démarrage ne migre donc plus (`DB_AUTO_MIGRATE=false`) et cette commande est
exécutée soit par le « Pre-Deploy Command » de Render, soit à la main avant la
mise en ligne.

Utilisation :

    python -m scripts.migrate            # applique jusqu'à head
    python -m scripts.migrate --check    # n'écrit rien, affiche l'écart

Le script ne supprime jamais de données : il n'exécute que `upgrade head`. Un
downgrade reste une décision manuelle, prise après sauvegarde.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402


def _alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def current_revision(url: str) -> str | None:
    engine = create_engine(url, future=True)
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="n'applique rien : vérifie seulement que la base est à jour",
    )
    args = parser.parse_args()

    settings = get_settings()
    url = settings.sqlalchemy_database_url
    cfg = _alembic_config(url)

    head = ScriptDirectory.from_config(cfg).get_current_head()
    before = current_revision(url)
    print(f"base       : {url.split('@')[-1]}")
    print(f"révision   : {before or 'aucune (base vierge)'}")
    print(f"tête       : {head}")

    if before == head:
        print("à jour : aucune migration à appliquer.")
        return 0

    if args.check:
        print("en retard : exécutez `python -m scripts.migrate` avant le déploiement.")
        return 1

    command.upgrade(cfg, "head")
    after = current_revision(url)
    print(f"appliquée  : {after}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
