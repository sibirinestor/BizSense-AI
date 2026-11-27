#!/usr/bin/env python3
"""Sauvegarde PostgreSQL vérifiable, sans jamais exposer les identifiants.

Usage :
    python scripts/backup_database.py --output-dir /var/backups/bizsense

Le script :
1. refuse toute base non PostgreSQL (aucune sauvegarde silencieuse de SQLite) ;
2. produit un dump au format ``custom`` (compressé, restaurable sélectivement) ;
3. écrit une empreinte SHA-256 à côté du fichier pour détecter une corruption ;
4. n'affiche jamais l'URL de connexion ni le mot de passe.

Prérequis : binaire ``pg_dump`` de la même version majeure que le serveur.
Sur une machine sans client PostgreSQL, utilisez l'image Docker :

    docker run --rm -e PGPASSWORD -v "$PWD:/backup" postgres:16 \
        pg_dump --format=custom ...
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse


def _fail(message: str) -> "NoReturn":  # type: ignore[name-defined]
    print(f"ERREUR : {message}", file=sys.stderr)
    raise SystemExit(1)


def _parse_postgres_url(raw: str) -> dict[str, str]:
    parsed = urlparse(raw)
    if parsed.scheme not in {"postgresql", "postgresql+psycopg", "postgresql+psycopg2", "postgres"}:
        _fail("DATABASE_URL doit pointer vers PostgreSQL (schéma postgresql+psycopg://...).")
    if not parsed.hostname or not parsed.path or parsed.path == "/":
        _fail("DATABASE_URL incomplet (hôte ou nom de base manquant).")
    return {
        "host": parsed.hostname,
        "port": str(parsed.port or 5432),
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
        "database": parsed.path.lstrip("/"),
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Sauvegarde PostgreSQL vérifiable")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", ""),
        help="URL PostgreSQL (par défaut : variable DATABASE_URL)",
    )
    parser.add_argument(
        "--output-dir",
        default=os.environ.get("BACKUP_DIR", "./backups"),
        help="Répertoire de destination (par défaut : ./backups)",
    )
    parser.add_argument("--label", default="bizsense", help="Préfixe du fichier de sauvegarde")
    parser.add_argument(
        "--keep",
        type=int,
        default=0,
        help="Ne conserver que les N dumps les plus récents dans le répertoire (0 = tout garder)",
    )
    args = parser.parse_args()

    if not args.database_url:
        _fail("Aucune URL de base fournie. Définissez DATABASE_URL ou --database-url.")

    pg = _parse_postgres_url(args.database_url)
    pg_dump = shutil.which("pg_dump")
    if pg_dump is None:
        _fail(
            "pg_dump est introuvable. Installez le client PostgreSQL 16 ou utilisez "
            "l'image Docker documentée dans docs/BACKUP_AND_RESTORE.md."
        )

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump_path = output_dir / f"{args.label}-{stamp}.dump"

    env = os.environ.copy()
    if pg["password"]:
        env["PGPASSWORD"] = pg["password"]

    command = [
        pg_dump,
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--host",
        pg["host"],
        "--port",
        pg["port"],
        "--dbname",
        pg["database"],
        "--file",
        str(dump_path),
    ]
    if pg["user"]:
        command[1:1] = ["--username", pg["user"]]

    completed = subprocess.run(command, env=env, capture_output=True, text=True)
    if completed.returncode != 0:
        if dump_path.exists():
            dump_path.unlink()
        _fail(f"pg_dump a échoué : {completed.stderr.strip()[:400]}")

    checksum = _sha256(dump_path)
    checksum_path = dump_path.with_suffix(dump_path.suffix + ".sha256")
    checksum_path.write_text(f"{checksum}  {dump_path.name}\n", encoding="utf-8")

    if args.keep > 0:
        dumps = sorted(output_dir.glob(f"{args.label}-*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
        for stale in dumps[args.keep :]:
            stale.unlink(missing_ok=True)
            stale.with_suffix(stale.suffix + ".sha256").unlink(missing_ok=True)

    print(
        json.dumps(
            {
                "status": "ok",
                "file": str(dump_path),
                "bytes": dump_path.stat().st_size,
                "sha256": checksum,
                "created_at": stamp,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
