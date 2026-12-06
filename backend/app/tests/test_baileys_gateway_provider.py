import asyncio
import json

import httpx
import pytest

from app.messaging.baileys import BaileysGatewayError, BaileysGatewayProvider


def _provider(transport):
    return BaileysGatewayProvider(
        base_url="https://gw.example.test",
        token="secret-token-for-test-000000000000",
        transport=transport,
    )


def test_baileys_provider_posts_send_with_token_and_payload():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["token"] = request.headers.get("x-bizsense-internal-token")
        captured["body"] = request.read()
        return httpx.Response(200, json={"sent": True, "external_id": "ext-1"})

    provider = _provider(httpx.MockTransport(handler))

    async def run():
        return await provider.send_text(
            "22890000001",
            "Bonjour, voici ton bilan.",
            metadata={"external_id": "ext-1"},
        )

    result = asyncio.run(run())
    assert result["accepted"] is True
    assert captured["url"] == "https://gw.example.test/send"
    assert captured["token"] == "secret-token-for-test-000000000000"
    body = json.loads(captured["body"])
    assert body == {
        "to_number": "22890000001",
        "text": "Bonjour, voici ton bilan.",
        "external_id": "ext-1",
    }


def test_baileys_provider_surfaces_gateway_http_errors_without_leak():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "gateway not connected"})

    provider = _provider(httpx.MockTransport(handler))

    async def run():
        with pytest.raises(BaileysGatewayError) as excinfo:
            await provider.send_text("22890000001", "texte")
        return str(excinfo.value)

    message = asyncio.run(run())
    assert "503" in message
    assert "secret-token" not in message


def test_get_messaging_provider_selects_baileys_when_configured(monkeypatch):
    from app.api.deps import get_messaging_provider
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_provider", "baileys", raising=False)
    monkeypatch.setattr(
        settings, "baileys_internal_token", "t" * 40, raising=False
    )
    monkeypatch.setenv("BAILEYS_GATEWAY_URL", "https://gw.example.test")
    provider = get_messaging_provider()
    assert isinstance(provider, BaileysGatewayProvider)


def test_get_messaging_provider_falls_back_to_simulated_without_gateway_url(monkeypatch):
    from app.api.deps import get_messaging_provider
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_provider", "baileys", raising=False)
    monkeypatch.setattr(
        settings, "baileys_internal_token", "t" * 40, raising=False
    )
    monkeypatch.delenv("BAILEYS_GATEWAY_URL", raising=False)
    provider = get_messaging_provider()
    assert provider.channel == "whatsapp_simulated"
