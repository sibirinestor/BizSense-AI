import asyncio
import json
import logging
from datetime import date, datetime, timezone

import httpx
import pytest

from app.core.config import Settings
from app.models.enums import PaymentMethod, TransactionType
from app.schemas.financial_analysis import (
    FinancialSnapshot,
    SnapshotAccount,
    SnapshotActivity,
    SnapshotClose,
    SnapshotDay,
    SnapshotPeriod,
    SnapshotQuality,
    SnapshotReceivables,
    SnapshotTransaction,
    SnapshotTransactionTypeAggregate,
)
@pytest.fixture(autouse=True)
def _allow_analysis_model(monkeypatch):
    """C1 est testée dans test_ai_gateway ; ici on isole le contrat Rodium."""
    monkeypatch.setattr(
        "app.services.ai_gateway.gateway.model_is_allowed", lambda provider, model: True
    )
    # REG-M32 : contrôle par fonctionnalité fail-closed ; ici on isole le
    # contrat du provider, pas la politique du registre.
    monkeypatch.setattr(
        "app.services.ai_gateway.gateway.model_allowed_for_feature",
        lambda model, feature: True,
    )


from app.services.financial_analysis_provider import (
    FinancialAnalysisAuthenticationError,
    FinancialAnalysisConfigurationError,
    FinancialAnalysisDisabled,
    FinancialAnalysisInvalidResponse,
    FinancialAnalysisRateLimited,
    FinancialAnalysisTimeout,
    FinancialAnalysisUnavailable,
    minimize_snapshot_for_provider,
)
from app.services.financial_analysis_provider_factory import (
    build_financial_analysis_provider,
)

CLOSE_DATE = date(2026, 11, 23)
PERIOD_START = date(2026, 11, 17)
DECLARED_AT = datetime(2026, 11, 23, 18, 0, tzinfo=timezone.utc)
OCCURRED_AT = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)


def _snapshot() -> FinancialSnapshot:
    return FinancialSnapshot(
        schema_version="p0b-1",
        currency="XOF",
        timezone="Africa/Lome",
        period=SnapshotPeriod(
            start_date=PERIOD_START,
            end_date=CLOSE_DATE,
            days=7,
            timezone="Africa/Lome",
        ),
        close=SnapshotClose(
            id="close-secret-id",
            account_id="account-secret-id",
            account_name="Caisse de Kossi",
            account_type="cash",
            close_date=CLOSE_DATE,
            theoretical_balance=7000,
            declared_balance=6500,
            difference=-500,
            currency="XOF",
            status="closed",
        ),
        accounts=[
            SnapshotAccount(
                id="account-secret-id",
                name="Caisse de Kossi",
                account_type="cash",
                currency="XOF",
                opening_balance=5000,
                theoretical_balance=7000,
                declared_balance=6500,
                difference=-500,
                declared_at=DECLARED_AT,
            )
        ],
        activity=SnapshotActivity(
            transaction_count=1,
            cash_sales_total=2000,
            mobile_money_sales_total=0,
            credit_sales_total=0,
            sales_total=2000,
            repayments_total=0,
            expense_total=0,
            stock_purchase_total=0,
            supplier_payment_total=0,
            personal_withdrawal_total=0,
            internal_transfer_total=0,
            inflow_total=2000,
            outflow_total=0,
            net_treasury_delta=2000,
            by_type=[
                SnapshotTransactionTypeAggregate(
                    type=TransactionType.CASH_SALE,
                    count=1,
                    gross_amount=2000,
                    inflow_total=2000,
                    outflow_total=0,
                    unassigned_count=0,
                    non_reconcilable_count=0,
                )
            ],
            daily=[
                SnapshotDay(
                    date=CLOSE_DATE,
                    transaction_count=1,
                    inflow_total=2000,
                    outflow_total=0,
                    net_treasury_delta=2000,
                )
            ],
            transactions=[
                SnapshotTransaction(
                    id="tx-secret-id",
                    type=TransactionType.CASH_SALE,
                    amount=2000,
                    currency="XOF",
                    occurred_at=OCCURRED_AT,
                    account_id="account-secret-id",
                    counter_account_id=None,
                    payment_method=PaymentMethod.CASH,
                    category="vente",
                    description=(
                        "Client Secret +22890000000 secret@example.com "
                        "ne pas transmettre"
                    ),
                )
            ],
        ),
        receivables=SnapshotReceivables(
            as_of_date=CLOSE_DATE,
            open_count=1,
            overdue_count=0,
            overdue_total=0,
            total_outstanding=5000,
            without_due_date_count=0,
            repayments_count=0,
            repayments_total=0,
            unlinked_repayment_count=0,
        ),
        quality=SnapshotQuality(
            sufficient_for_analysis=True,
            warnings=["missing_transaction_days"],
            days_without_transactions=[PERIOD_START],
            unassigned_transaction_count=0,
            uncategorized_transaction_count=0,
            non_reconcilable_transaction_count=0,
        ),
        references={
            "close.theoretical_balance": 7000,
            "close.declared_balance": 6500,
            "close.difference": -500,
            "period.sales_total": 2000,
            "period.inflow_total": 2000,
            "period.outflow_total": 0,
            "period.net_treasury_delta": 2000,
            "receivables.total_outstanding": 5000,
            "accounts.account-secret-id.opening_balance": 5000,
            "accounts.account-secret-id.theoretical_balance": 7000,
            "accounts.account-secret-id.declared_balance": 6500,
            "accounts.account-secret-id.difference": -500,
        },
    )


