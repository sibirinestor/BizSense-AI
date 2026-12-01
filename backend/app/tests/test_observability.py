"""Tests de l'observabilité minimale (M3).

Couvre : génération et propagation du request ID, logs JSON corrélés, erreurs
HTTP et exceptions inattendues, absence de fuite de données sensibles.
"""

from __future__ import annotations

import json
import logging
import re
import sys

import pytest
from fastapi import APIRouter

from app.core.logging_setup import JsonFormatter, redact_value
from app.core.request_context import REQUEST_ID_HEADER, get_request_id
from app.main import app as fastapi_app

_HEX_ID = re.compile(r"^[0-9a-f]{32}$")


class _CollectingHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture()
def access_logs():
    """Capture les enregistrements émis pendant la requête.

    Le handler est branché après le démarrage de l'application, car le
    démarrage réinstalle la configuration de logging.
    """
    handler = _CollectingHandler()
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        yield handler
    finally:
        root.removeHandler(handler)


def test_request_id_is_generated_returned_and_unique(raw_client):
    first = raw_client.get("/health")
    second = raw_client.get("/health")

    first_id = first.headers[REQUEST_ID_HEADER]
    second_id = second.headers[REQUEST_ID_HEADER]
    assert _HEX_ID.match(first_id)
    assert _HEX_ID.match(second_id)
    assert first_id != second_id


def test_valid_incoming_request_id_is_preserved(raw_client):
    provided = "client-trace.42-abc"
    response = raw_client.get("/health", headers={REQUEST_ID_HEADER: provided})
    assert response.headers[REQUEST_ID_HEADER] == provided


@pytest.mark.parametrize(
    "incoming",
    ["short", "with space and !", "x" * 200, "../../etc/passwd", "<script>"],
)
def test_invalid_incoming_request_id_is_replaced(raw_client, incoming):
    response = raw_client.get("/health", headers={REQUEST_ID_HEADER: incoming})
    returned = response.headers[REQUEST_ID_HEADER]
    assert returned != incoming
    assert _HEX_ID.match(returned)


def test_validation_error_carries_request_id_without_echoing_input(raw_client):
    secret_password = "p@ss-very-secret-1"
    response = raw_client.post(
        "/api/auth/register",
        json={
            "email": "not-an-email",
            "password": "short",
            "accept_terms": True,
            "secret_hint": secret_password,
        },
    )

    assert response.status_code == 422
    request_id = response.headers[REQUEST_ID_HEADER]
    payload = response.json()
    assert payload["request_id"] == request_id
    assert all("input" not in item and "ctx" not in item for item in payload["detail"])
    assert "not-an-email" not in response.text
    assert secret_password not in response.text
    assert '"input"' not in response.text


def test_unhandled_exception_returns_generic_error_with_request_id(raw_client):
    probe = APIRouter()

    @probe.get("/__observability_probe")
    def _probe() -> None:  # pragma: no cover - levée volontaire
        raise RuntimeError("boom with token=super-secret-value")

    fastapi_app.include_router(probe)
    try:
        response = raw_client.get("/__observability_probe")
    finally:
        fastapi_app.router.routes = [
            route
            for route in fastapi_app.router.routes
            if getattr(route, "path", None) != "/__observability_probe"
        ]

    assert response.status_code == 500
    request_id = response.headers[REQUEST_ID_HEADER]
    body = response.json()
    assert body == {"detail": "Internal server error", "request_id": request_id}
    assert "boom" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


def test_body_limit_error_carries_request_id(raw_client):
    response = raw_client.post(
        "/api/auth/register",
        headers={"Content-Type": "application/json", "Content-Length": "999999999"},
        content=b"{}",
    )

    assert response.status_code == 413
    assert _HEX_ID.match(response.headers[REQUEST_ID_HEADER])


def test_access_log_is_json_correlated_and_uses_route_template(raw_client, access_logs):
    request_id = "trace-access-log-1"
    response = raw_client.get(
        "/api/unknown/123e4567-e89b-12d3-a456-426614174000",
        headers={REQUEST_ID_HEADER: request_id},
    )
    assert response.status_code == 404

    formatter = JsonFormatter(service="test", environment="test")
    entries = [
        json.loads(formatter.format(record))
        for record in access_logs.records
        if getattr(record, "event", None) == "http_request"
    ]
    matching = [entry for entry in entries if entry["request_id"] == request_id]
    assert len(matching) == 1
    entry = matching[0]
    assert entry["method"] == "GET"
    assert entry["status"] == 404
    assert entry["route"] == "/api/unknown/{id}"
    assert isinstance(entry["duration_ms"], (int, float))
    assert "123e4567" not in json.dumps(entry)


def test_unhandled_exception_log_hides_secret_but_keeps_trace(access_logs):
    formatter = JsonFormatter(service="test", environment="test")
    try:
        raise ValueError("token=super-secret-value rejeté")
    except ValueError:
        record = logging.LogRecord(
            name="bizsense.access",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Unhandled exception",
            args=(),
            exc_info=sys.exc_info(),
        )
    record.request_id = "trace-error-1"

    entry = json.loads(formatter.format(record))

    assert entry["request_id"] == "trace-error-1"
    assert "ValueError" in entry["exception"]
    assert "super-secret-value" not in json.dumps(entry)


def test_logs_redact_secrets_tokens_and_phone_numbers():
    formatter = JsonFormatter(service="test", environment="test")
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="appel avec Bearer abcdef1234567890 et +228 90 12 34 56",
        args=(),
        exc_info=None,
    )
    record.event = "external_call"
    record.api_key = "sk-live-1234567890"
    record.password = "mot-de-passe"
    record.payload = {"message": "Bonjour, je vendais 5000 F de riz"}
    record.amount = 5000

    entry = json.loads(formatter.format(record))

    dumped = json.dumps(entry)
    assert "abcdef1234567890" not in dumped
    assert "90 12 34 56" not in dumped
    assert "sk-live-1234567890" not in dumped
    assert "mot-de-passe" not in dumped
    assert entry["api_key"] == "[REDACTED]"
    assert entry["password"] == "[REDACTED]"
    assert entry["payload"] == "[OMITTED]"
    assert entry["amount"] == "[OMITTED]"
    assert "5000" not in dumped
    assert entry["event"] == "external_call"
    assert entry["request_id"] == "-"


def test_redact_value_bounds_nested_payloads():
    redacted = redact_value(
        "details",
        {"nested": {"deeper": {"deepest": {"too_deep": {"value": "x"}}}}, "token": "secret"},
    )
    assert redacted["token"] == "[REDACTED]"
    assert "[REDACTED_DEPTH]" in json.dumps(redacted)


def test_request_context_is_reset_between_requests(raw_client):
    raw_client.get("/health")
    assert get_request_id() == "-"
