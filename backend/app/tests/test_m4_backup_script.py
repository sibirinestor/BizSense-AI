"""Vérifie le durcissement du script de sauvegarde sans toucher à la production."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_backup_script_keeps_plaintext_in_private_workdir_and_verifies_archive(tmp_path):
    work = tmp_path / "backups"
    work.mkdir()
    shutil.copy2(REPO / "backups" / "backup_prod.sh", work / "backup_prod.sh")
    (work / ".prod.env").write_text("DATABASE_URL=postgresql://unused\n", encoding="utf-8")
    (work / ".r2.env").write_text("R2_BUCKET=test\n", encoding="utf-8")
    passphrase = tmp_path / "passphrase"
    passphrase.write_text("test-only-passphrase\n", encoding="utf-8")
    passphrase.chmod(0o600)

    fake_dump = tmp_path / "pg_dump"
    _write_executable(
        fake_dump,
        "#!/usr/bin/env bash\n"
        "out=''\n"
        "for arg in \"$@\"; do case \"$arg\" in --file=*) out=\"${arg#--file=}\";; esac; done\n"
        "head -c 20000 /dev/urandom > \"$out\"\n",
    )
    fake_restore = tmp_path / "pg_restore"
    _write_executable(
        fake_restore,
        "#!/usr/bin/env bash\n"
        "for _ in $(seq 1 40); do echo '1; 0 0 TABLE public users postgres'; done\n",
    )
    fake_python = tmp_path / "fake-python"
    _write_executable(fake_python, "#!/usr/bin/env bash\nexit 0\n")

    env = {
        **os.environ,
        "BACKUP_PASSPHRASE_FILE": str(passphrase),
        "PG_DUMP_BIN": str(fake_dump),
        "PG_RESTORE_BIN": str(fake_restore),
        "PYTHON_BIN": str(fake_python),
        "KEEP_DAYS": "30",
    }
    result = subprocess.run(
        ["bash", str(work / "backup_prod.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout

    # Aucun dump en clair n'est publié ; l'archive et son empreinte sont en 600.
    assert list(work.glob("*.dump")) == []
    archives = list(work.glob("*.dump.gpg"))
    assert len(archives) == 1
    assert stat.S_IMODE(archives[0].stat().st_mode) == 0o600
    assert stat.S_IMODE((work).stat().st_mode) == 0o700
    assert list(work.glob("*.dump.gpg.sha256"))
    assert not (work / ".backup-passphrase").exists()
