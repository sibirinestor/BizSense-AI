"""Phase 2 - corrections de sécurité (P1 à P4).

Couvre: collision numéro Web/WhatsApp, refus du simulateur en production,
exposition explicite du code de vérification, blocage des réattributions
d'identité ambiguës et révocation des preuves obsolètes.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, inspect, select

from app.api import deps
from app.api.routes import auth as auth_module
from app.core.config import Settings, phone_code_exposure_allowed
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import validate_runtime_security
from app.models.audit import AuditLog
from app.models.finance import Customer
from app.models.identity_verification import PhoneVerificationCode
from app.models.merchant import (
    Business,
    IdentityPhoneConflict,
    User,
    WhatsAppIdentity,
    WhatsAppLinkCode,
)
from app.models.onboarding import WhatsAppOnboardingSession
from app.services import phone_verification_service as pvs
from app.services.conversation_service import get_or_create_merchant
from app.services.whatsapp_link_service import (
    WhatsAppIdentityReassignmentBlocked,
    WhatsAppLinkError,
    consume_link_code,
    create_link_code,
    redeem_link_code,
)
from app.tests.conftest import register_user
from app.tests.test_phase6_whatsapp_webhook import _payload, _post, cloud  # noqa: F401

BACKEND_DIR = Path(__file__).resolve().parents[2]
PHONE = "+22890113344"
PHONE_DIGITS = "22890113344"


def _production_settings(**overrides):
    values = {
        "app_env": "production",
        "debug": False,
        "auth_secret_key": "a-very-strong-production-secret-key-123456",
        "otp_hash_secret": "a-dedicated-strong-otp-hmac-secret-9876543210",
        "cors_origins": "https://app.example.com",
        "email_provider": "smtp",
        "smtp_host": "smtp.example.com",
        "smtp_from": "BizSense <no-reply@example.com>",
        "privacy_contact_email": "privacy@example.com",
        "proxy_shared_secret": "proxy-shared-secret-production-123456",
        "whatsapp_provider": "cloud",
        "whatsapp_verify_token": "verify-token-production-1234",
        "whatsapp_app_secret": "0123456789abcdef",
        "whatsapp_access_token": "EAAG-production-token",
        "whatsapp_phone_number_id": "1234567890",
        "whatsapp_otp_template_name": "bizsense_otp_auth",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


# ---------- P1 : collision numéro Web / WhatsApp ----------


def test_web_account_and_first_meta_message_do_not_collide(client, db_session, cloud):  # noqa: F811
    settings, provider, _tr = cloud
    web_user = User(
        email="web-owner@example.com",
        phone_number=PHONE,
        phone_e164=PHONE,
        hashed_password=hash_password("Password123!"),
        is_verified=True,
    )
    db_session.add(web_user)
    db_session.flush()
    web_business = Business(owner_user_id=web_user.id, name="Boutique Web")
    db_session.add(web_business)
    db_session.flush()
    customer = Customer(
        business_id=web_business.id, name="Client Web", normalized_name="client web"
    )
    db_session.add(customer)
    db_session.commit()
    web_business_id = web_business.id
    customer_id = customer.id

    raw = _payload(
        {
            "id": "wamid.p1.collision",
            "from": PHONE_DIGITS,
            "timestamp": "1700000000",
            "type": "text",
            "text": {"body": "Bonjour"},
        }
    )
    response = _post(client, raw, settings)
    assert response.status_code == 200, response.text

    owners = db_session.execute(
        select(User).where(User.phone_e164 == PHONE)
    ).scalars().all()
    assert [u.id for u in owners] == [web_user.id]

    # Un numéro déjà rattaché à un compte Web n'entre pas dans l'inscription :
    # aucun compte isolé, aucune identité WhatsApp, aucun conflit à arbitrer.
    assert (
        db_session.execute(
            select(func.count(User.id)).where(User.phone_number == PHONE)
        ).scalar_one()
        == 1
    )
    assert db_session.execute(select(func.count(WhatsAppIdentity.id))).scalar_one() == 0
    assert db_session.execute(select(func.count(IdentityPhoneConflict.id))).scalar_one() == 0
    assert db_session.execute(select(func.count(WhatsAppOnboardingSession.id))).scalar_one() == 0
    assert "déjà rattaché" in provider.sent[-1][1]

    # Aucun rattachement Web, aucune donnée financière déplacée.
    refreshed_business = db_session.get(Business, web_business_id)
    assert refreshed_business.owner_user_id == web_user.id
    assert db_session.get(Customer, customer_id) is not None
    assert db_session.execute(select(func.count(Customer.id))).scalar_one() == 1


_MIGRATION_SCRIPT = r"""
from uuid import uuid4
from sqlalchemy import inspect, select
from app.db.session import SessionLocal, engine
from app.models.merchant import Business, User
from app.services.conversation_service import get_or_create_merchant

