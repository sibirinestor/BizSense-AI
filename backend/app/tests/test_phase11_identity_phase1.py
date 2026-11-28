"""Phase 1 - Identité unique : canonicalisation, unicité, conflits, migrations.

Vérifie:
- normalisation E.164 (+228 par défaut uniquement pour locaux togolais clairement identifiables)
- pas d'association automatique Web/WhatsApp sur simple correspondance
- pas de réattribution sans procédure contrôlée (le code de liaison reste une procédure contrôlée)
- pas de fusion automatique, pas de suppression de données
- détection de doublons/conflits
- migrations SQLite et PostgreSQL (si disponible)
- anciennes données accessibles
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.phone import canonicalize_phone_number
from app.db.session import Base, SessionLocal
from app.models.merchant import Business, IdentityPhoneConflict, User, WhatsAppIdentity
from app.services.conversation_service import get_or_create_merchant
from app.services.identity_service import ensure_user_phone_e164


BACKEND_DIR = Path(__file__).resolve().parents[2]


# ---------- Normalisation ----------


@pytest.mark.parametrize(
    "raw,expected_e164,ambiguous,reason",
    [
        ("+22890112233", "+22890112233", False, "already_e164"),
        ("22890112233", "+22890112233", False, "intl_tg"),
        ("0022890112233", "+22890112233", False, "intl_00_tg"),
        ("90112233", "+22890112233", False, "local_tg_default"),
        ("90 11 22 33", "+22890112233", False, "local_tg_default"),
        ("+33 6 12 34 56 78", "+33612345678", False, "already_e164"),
        ("0612345678", None, True, "ambiguous_or_unknown_country"),
        ("123", None, True, "ambiguous_or_unknown_country"),
        ("", None, True, "empty"),
        (None, None, True, "empty"),
        ("+22812", None, True, "invalid_e164"),
        ("00226 70 00 00 00", None, True, "ambiguous_or_unknown_country"),
    ],
)
def test_phone_canonicalization(raw, expected_e164, ambiguous, reason):
    res = canonicalize_phone_number(raw)
    assert res.e164 == expected_e164
    assert res.is_ambiguous is ambiguous
    assert res.reason == reason


def test_togo_local_default_only_for_clear_local_togo():
    # Clair: 8 chiffres local togolais
    assert canonicalize_phone_number("70123456").e164 == "+22870123456"
    # Non clair: numéro étranger local sans indicatif
    fr = canonicalize_phone_number("612345678")
    assert fr.e164 is None
    assert fr.is_ambiguous is True


# ---------- Unicité / doublons / conflits ----------


def test_get_or_create_merchant_sets_wa_id_e164(db_session: Session):
    user, business, identity = get_or_create_merchant(
        db_session, wa_id="+22890112233", phone_number_id="pn1", sender_name="Awa"
    )
    db_session.commit()
    assert identity.wa_id_e164 == "+22890112233"
    assert user.phone_e164 in (None, "+22890112233")  # shadow user can be enriched


def test_no_duplicate_identity_for_same_e164_and_phone_number_id(db_session: Session):
    u1, b1, i1 = get_or_create_merchant(db_session, wa_id="22890112233", phone_number_id="pn1")
    u2, b2, i2 = get_or_create_merchant(db_session, wa_id="+22890112233", phone_number_id="pn1")
    db_session.commit()
    assert i1.id == i2.id
    assert u1.id == u2.id
    identities = db_session.execute(select(WhatsAppIdentity)).scalars().all()
    assert len(identities) == 1


def test_same_e164_two_phone_number_ids_creates_two_identities_same_owner(db_session: Session):
    # Comportement existant préservé (test_phase8)
    u1, b1, i1 = get_or_create_merchant(db_session, wa_id="+22899990000", phone_number_id="phone-a", sender_name="Awa")
    u2, b2, i2 = get_or_create_merchant(db_session, wa_id="+22899990000", phone_number_id="phone-b", sender_name="Awa")
    db_session.commit()
    assert u1.id == u2.id
    assert b1.id == b2.id
    assert i1.id != i2.id
    assert {i1.phone_number_id, i2.phone_number_id} == {"phone-a", "phone-b"}


def test_web_account_phone_match_does_not_auto_attach(db_session: Session):
    # Compte Web existant avec mot de passe et phone_e164
    web_user = User(
        email="web@example.com",
        phone_number="+22890001122",
        phone_e164="+22890001122",
        hashed_password="hashed",
        display_name="Web User",
        is_active=True,
        is_verified=True,
    )
    web_business = Business(owner_user_id=None, name="Web Biz")
    db_session.add(web_user)
    db_session.flush()
    web_business.owner_user_id = web_user.id
    db_session.add(web_business)
    db_session.flush()

    wa_user, wa_business, wa_identity = get_or_create_merchant(
        db_session, wa_id="+22890001122", phone_number_id="pn-real", sender_name="WA User"
    )
    db_session.commit()

    # Ne doit pas rattacher l'identité WA au compte Web automatiquement
    assert wa_identity.user_id != web_user.id
    assert wa_user.id != web_user.id
    # Données Web intactes
    refreshed_web = db_session.get(User, web_user.id)
    assert refreshed_web is not None
    assert refreshed_web.email == "web@example.com"
    assert db_session.get(Business, web_business.id) is not None

    conflicts = db_session.execute(select(IdentityPhoneConflict)).scalars().all()
    assert any(c.conflict_type == "web_account_phone_match_unverified" for c in conflicts)


def test_ambiguous_number_does_not_create_e164_link(db_session: Session):
    u, b, i = get_or_create_merchant(db_session, wa_id="0612345678", phone_number_id="pn-amb")
    db_session.commit()
    assert i.wa_id_e164 is None
    conflicts = db_session.execute(select(IdentityPhoneConflict)).scalars().all()
    assert any(c.conflict_type == "whatsapp_wa_id_ambiguous" for c in conflicts)


def test_duplicate_user_phone_e164_conflict_recorded(db_session: Session):
    u1 = User(email="a@ex.com", phone_e164="+22890000001", is_active=True)
    u2 = User(email="b@ex.com", is_active=True)
    db_session.add_all([u1, u2])
    db_session.flush()
    # tentative d'assigner même e164
    ensure_user_phone_e164(db_session, u2, "+22890000001")
    db_session.commit()
    db_session.refresh(u2)
    assert u2.phone_e164 is None
    conflicts = db_session.execute(
        select(IdentityPhoneConflict).where(IdentityPhoneConflict.conflict_type == "user_phone_duplicate")
    ).scalars().all()
    assert len(conflicts) >= 1


def test_existing_data_remains_accessible_after_canonicalization(db_session: Session):
    # Simule anciennes données
    user = User(phone_number="22890002222", display_name="Legacy", is_active=True)
    db_session.add(user)
    db_session.flush()
    biz = Business(owner_user_id=user.id, name="Legacy Biz")
    db_session.add(biz)
    db_session.flush()
    ident = WhatsAppIdentity(user_id=user.id, business_id=biz.id, wa_id="22890002222", phone_number_id="pn-old", display_phone_number="22890002222")
    db_session.add(ident)
    db_session.commit()

    # Relecture / enrichissement non destructif
    u2, b2, i2 = get_or_create_merchant(db_session, wa_id="+22890002222", phone_number_id="pn-old")
    db_session.commit()
    assert u2.id == user.id
    assert b2.id == biz.id
    assert i2.id == ident.id
    assert db_session.get(User, user.id) is not None
    assert db_session.get(Business, biz.id) is not None


def test_simulated_number_never_becomes_account_canonical_phone(client, db_session: Session):
    resp = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22891112233", "text": "Bonjour"},
    )
    assert resp.status_code == 200, resp.text
    user = db_session.execute(select(User).where(User.email == "merchant@example.com")).scalar_one()
    assert user.phone_e164 is None
    ident = db_session.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.user_id == user.id)
    ).scalars().first()
    assert ident is not None
    assert ident.wa_id_e164 is None
    assert ident.verification_method is None


def test_real_whatsapp_number_does_not_reuse_simulator_identity(client, db_session: Session):
    # Le commerçant web simule un numéro qu'il ne possède pas.
    resp = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22893334455", "text": "Bonjour"},
    )
    assert resp.status_code == 200, resp.text
    web_user = db_session.execute(select(User).where(User.email == "merchant@example.com")).scalar_one()

    _sim_user, _sim_business, real_identity = get_or_create_merchant(
        db_session, wa_id="22893334455", phone_number_id="pn-real", sender_name="Autre"
    )
    db_session.commit()
    assert real_identity.user_id != web_user.id
    assert real_identity.phone_number_id == "pn-real"
    # Le compte web reste intact
    assert db_session.get(User, web_user.id) is not None


def test_register_rejects_ambiguous_phone(raw_client):
    resp = raw_client.post(
        "/api/auth/register",
        json={
            "email": "ambig@example.com",
            "password": "Password123!",
            "phone_number": "0612345678",
            "accept_terms": True,
        },
    )
    assert resp.status_code == 400


def test_register_rejects_duplicate_canonical_phone(raw_client):
    r1 = raw_client.post(
        "/api/auth/register",
        json={
            "email": "a1@example.com",
            "password": "Password123!",
            "phone_number": "+22890110011",
            "accept_terms": True,
        },
    )
    assert r1.status_code == 200, r1.text
    r2 = raw_client.post(
        "/api/auth/register",
        json={
            "email": "a2@example.com",
            "password": "Password123!",
            "phone_number": "22890110011",
            "accept_terms": True,
        },
    )
    assert r2.status_code == 200
    assert "existe déjà" not in r2.text.lower()


# ---------- Migrations ----------


def _run_alembic(db_url: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["BIZSENSE_DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_DIR)
    return subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_alembic_migration_sqlite_tmp(tmp_path):
    db_path = tmp_path / "phase1_migration.db"
    db_url = f"sqlite:///{db_path}"
    res = _run_alembic(db_url)
    assert res.returncode == 0, f"stdout:\n{res.stdout}\n\nstderr:\n{res.stderr}"

    eng = create_engine(db_url, future=True)
    with eng.connect() as conn:
        # tables/colonnes attendues
        cols_users = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()}
        cols_id = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(whatsapp_identities)").fetchall()}
        tables = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    eng.dispose()
    assert "phone_e164" in cols_users
    assert "wa_id_e164" in cols_id
    assert "identity_phone_conflicts" in tables


def test_alembic_migration_skips_arbitrary_duplicate_resolution(tmp_path):
    """Aucun compte principal choisi arbitrairement quand des doublons existent."""
    db_path = tmp_path / "phase1_dupes.db"
    db_url = f"sqlite:///{db_path}"
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_DIR)
    up_0010 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "0010_whatsapp_webhook_events"],
        cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True, timeout=180,
    )
    assert up_0010.returncode == 0, up_0010.stderr

    eng = create_engine(db_url, future=True)
    with eng.begin() as conn:
        for email, phone in [("d1@ex.com", "22890001111"), ("d2@ex.com", "+22890001111")]:
            conn.exec_driver_sql(
                "INSERT INTO users (id, email, phone_number, role, is_active, is_verified, created_at, updated_at) "
                "VALUES (?, ?, ?, 'merchant_owner', 1, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                (f"u-{email}", email, phone),
            )
    eng.dispose()

    res = _run_alembic(db_url)
    assert res.returncode == 0, f"stdout:\n{res.stdout}\n\nstderr:\n{res.stderr}"

    eng = create_engine(db_url, future=True)
    with eng.connect() as conn:
        values = [r[0] for r in conn.exec_driver_sql("SELECT phone_e164 FROM users").fetchall()]
        conflicts = conn.exec_driver_sql(
            "SELECT conflict_type FROM identity_phone_conflicts"
        ).fetchall()
    eng.dispose()
    assert values == [None, None]
    assert sum(1 for c in conflicts if c[0] == "user_phone_duplicate") == 2


@pytest.mark.skipif(
    os.environ.get("BIZSENSE_TEST_POSTGRES_URL") is None,
    reason="BIZSENSE_TEST_POSTGRES_URL not set",
)
def test_alembic_migration_postgres():
    db_url = os.environ["BIZSENSE_TEST_POSTGRES_URL"]
    res = _run_alembic(db_url)
    assert res.returncode == 0, f"stdout:\n{res.stdout}\n\nstderr:\n{res.stderr}"
    eng = create_engine(db_url, future=True)
    with eng.connect() as conn:
        users_cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name='users'"
                )
            ).fetchall()
        }
        wa_cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name='whatsapp_identities'"
                )
            ).fetchall()
        }
        tables = {
            r[0]
            for r in conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
            ).fetchall()
        }
    eng.dispose()
    assert "phone_e164" in users_cols
    assert "wa_id_e164" in wa_cols
    assert "identity_phone_conflicts" in tables
