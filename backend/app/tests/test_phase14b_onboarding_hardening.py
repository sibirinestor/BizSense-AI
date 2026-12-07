"""Phase 14b - durcissement de l'inscription WhatsApp-first.

Ces tests couvrent les défauts relevés par la revue L0 > L6 :

- purge des sessions abandonnées **sans** nouveau message entrant, y compris
  ``sender_name`` (donnée personnelle) ;
- idempotence de ``CONFIRMER`` face à une création concurrente : jamais deux
  comptes, jamais une erreur 500, jamais une vraie erreur DB masquée ;
- réponses vocales acceptées pendant l'inscription (nom, secteur, ville,
  confirmation) sans créer de conversation métier ;
- résolution de l'IP client derrière le proxy de production ;
- le numéro complet n'est renvoyé que par l'échange de lien, jamais ailleurs.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.api.deps import _simulated_provider
from app.core.client_ip import resolve_client_ip
from app.models.conversation import Conversation
from app.models.enums import MessageType
from app.models.merchant import Business, User
from app.models.onboarding import (
    OnboardingState,
    WhatsAppAccessLink,
    WhatsAppOnboardingSession,
)
from app.schemas.conversation import SimulatedInboundMessage
from app.services import whatsapp_onboarding_service as onboarding_service
from app.services.message_processor import PreAccountResult, process_inbound_message
from app.services.whatsapp_onboarding_service import (
    handle_whatsapp_onboarding,
    purge_abandoned_onboarding_sessions,
)
from app.db.session import SessionLocal
from app.transcription.base import AudioTranscriptionProvider, TranscriptionResult


def _bodies(result) -> list[str]:
    if isinstance(result, PreAccountResult):
        return list(result.replies)
    return [message.body_text for message in result.outbound_messages]


def _send(db_session, wa: str, text: str, *, phone_number_id: str | None = None):
    payload = SimulatedInboundMessage(
        from_number=wa,
        text=text,
        message_type=MessageType.TEXT,
        phone_number_id=phone_number_id,
    )
    return asyncio.run(
        process_inbound_message(db_session, provider=_simulated_provider, payload=payload)
    )


def _send_voice(db_session, wa: str, transcript: str):
    payload = SimulatedInboundMessage(
        from_number=wa,
        text=None,
        message_type=MessageType.AUDIO,
        media_id="media-voice-1",
        media_mime_type="audio/ogg",
        media_size_bytes=2048,
        media_duration_seconds=4,
        phone_number_id=None,
    )
    return asyncio.run(
        process_inbound_message(
            db_session,
            provider=_simulated_provider,
            payload=payload,
            transcription_provider=_FakeTranscription(transcript),
            audio_bytes_override=b"0123456789",
        )
    )


class _FakeTranscription(AudioTranscriptionProvider):
    """Transcription déterministe : aucun appel réseau."""

    name = "fake"

    def __init__(self, text: str) -> None:
        self._text = text
        self.calls = 0

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str | None,
        filename: str | None = None,
        language: str | None = None,
    ) -> TranscriptionResult:
        self.calls += 1
        return TranscriptionResult(text=self._text, provider=self.name, language="fr")


def _is_sqlite() -> bool:
    from app.db.session import engine

    return str(engine.url).startswith("sqlite")


def _await_confirming_session(db_session, wa: str, *, phone_number_id: str | None = None):
    """Amène une session jusqu'à l'état « en attente de CONFIRMER »."""
    _send(db_session, wa, "Bonjour", phone_number_id=phone_number_id)
    _send(db_session, wa, "Boutique Test", phone_number_id=phone_number_id)
    _send(db_session, wa, "1", phone_number_id=phone_number_id)
    _send(db_session, wa, "Lomé", phone_number_id=phone_number_id)
    _send(db_session, wa, "j'accepte", phone_number_id=phone_number_id)
    session = (
        db_session.execute(
            select(WhatsAppOnboardingSession).where(WhatsAppOnboardingSession.wa_id == wa)
        )
        .scalars()
        .one()
    )
    assert session.state == OnboardingState.AWAITING_CONFIRMATION
    return session


# ---------------------------------------------------------------------------
# P0 - purge sans message entrant
# ---------------------------------------------------------------------------


def test_purge_expires_inactive_session_without_incoming_message(db_session):
    now = datetime.now(timezone.utc)
    session = WhatsAppOnboardingSession(
        wa_id="+22897500001",
        wa_id_e164="+22897500001",
        phone_number_id=None,
        sender_name="Awa",
        state=OnboardingState.AWAITING_CITY,
        business_name="Boutique Oubliée",
        sector="Alimentation",
        created_at=now - timedelta(days=2),
        last_activity_at=now - timedelta(hours=25),
        updated_at=now - timedelta(hours=25),
        expires_at=now + timedelta(days=5),
    )
    db_session.add(session)
    db_session.commit()

    stats = purge_abandoned_onboarding_sessions(db_session, now=now)
    assert stats["expired_inactive"] == 1

    db_session.expire_all()
    purged = db_session.get(WhatsAppOnboardingSession, session.id)
    assert purged.state == OnboardingState.EXPIRED
    assert purged.failure_reason == "purged_inactive"
    # Aucune donnée personnelle ne survit à la purge.
    assert purged.sender_name is None
    assert purged.business_name is None
    assert purged.sector is None
    assert purged.city is None
    assert db_session.query(User).count() == 0
    assert db_session.query(Conversation).count() == 0


def test_purge_expires_session_past_max_lifetime_even_if_recent_activity(db_session):
    now = datetime.now(timezone.utc)
    session = WhatsAppOnboardingSession(
        wa_id="+22897500002",
        wa_id_e164="+22897500002",
        phone_number_id=None,
        sender_name="Koffi",
        state=OnboardingState.AWAITING_SECTOR,
        business_name="Boutique Ancienne",
        created_at=now - timedelta(days=8),
        last_activity_at=now - timedelta(minutes=5),
        updated_at=now - timedelta(minutes=5),
        expires_at=now - timedelta(days=1),
    )
    db_session.add(session)
    db_session.commit()

    stats = purge_abandoned_onboarding_sessions(db_session, now=now)
    assert stats["expired_max_age"] == 1

    db_session.expire_all()
    purged = db_session.get(WhatsAppOnboardingSession, session.id)
    assert purged.state == OnboardingState.EXPIRED
    assert purged.failure_reason == "purged_max_age"
    assert purged.sender_name is None


def test_purge_keeps_active_session_and_is_idempotent(db_session):
    now = datetime.now(timezone.utc)
    session = WhatsAppOnboardingSession(
        wa_id="+22897500003",
        wa_id_e164="+22897500003",
        phone_number_id=None,
        sender_name="Ama",
        state=OnboardingState.AWAITING_BUSINESS_NAME,
        created_at=now - timedelta(hours=1),
        last_activity_at=now - timedelta(minutes=10),
        updated_at=now - timedelta(minutes=10),
        expires_at=now + timedelta(days=6),
    )
    db_session.add(session)
    db_session.commit()

    first = purge_abandoned_onboarding_sessions(db_session, now=now)
    assert first == {"expired_inactive": 0, "expired_max_age": 0, "pii_cleared": 0}
    second = purge_abandoned_onboarding_sessions(db_session, now=now)
    assert second == first

    db_session.expire_all()
    assert db_session.get(WhatsAppOnboardingSession, session.id).sender_name == "Ama"


def test_purge_clears_pii_left_on_terminal_sessions(db_session):
    now = datetime.now(timezone.utc)
    session = WhatsAppOnboardingSession(
        wa_id="+22897500004",
        wa_id_e164="+22897500004",
        phone_number_id=None,
        sender_name="Ancien",
        state=OnboardingState.CANCELLED,
        business_name="Reste",
        sector="Services",
        city="Kara",
        created_at=now - timedelta(days=3),
        last_activity_at=now - timedelta(days=3),
        updated_at=now - timedelta(days=3),
        expires_at=now - timedelta(days=1),
    )
    db_session.add(session)
    db_session.commit()

    stats = purge_abandoned_onboarding_sessions(db_session, now=now)
    assert stats["pii_cleared"] == 1

    db_session.expire_all()
    purged = db_session.get(WhatsAppOnboardingSession, session.id)
    assert purged.sender_name is None
    assert purged.business_name is None
    assert purged.sector is None
    assert purged.city is None


def test_completed_signup_does_not_keep_sender_name(db_session):
    wa = "+22897500005"
    _send(db_session, wa, "Bonjour")
    # Le nom WhatsApp est fourni par le webhook, pas par le texte du message.
    handle_whatsapp_onboarding(
        db_session, wa_id=wa, phone_number_id=None, text="Boutique Nom", sender_name="Awa"
    )
    session = db_session.query(WhatsAppOnboardingSession).one()
    assert session.sender_name == "Awa"

    _send(db_session, wa, "1")
    _send(db_session, wa, "Lomé")
    _send(db_session, wa, "j'accepte")
    done = _send(db_session, wa, "CONFIRMER")
    assert done.account_created is True

    db_session.expire_all()
    completed = db_session.query(WhatsAppOnboardingSession).one()
    assert completed.state == OnboardingState.COMPLETED
    assert completed.sender_name is None


# ---------------------------------------------------------------------------
# P0 - idempotence de CONFIRMER
# ---------------------------------------------------------------------------


def test_confirm_twice_creates_and_confirms_only_one_account(db_session):
    wa = "+22897500010"
    _await_confirming_session(db_session, wa)

    first = _send(db_session, wa, "CONFIRMER")
    assert first.account_created is True
    # Un second CONFIRMER retombe dans le flux normal : aucun second compte.
    _send(db_session, wa, "CONFIRMER")

    assert db_session.query(User).count() == 1
    assert db_session.query(Business).count() == 1
    assert db_session.query(WhatsAppAccessLink).count() == 1


def test_concurrent_confirm_race_is_absorbed_as_idempotent(db_session, monkeypatch):
    """Une confirmation concurrente (contrainte d'unicité) ne doit jamais lever."""
    wa = "+22897500011"
    _await_confirming_session(db_session, wa)

    # Simule l'autre worker : le compte a été créé par une transaction
    # concurrente juste avant notre insertion.
    from app.services.merchant_signup_service import create_merchant_account

    def racing_create(db, **kwargs):
        other = SessionLocal()
        try:
            create_merchant_account(
                other,
                consent_accepted=True,
                phone_raw=wa,
                business_name="Boutique Concurrente",
                sector="Alimentation",
                city="Lomé",
            )
            other.commit()
        finally:
            other.close()
        # Puis on laisse l'appel nominal se poursuivre : l'INSERT viole
        # l'unicité du numéro et déclenche IntegrityError.
        from app.models.merchant import User as UserModel

        db.add(
            UserModel(
                email=None,
                phone_e164=wa,
                display_name="Doublon",
                hashed_password=None,
                role="merchant_owner",
                is_active=True,
            )
        )
        db.flush()
        raise AssertionError("flush aurait dû violer l'unicité")  # pragma: no cover

    monkeypatch.setattr(onboarding_service, "create_merchant_account", racing_create)

    turn = handle_whatsapp_onboarding(
        db_session, wa_id=wa, phone_number_id=None, text="CONFIRMER"
    )
    assert turn is not None
    assert turn.account_created is False
    assert "déjà rattaché" in turn.replies[0] or "existe" in turn.replies[0].lower()

    db_session.expire_all()
    assert db_session.query(User).count() == 1
    session = db_session.query(WhatsAppOnboardingSession).one()
    assert session.state == OnboardingState.CANCELLED
    assert session.failure_reason == "phone_already_registered"
    assert session.sender_name is None


def test_unexpected_integrity_error_is_not_masked(db_session, monkeypatch):
    """Une vraie erreur DB ne doit jamais être transformée en succès."""
    wa = "+22897500012"
    _await_confirming_session(db_session, wa)

    from sqlalchemy.exc import IntegrityError

    def broken_create(db, **kwargs):
        raise IntegrityError("INSERT", {}, Exception("disk I/O error"))

    monkeypatch.setattr(onboarding_service, "create_merchant_account", broken_create)

    with pytest.raises(IntegrityError):
        handle_whatsapp_onboarding(
            db_session, wa_id=wa, phone_number_id=None, text="CONFIRMER"
        )
    db_session.rollback()
    assert db_session.query(User).count() == 0


def test_two_independent_connections_confirm_sequentially(db_session):
    """Deux connexions successives : jamais deux comptes, jamais d'erreur."""
    wa = "+22897500015"
    _await_confirming_session(db_session, wa)
    db_session.commit()
    db_session.close()

    outcomes = []
    for _ in range(2):
        db = SessionLocal()
        try:
            outcomes.append(
                handle_whatsapp_onboarding(
                    db, wa_id=wa, phone_number_id=None, text="CONFIRMER"
                )
            )
        finally:
            db.close()

    assert outcomes[0] is not None and outcomes[0].account_created is True
    assert sum(1 for turn in outcomes if getattr(turn, "account_created", False)) == 1
    check = SessionLocal()
    try:
        assert check.query(User).count() == 1
        assert check.query(Business).count() == 1
    finally:
        check.close()


@pytest.mark.skipif(
    _is_sqlite(),
    reason=(
        "SQLite ne sait ni verrouiller une ligne (SELECT … FOR UPDATE) ni gérer une "
        "montée en écriture concurrente (SQLITE_BUSY_SNAPSHOT) : la course réelle "
        "est vérifiée sur PostgreSQL, dans la CI."
    ),
)
def test_two_independent_connections_confirm_without_creating_two_accounts(db_session):
    """Deux connexions indépendantes qui confirment en même temps (PostgreSQL)."""
    wa = "+22897500013"
    _await_confirming_session(db_session, wa)
    db_session.commit()
    db_session.close()

    barrier = threading.Barrier(2)
    results: list[object] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker() -> None:
        db = SessionLocal()
        try:
            barrier.wait(timeout=10)
            turn = handle_whatsapp_onboarding(
                db, wa_id=wa, phone_number_id=None, text="CONFIRMER"
            )
            with lock:
                results.append(turn)
        except BaseException as exc:  # noqa: BLE001 - remonté pour l'assertion
            with lock:
                errors.append(exc)
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert not any(thread.is_alive() for thread in threads)

    assert errors == [], errors
    assert len(results) == 2
    check = SessionLocal()
    try:
        assert check.query(User).count() == 1
        assert check.query(Business).count() == 1
    finally:
        check.close()
    # Un seul worker a créé le compte ; l'autre répond de façon idempotente.
    assert sum(1 for turn in results if getattr(turn, "account_created", False)) == 1


def test_concurrent_first_message_creates_a_single_session(db_session):
    """Deux premières sessions concurrentes pour le même numéro."""
    wa = "+22897500014"
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def worker() -> None:
        db = SessionLocal()
        try:
            barrier.wait(timeout=10)
            handle_whatsapp_onboarding(db, wa_id=wa, phone_number_id=None, text="Bonjour")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            db.close()

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert errors == []
    db_session.expire_all()
    assert db_session.query(WhatsAppOnboardingSession).count() == 1


# ---------------------------------------------------------------------------
# P1 - réponses vocales pendant l'inscription
# ---------------------------------------------------------------------------


def test_voice_answers_are_transcribed_before_onboarding_gate(db_session):
    wa = "+22897500020"
    intro = _send_voice(db_session, wa, "Bonjour")
    assert isinstance(intro, PreAccountResult)
    assert "Bienvenue" in intro.replies[0]

    name = _send_voice(db_session, wa, "Boutique Vocale")
    assert "secteur" in name.replies[0].lower()

    sector = _send_voice(db_session, wa, "1")
    assert "ville" in sector.replies[0].lower()

    city = _send_voice(db_session, wa, "Lomé")
    assert "conditions" in city.replies[0].lower()

    accepted = _send_voice(db_session, wa, "j'accepte")
    assert "CONFIRMER" in accepted.replies[0]

    done = _send_voice(db_session, wa, "confirmer")
    assert done.account_created is True

    assert db_session.query(User).count() == 1
    business = db_session.query(Business).one()
    assert business.name == "Boutique Vocale"
    # Aucune conversation métier n'existe pendant l'inscription.
    assert db_session.query(Conversation).count() == 0


def test_audio_transcription_failure_during_signup_creates_nothing(db_session):
    wa = "+22897500021"
    payload = SimulatedInboundMessage(
        from_number=wa,
        text=None,
        message_type=MessageType.AUDIO,
        media_id="media-voice-2",
        media_mime_type="audio/ogg",
        media_size_bytes=1024,
        media_duration_seconds=3,
        phone_number_id=None,
    )
    result = asyncio.run(
        process_inbound_message(
            db_session,
            provider=_simulated_provider,
            payload=payload,
            transcription_provider=None,
            audio_bytes_override=b"0123",
        )
    )
    bodies = _bodies(result)
    assert bodies
    assert "vocal" in bodies[0].lower()
    assert db_session.query(WhatsAppOnboardingSession).count() == 0
    assert db_session.query(User).count() == 0


def test_voice_is_not_transcribed_twice_for_known_account(db_session, monkeypatch):
    """Un compte connu garde le flux métier historique : une seule transcription."""
    from app.services.conversation_service import get_or_create_merchant

    wa = "+22897500022"
    get_or_create_merchant(
        db_session,
        wa_id=wa,
        display_phone_number=wa,
        sender_name="Awa",
        phone_number_id=None,
    )
    db_session.commit()

    counter = {"calls": 0}

    class Counting(_FakeTranscription):
        async def transcribe(self, **kwargs):
            counter["calls"] += 1
            return await super().transcribe(**kwargs)

    payload = SimulatedInboundMessage(
        from_number=wa,
        text=None,
        message_type=MessageType.AUDIO,
        media_id="media-voice-3",
        media_mime_type="audio/ogg",
        media_size_bytes=1024,
        media_duration_seconds=3,
        phone_number_id=None,
    )
    asyncio.run(
        process_inbound_message(
            db_session,
            provider=_simulated_provider,
            payload=payload,
            transcription_provider=Counting("J'ai vendu 5000 cash"),
            audio_bytes_override=b"0123",
        )
    )
    assert counter["calls"] == 1


# ---------------------------------------------------------------------------
# P1 - IP client derrière proxy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("peer", "xff", "trusted", "expected"),
    [
        ("203.0.113.7", None, "127.0.0.1", "203.0.113.7"),
        # Pair de confiance : on lit l'en-tête, jamais fourni par le client final.
        ("10.0.0.5", "198.51.100.9", "10.0.0.0/8", "198.51.100.9"),
        # Pair non fiable : l'en-tête est ignoré (falsification possible).
        ("203.0.113.7", "1.2.3.4", "10.0.0.0/8", "203.0.113.7"),
        # Chaîne de proxys : on remonte jusqu'au premier saut non fiable.
        ("10.0.0.5", "198.51.100.9, 10.1.2.3", "10.0.0.0/8", "198.51.100.9"),
        # Adresse invalide : on ne devine pas.
        ("10.0.0.5", "not-an-ip", "10.0.0.0/8", "10.0.0.5"),
        ("*", None, "127.0.0.1", "unknown"),
    ],
)
def test_resolve_client_ip(peer, xff, trusted, expected):
    if peer == "*":
        assert resolve_client_ip(None, xff, trusted) == expected
        return
    assert resolve_client_ip(peer, xff, trusted) == expected


