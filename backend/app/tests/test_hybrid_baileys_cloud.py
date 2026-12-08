"""Mode hybride coexistence Baileys + Meta Cloud sur le même numéro.

- Les textes sont collectés pour la gateway Baileys (envoi par le socket).
- Les interactifs partent par l'API Cloud et sont marqués ``cloud_sent``
  avec un corps vide : la gateway filtre les corps vides, aucun doublon.
- Si l'API Cloud échoue, l'interactif retombe entièrement sur Baileys.
- Le webhook Meta acquitte sans traiter (l'entrée arrive par Baileys) :
  jamais de double réponse.
"""

import hashlib
import hmac
import json

import pytest

from app.core.config import get_settings
from app.messaging.hybrid import HybridBaileysCloudProvider


class _FakeCloud:
    def __init__(self, mode: str = "success") -> None:
        self.mode = mode
        self.calls: list[dict] = []

    async def send_interactive(self, to: str, **kwargs) -> dict:
        self.calls.append({"to": to, **kwargs})
        if self.mode == "raise":
            raise RuntimeError("cloud down")
        if self.mode == "fallback_text":
            return {"external_message_id": "wamid.text1", "fallback": "text"}
        return {"external_message_id": "wamid.interactive1"}


@pytest.mark.anyio
async def test_hybrid_text_is_collected_for_baileys_gateway():
    provider = HybridBaileysCloudProvider(_FakeCloud())
    result = await provider.send_text("22890000000", "Bonjour")
    assert result == {"accepted": True}
    assert provider.messages == [{"to": "22890000000", "body": "Bonjour", "kind": "text"}]


@pytest.mark.anyio
async def test_hybrid_interactive_goes_to_cloud_and_gateway_sends_nothing():
    cloud = _FakeCloud()
    provider = HybridBaileysCloudProvider(cloud)
    result = await provider.send_interactive(
        "22890000000",
        body="Que veux-tu faire ?",
        buttons=[{"id": "confirm:x:confirm", "title": "Confirmer"}],
        fallback_text="Que veux-tu faire ? 1. Confirmer",
    )
    assert result["accepted"] is True
    assert len(cloud.calls) == 1
    # Corps vide : la gateway filtre ces messages, aucun renvoi en double.
    assert provider.messages == [
        {
            "to": "22890000000",
            "body": "",
            "kind": "cloud_sent",
            "cloud_message_id": "wamid.interactive1",
            "fallback": None,
        }
    ]


@pytest.mark.anyio
async def test_hybrid_interactive_cloud_text_fallback_is_still_cloud_sent():
    provider = HybridBaileysCloudProvider(_FakeCloud(mode="fallback_text"))
    await provider.send_interactive(
        "22890000000",
        body="Menu",
        buttons=[{"id": "menu:1", "title": "Vente"}],
        fallback_text="Menu texte complet",
    )
    assert provider.messages[0]["kind"] == "cloud_sent"
    assert provider.messages[0]["fallback"] == "text"


@pytest.mark.anyio
async def test_hybrid_interactive_cloud_failure_falls_back_to_baileys_collection():
    provider = HybridBaileysCloudProvider(_FakeCloud(mode="raise"))
    result = await provider.send_interactive(
        "22890000000",
        body="Que veux-tu faire ?",
        sections=[{"title": "Actions", "rows": [{"id": "menu:1", "title": "Vente"}]}],
        fallback_text="Menu texte complet",
    )
    assert result["fallback"] == "baileys_gateway"
    assert provider.messages[0]["kind"] == "interactive"
    assert provider.messages[0]["fallback_text"] == "Menu texte complet"


@pytest.mark.anyio
async def test_hybrid_interactive_non_phone_destination_stays_collected():
    cloud = _FakeCloud()
    provider = HybridBaileysCloudProvider(cloud)
    await provider.send_interactive(
        "web-user-1",
        body="Aperçu",
        buttons=[{"id": "confirm:x:confirm", "title": "Confirmer"}],
        fallback_text="Aperçu complet",
    )
    assert cloud.calls == []
    assert provider.messages[0]["kind"] == "interactive"


def _sign(raw: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def test_webhook_hybrid_mode_acknowledges_without_processing(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_provider", "hybrid")
    monkeypatch.setattr(settings, "whatsapp_app_secret", "test-secret-hybrid")
    raw = json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "123",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {
                                    "display_phone_number": "22873394050",
                                    "phone_number_id": "1563899406796487",
                                },
                                "messages": [
                                    {
                                        "from": "22890000000",
                                        "id": "wamid.hybrid1",
                                        "timestamp": "1700000000",
                                        "type": "text",
                                        "text": {"body": "menu"},
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }
    ).encode()
    response = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign(raw, "test-secret-hybrid"),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ignored_hybrid_inbound_via_baileys", "handled": 0}
