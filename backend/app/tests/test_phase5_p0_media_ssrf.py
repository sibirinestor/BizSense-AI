from __future__ import annotations

import socket

import httpx
import pytest

from app.schemas.conversation import SimulatedInboundMessage
from app.services import message_processor


PUBLIC_IP = "93.184.216.34"


def _fake_getaddrinfo(ip: str):
    def _inner(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]
    return _inner


def _payload(url: str, **kwargs) -> SimulatedInboundMessage:
    return SimulatedInboundMessage(from_number="+22890000000", media_url=url, **kwargs)


def test_http_public_allowed(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    assert message_processor._validate_media_url("http://example.com/audio.ogg") == "http://example.com/audio.ogg"


def test_https_public_allowed(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    assert message_processor._validate_media_url("https://example.com/audio.ogg") == "https://example.com/audio.ogg"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/audio.ogg",
        "http://127.0.0.1/audio.ogg",
        "http://10.0.0.5/audio.ogg",
        "http://192.168.1.10/audio.ogg",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/audio.ogg",
        "http://240.0.0.1/audio.ogg",
        "http://printer.local/audio.ogg",
        "http://user:pass@example.com/audio.ogg",
        "ftp://example.com/audio.ogg",
        "file:///etc/passwd",
        "http:///audio.ogg",
    ],
)
def test_disallowed_urls_rejected(url):
    with pytest.raises(ValueError):
        message_processor._validate_media_url(url)


def test_hostname_resolving_to_private_rejected(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo("10.1.2.3"))
    with pytest.raises(ValueError):
        message_processor._validate_media_url("http://internal.example.com/audio.ogg")


def test_dns_failure_rejected(monkeypatch):
    def _boom(host, port, *args, **kwargs):
        raise socket.gaierror("no resolution")
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _boom)
    with pytest.raises(ValueError):
        message_processor._validate_media_url("http://does-not-exist.example/audio.ogg")


class FakeResponse:
    def __init__(self, *, status_code=200, headers=None, content=b"", redirect=False, url="https://example.com/a.ogg", extensions=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._content = content
        self.is_redirect = redirect
        self.url = url
        self.extensions = extensions or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("GET", str(self.url))
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError("error", request=request, response=response)

    async def aiter_bytes(self):
        yield self._content


class FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url):
        resp = self._responses.pop(0)
        resp.url = url
        return resp


def _patch_client(monkeypatch, responses):
    monkeypatch.setattr(message_processor.httpx, "AsyncClient", lambda *a, **k: FakeClient(responses))


@pytest.mark.asyncio
async def test_successful_download_returns_bytes(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    _patch_client(monkeypatch, [FakeResponse(headers={"content-type": "audio/ogg"}, content=b"abc")])
    data = await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())
    assert data == b"abc"


@pytest.mark.asyncio
async def test_redirect_to_private_rejected(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    responses = [FakeResponse(status_code=302, redirect=True, headers={"location": "http://10.0.0.5/a.ogg"})]
    _patch_client(monkeypatch, responses)
    with pytest.raises(ValueError):
        await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())


@pytest.mark.asyncio
async def test_redirect_to_localhost_rejected(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    responses = [FakeResponse(status_code=302, redirect=True, headers={"location": "http://localhost/a.ogg"})]
    _patch_client(monkeypatch, responses)
    with pytest.raises(ValueError):
        await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())


@pytest.mark.asyncio
async def test_content_length_over_limit_rejected(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    too_big = str(11 * 1024 * 1024)
    _patch_client(monkeypatch, [FakeResponse(headers={"content-type": "audio/ogg", "content-length": too_big})])
    with pytest.raises(ValueError) as exc:
        await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())
    assert str(exc.value) == "audio_too_large"


@pytest.mark.asyncio
async def test_streamed_size_over_limit_rejected(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    _patch_client(monkeypatch, [FakeResponse(headers={"content-type": "audio/ogg"}, content=b"x" * (11 * 1024 * 1024))])
    with pytest.raises(ValueError) as exc:
        await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())
    assert str(exc.value) == "audio_too_large"


@pytest.mark.asyncio
async def test_forbidden_content_type_rejected(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))
    _patch_client(monkeypatch, [FakeResponse(headers={"content-type": "text/html"}, content=b"<html></html>")])
    with pytest.raises(ValueError) as exc:
        await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())
    assert str(exc.value) == "unsupported_audio_content_type"


@pytest.mark.asyncio
async def test_timeout_propagates(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))

    class TimeoutClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url):
            raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(message_processor.httpx, "AsyncClient", lambda *a, **k: TimeoutClient())
    with pytest.raises(httpx.HTTPError):
        await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())


@pytest.mark.asyncio
async def test_connected_peer_private_rejected(monkeypatch):
    monkeypatch.setattr(message_processor.socket, "getaddrinfo", _fake_getaddrinfo(PUBLIC_IP))

    class Stream:
        def get_extra_info(self, name):
            if name == "server_addr":
                return ("10.0.0.7", 443)
            return None

    _patch_client(
        monkeypatch,
        [FakeResponse(headers={"content-type": "audio/ogg"}, content=b"abc", extensions={"network_stream": Stream()})],
    )
    with pytest.raises(ValueError):
        await message_processor._get_audio_bytes(_payload("https://example.com/a.ogg"), provider=object())
