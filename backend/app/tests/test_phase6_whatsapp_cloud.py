from __future__ import annotations

import asyncio

import httpx
import pytest

from app.integrations.whatsapp_cloud import (
    WhatsAppCloudError,
    WhatsAppCloudProvider,
    verify_webhook_signature,
)


def _provider(handler) -> WhatsAppCloudProvider:
    return WhatsAppCloudProvider(
        access_token="secret-token",
        phone_number_id="123456",
        api_version="v21.0",
        base_url="https://graph.example",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_send_text_calls_graph_with_bearer_and_returns_message_id():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content
        return httpx.Response(200, json={"messages": [{"id": "wamid.out.1"}]})

    result = await _provider(handler).send_text("22890000000", "Bonjour")
    assert result["external_message_id"] == "wamid.out.1"
    assert seen["url"] == "https://graph.example/v21.0/123456/messages"
    assert seen["auth"] == "Bearer secret-token"
    assert b"Bonjour" in seen["body"]


@pytest.mark.asyncio
async def test_send_text_error_does_not_leak_body():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad token"})

    with pytest.raises(WhatsAppCloudError) as exc:
        await _provider(handler).send_text("22890000000", "Bonjour")
    assert "401" in str(exc.value)
    assert "bad token" not in str(exc.value)


@pytest.mark.asyncio
async def test_download_media_two_steps_and_streaming_limit():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/media-1"):
            return httpx.Response(
                200,
                json={
                    "url": "https://lookaside.example/audio.ogg",
                    "mime_type": "audio/ogg",
                    "file_size": "4",
                },
            )
        assert request.headers.get("authorization") == "Bearer secret-token"
        return httpx.Response(200, content=b"abcd", headers={"content-type": "audio/ogg"})

    content, mime = await _provider(handler).download_media("media-1", max_bytes=10)
    assert content == b"abcd"
    assert mime == "audio/ogg"


@pytest.mark.asyncio
async def test_download_media_rejects_declared_oversize_without_download():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(
            200,
            json={"url": "https://lookaside.example/big.ogg", "file_size": 999999},
        )

    with pytest.raises(WhatsAppCloudError):
        await _provider(handler).download_media("media-1", max_bytes=10)
    assert len(calls) == 1


def test_download_media_rejects_invalid_metadata_json():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json", headers={"content-type": "application/json"})

    with pytest.raises(WhatsAppCloudError) as exc:
        asyncio.run(_provider(handler).download_media("media-invalid", max_bytes=10))
    assert "not valid JSON" in str(exc.value)


def test_signature_verification_is_strict():
    raw = b'{"object":"whatsapp_business_account"}'
    import hashlib
    import hmac

    signature = "sha256=" + hmac.new(b"secret", raw, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(raw, signature, "secret") is True
    assert verify_webhook_signature(raw + b"x", signature, "secret") is False
    assert verify_webhook_signature(raw, signature, "") is False
    assert verify_webhook_signature(raw, None, "secret") is False
    assert verify_webhook_signature(raw, "sha1=abc", "secret") is False
