import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

# Configure isolated SQLite DB before importing app modules that build engines.
# Chaque processus pytest reçoit son propre fichier (BIZ_TEST_DB_PATH reste
# prioritaire) : deux suites lancées en parallèle ne se suppriment plus la
# base l'une de l'autre à l'import (erreur « disk I/O » observée en Mission 13).
TEST_DB_PATH = Path(
    os.environ.get(
        "BIZ_TEST_DB_PATH",
        str(Path(tempfile.gettempdir()) / f"bizsense-test-{os.getpid()}.db"),
    )
)
# Par défaut, la suite utilise SQLite pour rester rapide et isolée. Le job CI
# PostgreSQL active explicitement ``BIZ_TEST_USE_POSTGRES=1`` pour faire tourner
# les tests qui exigent de vraies transactions concurrentes.
_USE_POSTGRES = os.environ.get("BIZ_TEST_USE_POSTGRES") == "1"
if _USE_POSTGRES:
    _postgres_url = os.environ.get("BIZSENSE_TEST_POSTGRES_URL")
    if not _postgres_url:
        raise RuntimeError(
            "BIZ_TEST_USE_POSTGRES=1 requires BIZSENSE_TEST_POSTGRES_URL"
        )
    os.environ["DATABASE_URL"] = _postgres_url
else:
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()
    os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["WHATSAPP_PROVIDER"] = "simulated"
# Identifiant factice pour les tests de supervision ; aucun appel réseau.
os.environ["WHATSAPP_PHONE_NUMBER_ID"] = "1234567890"
# Les tests ont besoin du code OTP : exposition explicitement activée, en local seulement.
os.environ["PHONE_VERIFICATION_EXPOSE_CODE"] = "true"
# Un backend/.env réel ne doit jamais déclencher d'appel payant pendant les tests.
os.environ["RODIUM_API_KEY"] = ""
os.environ["RODIUM_MODEL"] = ""
os.environ["RODIUM_FALLBACK_MODELS"] = ""
os.environ["FINANCIAL_ANALYSIS_PROVIDER"] = "none"
os.environ["TRANSCRIPTION_PROVIDER"] = "none"
os.environ["SALE_EXTRACTION_PROVIDER"] = "simulated"
os.environ["MESSAGE_UNDERSTANDING_PROVIDER"] = "none"

from app.api.deps import _simulated_provider  # noqa: E402
from app.api.routes.auth import (  # noqa: E402
    google_login_limiter,
    login_rate_limiter,
    registration_limiter,
    reset_request_ip_limiter,
)
from app.api.routes.onboarding import access_exchange_limiter  # noqa: E402
from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.schema_compat import expected_revision, reset_log_state  # noqa: E402


def _stamp_schema_head() -> None:
    """Aligne la base de test sur la tête Alembic du code.

    ``create_all`` ne crée pas ``alembic_version``. Sans ce tampon, le contrôle
    de compatibilité de ``/health/ready`` verrait une base non migrée et ferait
    échouer tous les tests qui interrogent la readiness.

    La table survit à ``drop_all`` (elle n'est pas dans les métadonnées) : on la
    crée au besoin au lieu de la recréer à chaque test, et on ne la remplit que
    si le test précédent a laissé une autre révision. Chaque test repart ainsi
    d'un état connu, sans coût de DDL systématique.
    """
    head = expected_revision()
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS alembic_version ("
            "version_num VARCHAR(128) NOT NULL PRIMARY KEY)"
        )
        current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        if current == head:
            return
        connection.execute(text("DELETE FROM alembic_version"))
        if head:
            connection.execute(
                text("INSERT INTO alembic_version (version_num) VALUES (:revision)"),
                {"revision": head},
            )


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    _stamp_schema_head()
    # L'état de journalisation du contrôle de schéma est global au module : le
    # réinitialiser évite qu'un test hérite d'une transition déjà consommée.
    reset_log_state()
    _simulated_provider.clear()
    login_rate_limiter.clear()
    registration_limiter.clear()
    reset_request_ip_limiter.clear()
    google_login_limiter.clear()
    access_exchange_limiter.clear()
    yield
    _simulated_provider.clear()
    login_rate_limiter.clear()
    registration_limiter.clear()
    reset_request_ip_limiter.clear()
    google_login_limiter.clear()
    access_exchange_limiter.clear()


def _register_user(client: TestClient, *, email: str, password: str = "Password123!", phone_number: str | None = None, display_name: str | None = None, business_name: str | None = None, verify: bool = True):
    payload = {
        "email": email,
        "password": password,
        "display_name": display_name,
        "phone_number": phone_number,
        "business_name": business_name,
        "accept_terms": True,
    }
    resp = client.post("/api/auth/register", json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    if verify and data.get("verification_token"):
        v = client.post("/api/auth/verify", json={"token": data["verification_token"]})
        assert v.status_code == 200, v.text
        data["user"] = v.json()["user"]
    return {
        "user": data["user"],
        "business_id": data["business_id"],
        "token": data["access_token"],
        "headers": {"Authorization": f"Bearer {data['access_token']}"},
        "verification_token": data.get("verification_token"),
        "raw": data,
    }


@pytest.fixture()
def raw_client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth_context(raw_client):
    return _register_user(raw_client, email="merchant@example.com", display_name="Merchant", business_name="Boutique Test")


@pytest.fixture()
def auth_headers(auth_context):
    return auth_context["headers"]


@pytest.fixture()
def client(raw_client, auth_headers):
    """Default client: authenticated as a test merchant.

    Use `raw_client` for unauthenticated requests or to register/login other users.
    """
    orig_request = raw_client.request

    def _request(method, url, **kwargs):
        headers = kwargs.get("headers")
        if headers is None:
            headers = {}
        else:
            # make a mutable copy
            headers = dict(headers)
        if headers.pop("X-No-Auth", None) != "1":
            for k, v in auth_headers.items():
                headers.setdefault(k, v)
        kwargs["headers"] = headers
        return orig_request(method, url, **kwargs)

    raw_client.request = _request
    return raw_client


@pytest.fixture()
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def register_user(client: TestClient, *, email: str, password: str = "Password123!", phone_number: str | None = None, display_name: str | None = None, business_name: str | None = None, verify: bool = True):
    return _register_user(client, email=email, password=password, phone_number=phone_number, display_name=display_name, business_name=business_name, verify=verify)