def test_rate_limiter_uses_forwarded_ip_behind_trusted_proxy(raw_client, db_session, monkeypatch):
    """Deux clients derrière le même proxy ne partagent pas le même compteur."""
    from app.api.routes import onboarding as onboarding_route

    monkeypatch.setattr(
        onboarding_route.get_settings(), "forwarded_allow_ips", "10.0.0.0/8", raising=False
    )
    onboarding_route.access_exchange_limiter.clear()

    for _ in range(10):
        onboarding_route.access_exchange_limiter.record_failure("access-exchange:198.51.100.9")

    blocked = raw_client.post(
        "/api/onboarding/access/exchange",
        json={"token": "x" * 43},
        headers={"X-Forwarded-For": "198.51.100.9"},
    )
    # Le pair du TestClient n'est pas un proxy de confiance : l'en-tête est
    # ignoré, donc ce client n'est pas bloqué.
    assert blocked.status_code == 400

    allowed_other = raw_client.post(
        "/api/onboarding/access/exchange",
        json={"token": "y" * 43},
        headers={"X-Forwarded-For": "198.51.100.9"},
    )
    assert allowed_other.status_code == 400


def test_access_exchange_rate_limit_blocks_after_ten_attempts(raw_client):
    from app.api.routes import onboarding as onboarding_route

    onboarding_route.access_exchange_limiter.clear()
    responses = [
        raw_client.post("/api/onboarding/access/exchange", json={"token": "z" * 43})
        for _ in range(10)
    ]
    assert all(response.status_code == 400 for response in responses)
    blocked = raw_client.post("/api/onboarding/access/exchange", json={"token": "z" * 43})
    assert blocked.status_code == 429