suffix = uuid4().hex[:8]
digits = "".join(str(int(c, 16) % 10) for c in suffix)[:8]
phone = "+228" + digits
db = SessionLocal()
indexes = {i["name"] for i in inspect(engine).get_indexes("users")}
web = User(
    email=f"web-{suffix}@example.com",
    phone_number=phone,
    phone_e164=phone,
    hashed_password="hashed",
    is_verified=True,
)
db.add(web)
db.flush()
web_business = Business(owner_user_id=web.id, name="Web")
db.add(web_business)
db.commit()
wa_user, wa_business, identity = get_or_create_merchant(
    db, wa_id=phone, phone_number_id=f"pn-{suffix}", sender_name="WA"
)
db.commit()
owners = db.execute(select(User).where(User.phone_e164 == phone)).scalars().all()
print("MIGRATION_OK", "uq_users_phone_e164" in indexes)
print("RESULT", wa_user.phone_e164, len(owners), wa_business.owner_user_id == wa_user.id)
print("ISOLATED", identity.user_id == wa_user.id, wa_user.id != web.id)
db.close()
"""


def _run_migration_script(db_url: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_DIR)
    env["APP_ENV"] = "development"
    env["WHATSAPP_PROVIDER"] = "simulated"
    return subprocess.run(
        [sys.executable, "-c", _MIGRATION_SCRIPT],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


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


def test_web_whatsapp_collision_on_sqlite_migrated_to_head(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'p1.db'}"
    up = _run_alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    result = _run_migration_script(db_url)
    assert result.returncode == 0, result.stderr
    assert "MIGRATION_OK True" in result.stdout, result.stdout
    assert "RESULT None 1 True" in result.stdout, result.stdout
    assert "ISOLATED True True" in result.stdout, result.stdout
    assert "IntegrityError" not in result.stderr

    engine = create_engine(db_url, future=True)
    with engine.connect() as conn:
        duplicated = conn.exec_driver_sql(
            "SELECT phone_e164, COUNT(*) FROM users "
            "WHERE phone_e164 IS NOT NULL GROUP BY phone_e164 HAVING COUNT(*) > 1"
        ).fetchall()
    engine.dispose()
    assert duplicated == []


@pytest.mark.skipif(
    os.environ.get("BIZSENSE_TEST_POSTGRES_URL") is None,
    reason="BIZSENSE_TEST_POSTGRES_URL not set",
)
def test_web_whatsapp_collision_on_postgres_migrated_to_head():
    db_url = os.environ["BIZSENSE_TEST_POSTGRES_URL"]
    up = _run_alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    result = _run_migration_script(db_url)
    assert result.returncode == 0, result.stderr
    assert "MIGRATION_OK True" in result.stdout, result.stdout
    assert "RESULT None 1 True" in result.stdout, result.stdout
    assert "ISOLATED True True" in result.stdout, result.stdout
    assert "IntegrityError" not in result.stderr


# ---------- P2 : production et fournisseur ----------


def test_production_requires_console_email_to_be_refused():
    with pytest.raises(RuntimeError, match="EMAIL_PROVIDER"):
        validate_runtime_security(_production_settings(email_provider="console"))


def test_production_requires_proxy_secret_and_mfa_policy():
    with pytest.raises(RuntimeError, match="PROXY_SHARED_SECRET"):
        validate_runtime_security(_production_settings(proxy_shared_secret=""))
    with pytest.raises(RuntimeError, match="ADMIN_MFA_REQUIRED_IN_PRODUCTION"):
        validate_runtime_security(_production_settings(admin_mfa_required_in_production=False))


def test_production_postgres_requires_tls():
    with pytest.raises(RuntimeError, match="sslmode"):
        validate_runtime_security(
            _production_settings(database_url="postgresql://u:p@db.example.com:5432/biz")
        )
    validate_runtime_security(
        _production_settings(
            database_url="postgresql://u:p@db.example.com:5432/biz?sslmode=require"
        )
    )


def test_production_rejects_simulated_whatsapp_provider():
    with pytest.raises(RuntimeError, match="simulated"):
        validate_runtime_security(
            _production_settings(whatsapp_provider="simulated")
        )


def test_production_rejects_unknown_whatsapp_provider():
    with pytest.raises(RuntimeError, match="WHATSAPP_PROVIDER"):
        validate_runtime_security(_production_settings(whatsapp_provider="carrier-pigeon"))


def test_production_accepts_hybrid_with_cloud_and_baileys_settings():
    validate_runtime_security(
        _production_settings(
            whatsapp_provider="hybrid",
            baileys_internal_token="b" * 48,
        )
    )


def test_production_hybrid_requires_phone_number_id():
    with pytest.raises(RuntimeError, match="WHATSAPP_PHONE_NUMBER_ID"):
        validate_runtime_security(
            _production_settings(
                whatsapp_provider="hybrid",
                whatsapp_phone_number_id="",
                baileys_internal_token="b" * 48,
            )
        )


def test_production_baileys_requires_internal_token():
    with pytest.raises(RuntimeError, match="BAILEYS_INTERNAL_TOKEN"):
        validate_runtime_security(
            _production_settings(whatsapp_provider="baileys", baileys_internal_token="")
        )


def test_production_without_cloud_credentials_cannot_verify(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: SimpleNamespace(
            whatsapp_provider="cloud", whatsapp_access_token="", whatsapp_phone_number_id=""
        ),
    )
    with pytest.raises(HTTPException) as excinfo:
        deps.get_phone_verification_provider()
    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == "WhatsApp delivery is not configured."


def test_simulated_delivery_is_not_announced_as_sent(raw_client):
    ctx = register_user(
        raw_client, email="simulated@example.com", phone_number="+22890115566", verify=False
    )
    response = raw_client.post(
        "/api/auth/phone/verification/request", headers=ctx["headers"]
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "simulated"
    assert "code" in body  # exposé explicitement en local par la fixture de test


def test_provider_failure_leaves_no_active_code(raw_client, db_session):
    class FailingProvider:
        channel = "whatsapp"

        async def send_text(self, to, body, metadata=None):
            raise RuntimeError("meta down")

    ctx = register_user(
        raw_client, email="failing@example.com", phone_number="+22890117788", verify=False
    )
    raw_client.app.dependency_overrides[deps.get_phone_verification_provider] = (
        lambda: FailingProvider()
    )
    try:
        response = raw_client.post(
            "/api/auth/phone/verification/request", headers=ctx["headers"]
        )
    finally:
        raw_client.app.dependency_overrides.pop(deps.get_phone_verification_provider, None)
    assert response.status_code == 503
    assert db_session.execute(select(func.count(PhoneVerificationCode.id))).scalar_one() == 0


# ---------- P3 : exposition explicite du code ----------


@pytest.mark.parametrize(
    ("env", "flag", "expected"),
    [
        ("development", True, True),
        ("dev", True, True),
        ("local", True, True),
        ("test", True, True),
        ("development", False, False),
        ("staging", True, False),
        ("preprod", True, False),
        ("production", True, False),
        ("production", False, False),
        ("unknown-env", True, False),
    ],
)
def test_phone_code_exposure_matrix(env, flag, expected):
    settings = SimpleNamespace(app_env=env, phone_verification_expose_code=flag)
    assert phone_code_exposure_allowed(settings) is expected


def test_unknown_app_env_is_refused():
    with pytest.raises(RuntimeError, match="APP_ENV"):
        validate_runtime_security(SimpleNamespace(app_env="qa", whatsapp_provider="simulated"))


def test_production_never_returns_the_code_to_the_api(raw_client, monkeypatch):
    ctx = register_user(
        raw_client, email="prod-mask@example.com", phone_number="+22890118899", verify=False
    )
    production = _production_settings(
        phone_verification_expose_code=True,
        phone_verification_code_ttl_minutes=10,
        phone_verification_resend_cooldown_seconds=60,
    )
    monkeypatch.setattr(auth_module, "get_settings", lambda: production)

    async def _noop_delivery(*_args, **_kwargs):
        return None

    monkeypatch.setattr(auth_module, "deliver_whatsapp_otp", _noop_delivery)
    response = raw_client.post(
        "/api/auth/phone/verification/request", headers=ctx["headers"]
    )
    assert response.status_code == 200, response.text
    assert "code" not in response.json()


def test_dev_exposure_requires_the_explicit_flag(raw_client, monkeypatch):
    ctx = register_user(
        raw_client, email="dev-flag@example.com", phone_number="+22890119900", verify=False
    )
    local = SimpleNamespace(
        app_env="development",
        phone_verification_expose_code=False,
        phone_verification_code_ttl_minutes=10,
        phone_verification_resend_cooldown_seconds=60,
        forwarded_allow_ips="127.0.0.1",
        whatsapp_provider="simulated",
    )
    monkeypatch.setattr(auth_module, "get_settings", lambda: local)
    response = raw_client.post(
        "/api/auth/phone/verification/request", headers=ctx["headers"]
    )
    assert response.status_code == 200, response.text
    assert "code" not in response.json()


# ---------- P4 : réattribution d'identité ----------


def _identity_owner(db, *, email: str, phone: str, prove: bool) -> tuple[User, Business]:
    user = User(
        email=email,
        phone_number=phone,
        phone_e164=phone,
        hashed_password=hash_password("Password123!"),
        phone_verified_at=datetime.now(timezone.utc) if prove else None,
        phone_verification_method=pvs.METHOD_WHATSAPP_META if prove else None,
        phone_verified_e164=phone if prove else None,
    )
    db.add(user)
    db.flush()
    business = Business(owner_user_id=user.id, name=f"Biz {email}")
    db.add(business)
    db.flush()
    db.add(
        WhatsAppIdentity(
            user_id=user.id,
            business_id=business.id,
            wa_id=phone,
            wa_id_e164=phone,
            phone_number_id="pn-original",
            verification_method="link_code",
            verified_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return user, business


def _claimant(db, email: str) -> tuple[User, Business]:
    user = User(email=email, hashed_password=hash_password("Password123!"))
    db.add(user)
    db.flush()
    business = Business(owner_user_id=user.id, name=f"Biz {email}")
    db.add(business)
    db.commit()
    return user, business


def test_link_code_cannot_reassign_a_claimed_identity(db_session):
    owner, owner_business = _identity_owner(
        db_session, email="owner@example.com", phone=PHONE, prove=True
    )
    claimant, claimant_business = _claimant(db_session, "claimant@example.com")
    code = create_link_code(db_session, user=claimant, business_id=claimant_business.id)
    db_session.commit()

    answer = redeem_link_code(
        db_session, code=code.code, wa_id=PHONE_DIGITS, phone_number_id="pn-original"
    )
    assert "déjà rattaché" in answer

    db_session.refresh(claimant)
    identity = db_session.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id_e164 == PHONE)
    ).scalar_one()
    assert identity.user_id == owner.id
    assert identity.business_id == owner_business.id
    assert claimant.phone_verified_at is None
    assert claimant.phone_verified_e164 is None
    assert claimant.phone_e164 is None

    conflicts = db_session.execute(
        select(IdentityPhoneConflict).where(
            IdentityPhoneConflict.conflict_type == "whatsapp_identity_reassignment_blocked"
        )
    ).scalars().all()
    assert len(conflicts) == 1
    assert conflicts[0].whatsapp_identity_id == identity.id

    audits = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "whatsapp.identity.reassignment_blocked"
        )
    ).scalars().all()
    assert len(audits) == 1

    # Le code n'a pas été consommé : aucune tentative bloquée ne le brûle.
    from app.models.merchant import WhatsAppLinkCode

    stored_codes = db_session.execute(select(WhatsAppLinkCode)).scalars().all()
    assert len(stored_codes) == 1
    assert stored_codes[0].used_at is None


def test_link_service_refusal_has_no_side_effects(db_session):
    owner, _owner_business = _identity_owner(
        db_session, email="neutral-owner@example.com", phone=PHONE, prove=True
    )
    claimant, claimant_business = _claimant(db_session, "neutral-claimant@example.com")
    code = create_link_code(db_session, user=claimant, business_id=claimant_business.id)
    db_session.commit()

    with pytest.raises(WhatsAppIdentityReassignmentBlocked) as excinfo:
        consume_link_code(
            db_session, code=code.code, wa_id=PHONE_DIGITS, phone_number_id="pn-original"
        )
    assert excinfo.value.status_code == 409
    assert "déjà rattaché" in excinfo.value.message

    with SessionLocal() as fresh:
        assert fresh.execute(select(func.count(IdentityPhoneConflict.id))).scalar_one() == 0
        assert (
            fresh.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.action == "whatsapp.identity.reassignment_blocked"
                )
            ).scalar_one()
            == 0
        )
        still_owner = fresh.execute(
            select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id_e164 == PHONE)
        ).scalar_one()
        assert still_owner.user_id == owner.id


def test_refusal_does_not_commit_foreign_pending_changes(db_session):
    owner, _owner_business = _identity_owner(
        db_session, email="foreign-owner@example.com", phone=PHONE, prove=True
    )
    claimant, claimant_business = _claimant(db_session, "foreign-claimant@example.com")
    code = create_link_code(db_session, user=claimant, business_id=claimant_business.id)
    db_session.commit()

    foreign = Customer(
        business_id=claimant_business.id,
        name="Client en attente",
        normalized_name="client en attente",
    )
    db_session.add(foreign)
    db_session.flush()  # écriture étrangère réellement en attente
    foreign_id = foreign.id
    assert db_session.execute(select(func.count(Customer.id))).scalar_one() == 1

    answer = redeem_link_code(
        db_session, code=code.code, wa_id=PHONE_DIGITS, phone_number_id="pn-original"
    )
    assert "déjà rattaché" in answer

    with SessionLocal() as fresh:
        assert fresh.execute(select(func.count(IdentityPhoneConflict.id))).scalar_one() == 1
        assert (
            fresh.execute(
                select(func.count(AuditLog.id)).where(
                    AuditLog.action == "whatsapp.identity.reassignment_blocked"
                )
            ).scalar_one()
            == 1
        )
        # La modification étrangère n'a pas été validée par le refus.
        assert fresh.get(Customer, foreign_id) is None
        identity = fresh.execute(
            select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id_e164 == PHONE)
        ).scalar_one()
        assert identity.user_id == owner.id

    # Le code de liaison reste utilisable après le refus.
    with SessionLocal() as fresh:
        stored = fresh.execute(select(WhatsAppLinkCode)).scalars().all()
        assert len(stored) == 1 and stored[0].used_at is None

    # Une seconde tentative est refusée de la même manière, sans consommer le code.
    answer2 = redeem_link_code(
        db_session, code=code.code, wa_id=PHONE_DIGITS, phone_number_id="pn-original"
    )
    assert "déjà rattaché" in answer2
    with SessionLocal() as fresh:
        stored = fresh.execute(select(WhatsAppLinkCode)).scalars().all()
        assert len(stored) == 1 and stored[0].used_at is None
        assert fresh.execute(select(func.count(Customer.id))).scalar_one() == 0


def test_authorized_legacy_reassignment_revokes_the_old_proof(db_session):
    owner = User(
        email="legacy@example.com",
        hashed_password=hash_password("Password123!"),
        phone_e164=None,
        phone_verified_at=datetime.now(timezone.utc),
        phone_verification_method=pvs.METHOD_WHATSAPP_META,
        phone_verified_e164=PHONE,
    )
    db_session.add(owner)
    db_session.flush()
    owner_business = Business(owner_user_id=owner.id, name="Legacy")
    db_session.add(owner_business)
    db_session.flush()
    db_session.add(
        WhatsAppIdentity(
            user_id=owner.id,
            business_id=owner_business.id,
            wa_id=PHONE,
            wa_id_e164=PHONE,
            phone_number_id="pn-legacy",
        )
    )
    db_session.commit()

    claimant, claimant_business = _claimant(db_session, "new-owner@example.com")
    code = create_link_code(db_session, user=claimant, business_id=claimant_business.id)
    linked = consume_link_code(
        db_session, code=code.code, wa_id=PHONE_DIGITS, phone_number_id="pn-legacy"
    )

    db_session.refresh(owner)
    db_session.refresh(claimant)
    assert linked.identity.user_id == claimant.id
    assert owner.phone_verified_at is None
    assert owner.phone_verified_e164 is None
    assert owner.phone_verification_method is None
    assert claimant.phone_e164 == PHONE
    assert claimant.phone_verified_e164 == PHONE

    revoked = db_session.execute(
        select(AuditLog).where(AuditLog.action == "whatsapp.identity.proof_revoked")
    ).scalars().all()
    assert len(revoked) == 1


def test_simulator_cannot_consume_a_link_code(client, db_session, auth_context):
    owner, owner_business = _identity_owner(
        db_session, email="sim-owner@example.com", phone=PHONE, prove=True
    )
    code = create_link_code(
        db_session, user=db_session.get(User, auth_context["user"]["id"]),
        business_id=auth_context["business_id"],
    )
    db_session.commit()

    from app.models.merchant import WhatsAppLinkCode

    # Numéro distinct : le simulateur ne peut pas consommer le code LIER.
    response = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": "+22890114455", "text": f"LIER {code.code}"},
    )
    assert response.status_code == 200, response.text

    identity = db_session.execute(
        select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id_e164 == PHONE)
    ).scalar_one()
    assert identity.user_id == owner.id
    assert identity.business_id == owner_business.id
    stored_codes = db_session.execute(select(WhatsAppLinkCode)).scalars().all()
    assert len(stored_codes) == 1
    assert stored_codes[0].used_at is None


def test_private_responses_are_never_cacheable(client):
    """Les réponses contenant des données financières ne doivent pas être mises en cache."""
    for path in ("/api/transactions", "/api/reports/summary", "/health"):
        response = client.get(path)
        assert response.headers.get("X-Content-Type-Options") == "nosniff", path
    private = client.get("/api/transactions")
    assert private.headers.get("Cache-Control") == "no-store"
    assert private.headers.get("Pragma") == "no-cache"
    # /health n'expose aucune donnée : pas de cache imposé côté application.
    assert client.get("/health").headers.get("Cache-Control") is None
