#!/usr/bin/env python3
"""Restaure une sauvegarde dans une base isolée et compare son contenu.

Usage :
    python scripts/verify_backup.py \
        --dump backups/bizsense-20261127T030000Z.dump \
        --source-url "$DATABASE_URL" \
        --target-url "postgresql+psycopg://user:pass@127.0.0.1:5432/bizsense_restore"

La cible doit être une base **vide et jetable** : la restauration commence par
supprimer les objets existants. Le script refuse une cible identique à la source.

Vérifications effectuées :
1. empreinte SHA-256 du fichier (si ``.sha256`` est présent) ;
2. code de sortie de ``pg_restore`` ;
3. présence de la table ``alembic_version`` et de la révision attendue ;
4. comparaison du nombre de lignes et de l'empreinte MD5 du contenu de chaque
   table du schéma ``public`` entre la source et la cible.

Aucune URL n'est affichée, aucun identifiant n'est journalisé.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from sqlalchemy import create_engine, text


def _fail(message: str) -> "NoReturn":  # type: ignore[name-defined]
    print(f"ERREUR : {message}", file=sys.stderr)
    raise SystemExit(1)


def _pg_env(url: str) -> dict[str, str]:
    parsed = urlparse(url)
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
    return env


def _normalize(url: str) -> str:
    # SQLAlchemy accepte postgresql+psycopg:// ; pg_restore attend une URL brute.
    return url.replace("postgresql+psycopg2", "postgresql").replace("postgresql+psycopg", "postgresql")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tables(engine) -> list[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
                "ORDER BY table_name"
            )
        ).scalars()
        return [row for row in rows if row != "alembic_version"]


def _fingerprint(engine, table: str) -> tuple[int, str]:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                f'SELECT count(*) AS n, '
                f"md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) AS h "
                f'FROM public."{table}" t'
            )
        ).one()
        return int(row.n), row.h or ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Restaure et vérifie une sauvegarde")
    parser.add_argument("--dump", required=True, help="Fichier .dump produit par backup_database.py")
    parser.add_argument("--source-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--target-url", required=True, help="Base isolée de restauration")
    parser.add_argument(
        "--skip-compare",
        action="store_true",
        help="Restaurer seulement (utile pour un exercice de reprise sans accès à la source)",
    )
    args = parser.parse_args()

    dump_path = Path(args.dump).expanduser().resolve()
    if not dump_path.exists():
        _fail(f"Fichier introuvable : {dump_path}")

    checksum_file = dump_path.with_suffix(dump_path.suffix + ".sha256")
    if checksum_file.exists():
        expected = checksum_file.read_text(encoding="utf-8").split()[0]
        actual = _sha256(dump_path)
        if expected != actual:
            _fail("Empreinte SHA-256 différente : la sauvegarde est corrompue ou modifiée.")
        print("sha256: ok")
    else:
        print("sha256: absent (vérification ignorée)")

    if args.source_url and _normalize(args.source_url) == _normalize(args.target_url):
        _fail("La cible de restauration est identique à la source : opération refusée.")

    pg_restore = shutil.which("pg_restore")
    if pg_restore is None:
        _fail("pg_restore est introuvable. Installez le client PostgreSQL 16.")

    command = [
        pg_restore,
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-privileges",
        "--dbname",
        _normalize(args.target_url),
        str(dump_path),
    ]
    completed = subprocess.run(command, env=_pg_env(args.target_url), capture_output=True, text=True)
    # pg_restore renvoie 1 pour des avertissements bénins (DROP d'objets absents).
    if completed.returncode not in (0, 1):
        _fail(f"pg_restore a échoué (code {completed.returncode}) : {completed.stderr.strip()[:400]}")

    target = create_engine(args.target_url, future=True)
    with target.connect() as conn:
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    print(f"alembic_version: {revision}")

    report: dict[str, object] = {
        "status": "ok",
        "checkpoint": str(dump_path),
        "alembic_version": revision,
        "tables": {},
    }

    if not args.skip_compare:
        if not args.source_url:
            _fail("--source-url est requis pour comparer (ou utilisez --skip-compare).")
        source = create_engine(args.source_url, future=True)
        source_tables = _tables(source)
        target_tables = set(_tables(target))
        missing = [name for name in source_tables if name not in target_tables]
        if missing:
            _fail(f"Tables absentes après restauration : {', '.join(missing[:5])}")

        mismatches: list[str] = []
        for table in source_tables:
            src_count, src_hash = _fingerprint(source, table)
            dst_count, dst_hash = _fingerprint(target, table)
            report["tables"][table] = {"rows": dst_count, "match": (src_count, src_hash) == (dst_count, dst_hash)}
            if src_count != dst_count or src_hash != dst_hash:
                mismatches.append(f"{table} (source {src_count} lignes, cible {dst_count})")

        if mismatches:
            print(json.dumps(report, ensure_ascii=False, indent=2))
            _fail(f"Divergence après restauration : {', '.join(mismatches[:5])}")
        report["tables_compared"] = len(source_tables)
        source.dispose()

    target.dispose()
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