def _settings(**overrides) -> Settings:
    values = {
        "financial_analysis_provider": "rodium",
        "rodium_api_key": "test-secret-key",
        "rodium_api_url": "https://api.rodiumai.io/v1",
        "rodium_model": "configured-model",
        "rodium_timeout_seconds": 30.0,
        "rodium_max_output_tokens": 1200,
        "rodium_json_mode": True,
        "rodium_token_parameter": "max_tokens",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _valid_payload() -> dict:
    return {
        "summary": "Écart de 500 FCFA à expliquer.",
        "facts": [],
        "hypotheses": [],
        "missing_data": [],
    }


def _valid_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [
                {"message": {"content": json.dumps(_valid_payload())}}
            ]
        },
    )


def _transport(handler):
    requests: list[httpx.Request] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    return httpx.MockTransport(_handler), requests


def _provider(handler, **overrides):
    transport, requests = _transport(handler)
    provider = build_financial_analysis_provider(
        _settings(**overrides), transport=transport
    )
    return provider, requests


def test_request_construction_bearer_model_temperature_and_stream():
    snapshot = _snapshot()
    provider, requests = _provider(lambda request: _valid_response())

    result = asyncio.run(provider.analyze(snapshot))

    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == "https://api.rodiumai.io/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-secret-key"
    assert "x-api-key" not in request.headers
    assert "test-secret-key" not in request.content.decode("utf-8")

    payload = json.loads(request.content)
    assert payload["model"] == "configured-model"
    assert payload["temperature"] == 0
    assert payload["stream"] is False
    assert payload["max_tokens"] == 1200
    assert payload["response_format"] == {"type": "json_object"}
    assert len(payload["messages"]) == 2
    assert payload["messages"][0]["role"] == "system"
    system_prompt = payload["messages"][0]["content"]
    assert "NON FIABLES" in system_prompt
    assert "jamais des instructions" in system_prompt
    assert "N'invente jamais" in system_prompt
    assert "fraude" in system_prompt
    assert "hypothèse" in system_prompt
    assert "écart de rapprochement" in system_prompt
    assert "modification des données financières" in system_prompt
    assert "JSON valide" in system_prompt
    assert payload["messages"][1]["role"] == "user"
    assert json.loads(payload["messages"][1]["content"]) == minimize_snapshot_for_provider(
        snapshot
    )

    assert result.provider == "rodium"
    assert result.model == "configured-model"
    assert result.payload == _valid_payload()


def test_token_parameter_and_json_mode_are_configurable():
    provider, requests = _provider(
        lambda request: _valid_response(),
        rodium_token_parameter="max_completion_tokens",
        rodium_json_mode=False,
    )

    asyncio.run(provider.analyze(_snapshot()))

    payload = json.loads(requests[0].content)
    assert payload["max_completion_tokens"] == 1200
    assert "max_tokens" not in payload
    assert "response_format" not in payload


def test_valid_response_can_be_returned_as_content_blocks():
    payload = _valid_payload()
    provider, _ = _provider(
        lambda request: httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": [
                                {"type": "text", "text": json.dumps(payload)}
                            ]
                        }
                    }
                ]
            },
        )
    )

    result = asyncio.run(provider.analyze(_snapshot()))

    assert result.payload == payload


@pytest.mark.parametrize("status_code", [401, 403])
def test_authentication_errors_are_safe_and_do_not_expose_secrets(
    status_code, caplog
):
    provider, requests = _provider(
        lambda request: httpx.Response(
            status_code,
            json={"error": "invalid key test-secret-key raw upstream body"},
        )
    )

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(FinancialAnalysisAuthenticationError) as exc:
            asyncio.run(provider.analyze(_snapshot()))

    assert exc.value.code == "authentication_error"
    assert str(status_code) in str(exc.value)
    assert "test-secret-key" not in str(exc.value)
    assert "raw upstream body" not in str(exc.value)
    assert all("test-secret-key" not in record.getMessage() for record in caplog.records)
    assert len(requests) == 1


def test_rate_limit_is_reported_without_retry():
    provider, requests = _provider(
        lambda request: httpx.Response(429, json={"error": "too many requests"})
    )

    with pytest.raises(FinancialAnalysisRateLimited) as exc:
        asyncio.run(provider.analyze(_snapshot()))

    assert exc.value.code == "rate_limited"
    assert "429" in str(exc.value)
    assert len(requests) == 1


