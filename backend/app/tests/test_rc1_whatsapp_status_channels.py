"""REG-M33 — le statut WhatsApp expose tous les canaux réels.

Avant : seul ``cloud_configured`` comptait ; sur Baileys/Hybrid la page
affichait « Aperçu » et masquait la liaison alors que le canal fonctionne.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.api.routes.whatsapp_status import _messaging_configured, _provider_name


def _settings(provider="", **overrides):
    values = {
        "whatsapp_provider": provider,
        "whatsapp_access_token": "",
        "whatsapp_phone_number_id": "",
        "whatsapp_app_secret": "",
        "whatsapp_business_phone_number": "",
        "whatsapp_display_phone_number": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_cloud_complete_is_messaging_configured():
    settings = _settings(
        "cloud",
        whatsapp_access_token="tok",
        whatsapp_phone_number_id="123",
        whatsapp_app_secret="sec",
    )
    assert _messaging_configured(settings) is True


def test_baileys_and_hybrid_are_messaging_configured_without_cloud():
    assert _messaging_configured(_settings("baileys")) is True
    assert _messaging_configured(_settings("hybrid")) is True
    assert _provider_name(_settings(" Baileys ")) == "baileys"


def test_simulated_and_empty_are_not_messaging_configured():
    assert _messaging_configured(_settings("simulated")) is False
    assert _messaging_configured(_settings("")) is False


def test_cloud_incomplete_credentials_is_not_configured():
    settings = _settings("cloud", whatsapp_access_token="tok")
    assert _messaging_configured(settings) is False
