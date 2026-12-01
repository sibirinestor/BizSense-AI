"""Phase 2 - preuve de possession du numéro.

Couvre: code à usage unique, hash uniquement, expiration, plafond de tentatives,
anti-oracle, séparation des comptes, propagation de la preuve, absence de fuite
dans les réponses/audits/journaux, migrations SQLite et PostgreSQL.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, select, text

from app.api import deps
from app.api.routes import auth as auth_module
from app.api.routes import whatsapp_webhook
from app.db.session import SessionLocal
from app.models.audit import AuditLog
from app.models.merchant import User
from app.models.verification_request import VerificationRequest
from app.services import phone_verification_service as pvs
from app.services.otp_service import CHANNEL_WHATSAPP, PURPOSE_VERIFY_CHANNEL, STATUS_PENDING
from app.tests.conftest import register_user
from app.tests.test_phase6_whatsapp_webhook import _payload, _post, cloud  # noqa: F401

BACKEND_DIR = Path(__file__).resolve().parents[2]
PHONE = "+22890112233"
PHONE_DIGITS = "22890112233"


def _register_with_phone(client, email: str = "phone@example.com", phone: str = PHONE):
    return register_user(client, email=email, phone_number=phone, verify=False)


def _last_sent_code() -> str:
    body = deps._simulated_provider.sent_messages[-1]["body"]
    match = re.search(r"\b(\d{6})\b", body)
    assert match is not None, body
    return match.group(1)


def _request_code(client, headers) -> str:
    resp = client.post("/api/auth/phone/verification/request", headers=headers)
    assert resp.status_code == 200, resp.text
    return _last_sent_code()


# ---------- Émission ----------


def test_request_requires_a_declared_number(raw_client):
    ctx = register_user(raw_client, email="nophone@example.com", verify=False)
    resp = raw_client.post("/api/auth/phone/verification/request", headers=ctx["headers"])
    assert resp.status_code == 400
    assert deps._simulated_provider.sent_messages == []


def test_request_sends_code_and_stores_only_hash(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])

    row = (
        db_session.execute(select(VerificationRequest))
        .scalars()
        .one()
    )
    assert row.otp_hash != code
    assert code not in row.otp_hash
    assert row.channel == CHANNEL_WHATSAPP
    assert row.purpose == PURPOSE_VERIFY_CHANNEL
    assert row.destination_masked and row.destination_masked != PHONE
    assert row.attempts == 0
    assert row.status == STATUS_PENDING

    # Aucune colonne de la table ne contient le code ni la destination en clair.
    raw_row = db_session.execute(
        text("SELECT * FROM verification_requests")
    ).mappings().one()
    assert all(code not in str(value) for value in raw_row.values())
    assert all(PHONE not in str(value) for value in raw_row.values())

    # Le message envoyé ne contient aucune donnée financière.
    body = deps._simulated_provider.sent_messages[-1]["body"]
    assert "FCFA" not in body and "transaction" not in body.lower()


def test_request_is_rate_limited_by_cooldown(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    _request_code(raw_client, ctx["headers"])
    second = raw_client.post("/api/auth/phone/verification/request", headers=ctx["headers"])
    assert second.status_code == 429
    assert second.headers.get("Retry-After")


def test_dev_response_exposes_code_but_production_never_does(raw_client, monkeypatch):
    ctx = _register_with_phone(raw_client)
    resp = raw_client.post("/api/auth/phone/verification/request", headers=ctx["headers"])
    assert "code" in resp.json()

    ctx2 = register_user(raw_client, email="prod@example.com", phone_number="+22890119988", verify=False)
    monkeypatch.setattr(auth_module, "phone_code_exposure_allowed", lambda _settings: False)
    resp2 = raw_client.post("/api/auth/phone/verification/request", headers=ctx2["headers"])
    assert resp2.status_code == 200
    assert "code" not in resp2.json()


# ---------- Confirmation ----------


def test_declared_number_is_not_verified_before_proof(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    assert ctx["user"]["phone_verified"] is False
    user = db_session.get(User, ctx["user"]["id"])
    assert user.phone_verified_at is None
    assert user.is_verified is False


def test_confirm_marks_phone_proven_but_not_email_verified(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])
    resp = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["phone_verified"] is True
    assert resp.json()["phone_verification_method"] == pvs.METHOD_WHATSAPP_OTP

    user = db_session.get(User, ctx["user"]["id"])
    db_session.refresh(user)
    assert user.phone_verified_at is not None
    assert user.phone_verification_method == pvs.METHOD_WHATSAPP_OTP
    # L'e-mail n'est pas vérifié pour autant.
    assert user.is_verified is False


def test_proven_phone_unlocks_business_endpoints_but_declared_phone_does_not(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    assert raw_client.get("/api/transactions/", headers=ctx["headers"]).status_code == 403

    code = _request_code(raw_client, ctx["headers"])
    assert raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    ).status_code == 200
    assert raw_client.get("/api/transactions/", headers=ctx["headers"]).status_code == 200


def test_code_is_single_use(raw_client):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])
    first = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    )
    assert first.status_code == 200
    second = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    )
    assert second.status_code == 400
    assert "invalide" in second.json()["detail"]


def test_wrong_code_is_generic_and_counts_attempts(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    _request_code(raw_client, ctx["headers"])
    resp = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": "000000"}, headers=ctx["headers"]
    )
    assert resp.status_code in (400, 429)
    row = db_session.execute(select(VerificationRequest)).scalars().one()
    db_session.refresh(row)
    assert row.attempts == 1
    assert row.status == STATUS_PENDING


def test_attempt_cap_blocks_brute_force(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        resp = raw_client.post(
            "/api/auth/phone/verification/confirm", json={"code": wrong}, headers=ctx["headers"]
        )
        assert resp.status_code == 400
    blocked = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    )
    assert blocked.status_code == 429

    user = db_session.get(User, ctx["user"]["id"])
    db_session.refresh(user)
    assert user.phone_verified_at is None


def test_expired_code_is_rejected(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])
    row = db_session.execute(select(VerificationRequest)).scalars().one()
    now = datetime.now(timezone.utc)
    row.created_at = now - timedelta(minutes=10)
    row.last_sent_at = now - timedelta(minutes=10)
    row.resend_available_at = now - timedelta(minutes=9)
    row.expires_at = now - timedelta(minutes=1)
    db_session.commit()

    resp = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    )
    assert resp.status_code == 400


def test_code_cannot_be_used_by_another_account(raw_client, db_session):
    a = _register_with_phone(raw_client, email="a@example.com", phone="+22890110001")
    b = _register_with_phone(raw_client, email="b@example.com", phone="+22890110002")
    code = _request_code(raw_client, a["headers"])

    resp = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=b["headers"]
    )
    assert resp.status_code == 400
    user_b = db_session.get(User, b["user"]["id"])
    db_session.refresh(user_b)
    assert user_b.phone_verified_at is None


def test_code_issued_for_previous_number_cannot_verify_a_new_one(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])
    user = db_session.get(User, ctx["user"]["id"])
    user.phone_e164 = "+22890009999"
    db_session.commit()

    resp = raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    )
    assert resp.status_code == 400
    db_session.refresh(user)
    assert user.phone_verified_at is None


def test_proof_does_not_transfer_to_a_new_number(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])
    assert raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    ).status_code == 200

    user = db_session.get(User, ctx["user"]["id"])
    assert user.phone_verified_e164 == PHONE
    user.phone_e164 = "+22890009999"
    db_session.commit()
    db_session.refresh(user)

    assert user.phone_verified is False
    assert pvs.has_proven_phone(user) is False
    assert raw_client.get("/api/transactions/", headers=ctx["headers"]).status_code == 403


def test_audit_never_contains_the_code(raw_client, db_session):
    ctx = _register_with_phone(raw_client)
    code = _request_code(raw_client, ctx["headers"])
    raw_client.post(
        "/api/auth/phone/verification/confirm", json={"code": code}, headers=ctx["headers"]
    )
    entries = db_session.execute(
        select(AuditLog).where(AuditLog.action.in_(["phone.verification.requested", "phone.verified"]))
    ).scalars().all()
    actions = {e.action for e in entries}
    assert "phone.verification.requested" in actions
    assert "phone.verified" in actions
    for entry in entries:
        assert code not in (entry.metadata_json or "")
        assert code not in entry.action


# ---------- Propagation de la preuve ----------


def test_simulated_message_never_proves_a_number(client, db_session):
    resp = client.post(
        "/api/simulate/whatsapp", json={"from_number": "+22895556677", "text": "Bonjour"}
    )
    assert resp.status_code == 200, resp.text
    user = db_session.execute(select(User).where(User.email == "merchant@example.com")).scalar_one()
    db_session.refresh(user)
    assert user.phone_verified_at is None


def test_real_meta_message_marks_whatsapp_possession(client, db_session, cloud):  # noqa: F811
    """Une livraison Meta réelle prouve le numéro, mais seulement après l'inscription.

    Le premier message d'un numéro inconnu n'écrit plus aucun compte : la
    preuve est enregistrée au moment où le compte est réellement créé.
    """
    settings, _provider, _tr = cloud

    def send(message_id: str, body: str) -> None:
        raw = _payload(
            {
                "id": message_id,
                "from": PHONE_DIGITS,
                "timestamp": "1700000000",
                "type": "text",
                "text": {"body": body},
            }
        )
        resp = _post(client, raw, settings)
        assert resp.status_code == 200, resp.text

    send("wamid.phase2.intro", "Bonjour")
    assert (
        db_session.execute(select(User).where(User.phone_e164 == PHONE)).scalars().first()
        is None
    )

    send("wamid.phase2.name", "Boutique Métal")
    send("wamid.phase2.sector", "7")
    send("wamid.phase2.city", "Lomé")
    send("wamid.phase2.consent", "j'accepte")
    send("wamid.phase2.confirm", "CONFIRMER")

    user = db_session.execute(
        select(User).where(User.phone_e164 == PHONE)
    ).scalars().first()
    assert user is not None
    db_session.refresh(user)
    assert user.phone_e164 == PHONE
    assert user.phone_verified_at is not None
    assert user.phone_verification_method == pvs.METHOD_WHATSAPP_META


def test_link_code_marks_whatsapp_possession(client, db_session, auth_context, cloud):  # noqa: F811
    settings, _provider, _tr = cloud
    resp = client.post(
        "/api/whatsapp/link-code", json={"business_id": auth_context["business_id"]}
    )
    assert resp.status_code == 200, resp.text
    created = resp.json()

    raw = _payload(
        {
            "id": "wamid.phase2.link",
            "from": PHONE_DIGITS,
            "timestamp": "1700000000",
            "type": "text",
            "text": {"body": created["message"]},
        }
    )
    assert _post(client, raw, settings).status_code == 200

    user = db_session.execute(select(User).where(User.email == "merchant@example.com")).scalar_one()
    db_session.refresh(user)
    assert user.phone_verified_at is not None
    assert user.phone_verification_method == pvs.METHOD_WHATSAPP_LINK


def test_mark_whatsapp_possession_refuses_a_different_number(db_session):
    user = User(email="mismatch@example.com", phone_e164="+22890001111", is_active=True)
    db_session.add(user)
    db_session.flush()
    assert (
        pvs.mark_whatsapp_possession(
            db_session, user=user, phone_e164="+22890002222", method=pvs.METHOD_WHATSAPP_META
        )
        is False
    )
    assert user.phone_verified_at is None


# ---------- Migrations ----------


def _run_alembic(db_url: str, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_DIR)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_migration_sqlite_roundtrip(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'phase2.db'}"
    up = _run_alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    down = _run_alembic(db_url, "downgrade", "0011_phase1_identity_canonicalization")
    assert down.returncode == 0, down.stderr
    up2 = _run_alembic(db_url, "upgrade", "head")
    assert up2.returncode == 0, up2.stderr

    eng = create_engine(db_url, future=True)
    with eng.connect() as conn:
        tables = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")}
        cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(phone_verification_codes)")}
        user_cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(users)")}
    eng.dispose()
    assert "phone_verification_codes" in tables
    assert {"code_hash", "attempts", "max_attempts", "expires_at", "used_at"} <= cols
    assert "phone_verified_e164" in user_cols


@pytest.mark.skipif(
    os.environ.get("BIZSENSE_TEST_POSTGRES_URL") is None,
    reason="BIZSENSE_TEST_POSTGRES_URL not set",
)
def test_migration_postgres():
    db_url = os.environ["BIZSENSE_TEST_POSTGRES_URL"]
    res = _run_alembic(db_url, "upgrade", "head")
    assert res.returncode == 0, res.stderr
    eng = create_engine(db_url, future=True)
    with eng.connect() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
            ).fetchall()
        }
        cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name='phone_verification_codes'"
                )
            ).fetchall()
        }
        user_cols = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name='users'"
                )
            ).fetchall()
        }
    eng.dispose()
    assert "phone_verification_codes" in tables
    assert {"code_hash", "attempts", "max_attempts", "expires_at", "used_at"} <= cols
    assert "phone_verified_e164" in user_cols