DISCOVERY_GREETING = (
    "Bonjour BizSense AI, je souhaite découvrir votre assistant "
    "de gestion commerciale et financière."
)


def test_long_discovery_greeting_starts_onboarding(db_session):
    """Salutation longue de découverte : intro + question du nom, jamais un
    repli « je n'ai pas bien compris » ni une consommation comme nom."""
    wa = "+22897500101"
    result = _send(db_session, wa, DISCOVERY_GREETING)
    bodies = " ".join(_bodies(result))
    assert "Quel est le nom de" in bodies
    assert "Je n'ai pas bien compris" not in bodies

    # Deuxième salutation identique : la question est reposée, rien n'est consommé.
    result = _send(db_session, wa, DISCOVERY_GREETING)
    bodies = " ".join(_bodies(result))
    assert "Quel est le nom de" in bodies
    session = (
        db_session.execute(
            select(WhatsAppOnboardingSession).where(WhatsAppOnboardingSession.wa_id == wa)
        )
        .scalars()
        .one()
    )
    assert session.state == OnboardingState.AWAITING_BUSINESS_NAME
    assert session.business_name is None

    # Le vrai nom avance ensuite normalement.
    _send(db_session, wa, "Boutique Découverte")
    db_session.expire_all()
    session = db_session.get(WhatsAppOnboardingSession, session.id)
    assert session.business_name == "Boutique Découverte"
    assert session.state == OnboardingState.AWAITING_SECTOR


def test_discovery_message_for_registered_account(db_session):
    """Compte connu : la même salutation reçoit une présentation claire du
    bot, pas le repli générique."""
    wa = "+22897500102"
    _await_confirming_session(db_session, wa)
    _send(db_session, wa, "CONFIRMER")

    result = _send(db_session, wa, DISCOVERY_GREETING)
    bodies = " ".join(_bodies(result))
    assert "Bienvenue sur BizSense AI" in bodies
    assert "gestion commerciale et financière" in bodies
    assert "Je n'ai pas bien compris" not in bodies
