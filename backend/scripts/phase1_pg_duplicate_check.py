"""Vérifie migration 0011 sur PostgreSQL avec doublons préexistants + downgrade."""
from __future__ import annotations

import os
import subprocess
import sys
import uuid

from sqlalchemy import create_engine, text

URL = "postgresql+psycopg://bizsense:bizsense@127.0.0.1:55432/bizsense_phase1"
ADMIN = "postgresql+psycopg://bizsense:bizsense@127.0.0.1:55432/postgres"
DB = "bizsense_phase1_dupes"


def run(*args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": "."}
    return subprocess.run([sys.executable, "-m", "alembic", *args], capture_output=True, text=True, env=env, timeout=300)


admin = create_engine(ADMIN, isolation_level="AUTOCOMMIT")
with admin.connect() as c:
    c.execute(text(f"DROP DATABASE IF EXISTS {DB}"))
    c.execute(text(f"CREATE DATABASE {DB}"))
admin.dispose()

url = URL.replace("/bizsense_phase1", f"/{DB}")
env = {**os.environ, "DATABASE_URL": url, "PYTHONPATH": "."}

r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0010_whatsapp_webhook_events"], capture_output=True, text=True, env=env, timeout=300)
print("upgrade to 0010:", r.returncode)
if r.returncode:
    print(r.stdout, r.stderr)
    raise SystemExit(1)

eng = create_engine(url, future=True)
u1, u2, u3 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
b1, b2, b3 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
i1, i2 = str(uuid.uuid4()), str(uuid.uuid4())
with eng.begin() as c:
    for uid, email, phone in [(u1, "d1@ex.com", "22890001111"), (u2, "d2@ex.com", "+22890001111"), (u3, "d3@ex.com", "abc")]:
        c.execute(text("INSERT INTO users (id, email, phone_number, is_active, is_verified, role, created_at, updated_at) VALUES (:id,:e,:p,true,false,'merchant_owner',now(),now())"), {"id": uid, "e": email, "p": phone})
    for bid, uid in [(b1, u1), (b2, u2), (b3, u3)]:
        c.execute(text("INSERT INTO businesses (id, owner_user_id, name, timezone, currency, created_at, updated_at) VALUES (:id,:o,'Biz','Africa/Lome','XOF',now(),now())"), {"id": bid, "o": uid})
    # deux identités WA pour le même numéro canonique, même phone_number_id
    c.execute(text("INSERT INTO whatsapp_identities (id, user_id, business_id, wa_id, phone_number_id, is_primary, created_at) VALUES (:id,:u,:b,'22890001111','pn-dup',true,now())"), {"id": i1, "u": u1, "b": b1})
    c.execute(text("INSERT INTO whatsapp_identities (id, user_id, business_id, wa_id, phone_number_id, is_primary, created_at) VALUES (:id,:u,:b,'+22890001111','pn-dup',true,now())"), {"id": i2, "u": u2, "b": b2})
eng.dispose()

r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], capture_output=True, text=True, env=env, timeout=300)
print("upgrade to head with duplicates:", r.returncode)
if r.returncode:
    print(r.stdout, r.stderr)
    raise SystemExit(1)

eng = create_engine(url, future=True)
with eng.connect() as c:
    users = dict(c.execute(text("SELECT id, phone_e164 FROM users")).fetchall())
    idents = dict(c.execute(text("SELECT id, wa_id_e164 FROM whatsapp_identities")).fetchall())
    conflicts = c.execute(text("SELECT conflict_type, phone_e164, COUNT(*) FROM identity_phone_conflicts GROUP BY conflict_type, phone_e164 ORDER BY conflict_type")).fetchall()
    uq_users = c.execute(text("SELECT indexname FROM pg_indexes WHERE tablename='users' AND indexname='uq_users_phone_e164'")).fetchall()
    uq_wa = c.execute(text("SELECT conname FROM pg_constraint WHERE conname='uq_whatsapp_identity_wa_e164_phone'")).fetchall()
    bad_rows = c.execute(text("SELECT COUNT(*) FROM users WHERE phone_number IS NOT NULL AND phone_number NOT IN ('', '-')")).scalar()
eng.dispose()

print("users.phone_e164:", users)
print("identities.wa_id_e164:", idents)
print("conflicts:", conflicts)
print("unique index users.phone_e164 created:", bool(uq_users))
print("unique constraint wa_id_e164 created:", bool(uq_wa))
print("legacy users with phone_number preserved:", bad_rows)

# Downgrade / re-upgrade
r = subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0010_whatsapp_webhook_events"], capture_output=True, text=True, env=env, timeout=300)
print("downgrade:", r.returncode)
if r.returncode:
    print(r.stdout, r.stderr)
r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], capture_output=True, text=True, env=env, timeout=300)
print("re-upgrade:", r.returncode)
if r.returncode:
    print(r.stdout, r.stderr)