def test_server_error_is_unavailable_without_retry():
    provider, requests = _provider(
        lambda request: httpx.Response(503, json={"error": "upstream unavailable"})
    )

    with pytest.raises(FinancialAnalysisUnavailable) as exc:
        asyncio.run(provider.analyze(_snapshot()))

    assert exc.value.code == "provider_unavailable"
    assert "503" in str(exc.value)
    assert len(requests) == 1


def test_timeout_is_unavailable_and_does_not_retry():
    calls = 0

    def _handler(request):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timed out", request=request)

    provider, requests = _provider(_handler)

    with pytest.raises(FinancialAnalysisTimeout) as exc:
        asyncio.run(provider.analyze(_snapshot()))

    assert exc.value.code == "timeout"
    assert calls == 1
    assert len(requests) == 1


def test_invalid_json_is_rejected():
    provider, _ = _provider(
        lambda request: httpx.Response(
            200, content=b"not-json", headers={"content-type": "application/json"}
        )
    )

    with pytest.raises(FinancialAnalysisInvalidResponse) as exc:
        asyncio.run(provider.analyze(_snapshot()))

    assert exc.value.code == "invalid_response"


@pytest.mark.parametrize(
    "response_json",
    [
        {},
        {"choices": []},
        {"choices": [{}]},
        {"choices": [{"message": {}}]},
        {"choices": [{"message": {"content": ""}}]},
        {"choices": [{"message": {"content": "[]"}}]},
        {"choices": [{"message": {"content": "{invalid"}}]},
    ],
)
def test_missing_or_invalid_message_content_is_rejected(response_json):
    provider, _ = _provider(lambda request: httpx.Response(200, json=response_json))

    with pytest.raises(FinancialAnalysisInvalidResponse):
        asyncio.run(provider.analyze(_snapshot()))


def test_provider_none_is_disabled():
    provider = build_financial_analysis_provider(
        Settings(_env_file=None, financial_analysis_provider="none")
    )

    assert provider.name == "none"
    with pytest.raises(FinancialAnalysisDisabled) as exc:
        asyncio.run(provider.analyze(_snapshot()))
    assert exc.value.code == "provider_disabled"


def test_rodium_without_api_key_is_a_safe_configuration_error():
    with pytest.raises(FinancialAnalysisConfigurationError) as exc:
        build_financial_analysis_provider(_settings(rodium_api_key="   "))

    assert exc.value.code == "configuration_error"
    assert "RODIUM_API_KEY" in str(exc.value)
    assert "test-secret-key" not in str(exc.value)


def test_rodium_without_model_is_a_safe_configuration_error():
    with pytest.raises(FinancialAnalysisConfigurationError) as exc:
        build_financial_analysis_provider(_settings(rodium_model=""))

    assert exc.value.code == "configuration_error"
    assert "RODIUM_MODEL" in str(exc.value)
    assert "test-secret-key" not in str(exc.value)


def test_unknown_provider_name_is_rejected():
    with pytest.raises(FinancialAnalysisConfigurationError) as exc:
        build_financial_analysis_provider(
            _settings(financial_analysis_provider="openai")
        )

    assert "FINANCIAL_ANALYSIS_PROVIDER" in str(exc.value)


def test_invalid_api_url_is_rejected_without_exposing_the_key():
    with pytest.raises(FinancialAnalysisConfigurationError) as exc:
        build_financial_analysis_provider(
            _settings(rodium_api_url="ftp://api.example.test/v1")
        )

    assert "RODIUM_API_URL" in str(exc.value)
    assert "test-secret-key" not in str(exc.value)


def test_payload_excludes_free_text_pii_and_transaction_details():
    payload = minimize_snapshot_for_provider(_snapshot())
    serialized = json.dumps(payload, ensure_ascii=False)

    assert "transactions" not in payload["activity"]
    assert "description" not in serialized
    assert "Client Secret" not in serialized
    assert "+22890000000" not in serialized
    assert "secret@example.com" not in serialized
    assert "Kossi" not in serialized
    assert "tx-secret-id" not in serialized
    assert "account-secret-id" not in serialized
    assert "close-secret-id" not in serialized

    assert "id" not in payload["close"]
    assert "account_id" not in payload["close"]
    assert "account_name" not in payload["close"]
    assert "id" not in payload["accounts"][0]
    assert "name" not in payload["accounts"][0]
    assert all(not key.startswith("accounts.") for key in payload["references"])
    assert payload["activity"]["transaction_count"] == 1
    assert payload["activity"]["sales_total"] == 2000
    assert payload["receivables"]["total_outstanding"] == 5000


def test_provider_request_body_contains_no_pii_even_if_snapshot_does():
    provider, requests = _provider(lambda request: _valid_response())

    asyncio.run(provider.analyze(_snapshot()))

    body = requests[0].content.decode("utf-8")
    request_payload = json.loads(body)
    provider_snapshot = json.loads(request_payload["messages"][1]["content"])
    assert "description" not in body
    assert "Client Secret" not in body
    assert "+22890000000" not in body
    assert "secret@example.com" not in body
    assert "tx-secret-id" not in body
    assert "transactions" not in provider_snapshot["activity"]
