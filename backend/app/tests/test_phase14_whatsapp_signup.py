"""Phase 14 - inscription autonome WhatsApp-first (L0 > L6).

Ces tests vérifient les garanties du parcours validé :

- aucun compte pendant l'inscription, aucune conversation métier ;
- consentement explicite puis confirmation finale obligatoires ;
- numéro déjà rattaché : rien n'est créé ni rattaché ;
- lien d'accès hashé, à usage unique, 15 minutes, jamais une session à lui seul ;
- OTP obligatoire, puis session normale ;
- expiration 24 h / 7 jours avec effacement des données saisies.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from app.api.deps import _simulated_provider
from app.core.consent import CONSENT_VERSION
from app.models.conversation import Conversation
from app.models.enums import MessageType
from app.models.merchant import Business, User, WhatsAppIdentity
from app.models.onboarding import OnboardingState, WhatsAppAccessLink, WhatsAppOnboardingSession
from app.schemas.conversation import SimulatedInboundMessage
from app.services.conversation_service import get_or_create_merchant
from app.services.merchant_signup_service import create_merchant_account
from app.services.message_processor import PreAccountResult, process_inbound_message
from app.services.whatsapp_access_service import (
    ACCESS_LINK_TTL_MINUTES,
    AccessLinkError,
    exchange_access_link,
    hash_access_token,
    issue_access_link,
)
from app.services.whatsapp_onboarding_service import handle_whatsapp_onboarding


def _user_by_phone(db_session, wa: str) -> User:
    return db_session.query(User).filter(User.phone_e164 == wa).one()


def _business_of(db_session, user: User) -> Business:
    return db_session.query(Business).filter(Business.owner_user_id == user.id).one()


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


def _bodies(result) -> list[str]:
    if isinstance(result, PreAccountResult):
        return list(result.replies)
    return [message.body_text for message in result.outbound_messages]


def _link_token(body: str) -> str:
    assert "#acces=" in body
    return body.split("#acces=", 1)[1].split("\n", 1)[0].strip()


def test_onboarding_creates_account_only_after_consent_and_final_confirmation(db_session):
    wa = "+22897001001"

    intro = _send(db_session, wa, "Bonjour")
    assert isinstance(intro, PreAccountResult)
    assert "Bienvenue" in _bodies(intro)[0]
    assert "compte" in _bodies(intro)[0].lower()
    # Aucun objet métier tant que l'inscription n'est pas terminée.
    assert db_session.query(User).count() == 0
    assert db_session.query(Business).count() == 0
    assert db_session.query(Conversation).count() == 0

    name = _send(db_session, wa, "Boutique Awa")
    assert "secteur" in _bodies(name)[0].lower()

    sector = _send(db_session, wa, "1")
    assert "ville" in _bodies(sector)[0].lower()

    city = _send(db_session, wa, "Lomé")
    assert "conditions" in _bodies(city)[0].lower()
    assert "j'accepte" in _bodies(city)[0]
    assert db_session.query(User).count() == 0

    # Un simple message ne vaut pas consentement : le compte n'existe toujours pas.
    reminder = _send(db_session, wa, "oui")
    assert "j'accepte" in _bodies(reminder)[0]
    assert db_session.query(User).count() == 0

    accepted = _send(db_session, wa, "j'accepte")
    assert "CONFIRMER" in _bodies(accepted)[0]
    assert db_session.query(User).count() == 0

    done = _send(db_session, wa, "CONFIRMER")
    assert done.account_created is True
    body = _bodies(done)[0]
    assert "créé" in body
    assert "#acces=" in body

    assert db_session.query(User).count() == 1
    user = db_session.query(User).one()
    assert user.phone_e164 == wa
    assert user.hashed_password is None
    assert user.consent_accepted_at is not None
    assert user.consent_version == CONSENT_VERSION

    business = db_session.query(Business).one()
    assert business.owner_user_id == user.id
    assert business.name == "Boutique Awa"
    assert business.sector == "Alimentation"
    assert business.city == "Lomé"

    identity = db_session.query(WhatsAppIdentity).one()
    assert identity.user_id == user.id
    # Aucune preuve fabriquée : le simulateur ne prouve jamais la possession.
    assert identity.phone_number_id is None
    assert identity.verification_method is None

    # La session ne conserve plus les données d'inscription : elles vivent
    # désormais dans le compte.
    session = db_session.query(WhatsAppOnboardingSession).one()
    assert session.state == OnboardingState.COMPLETED
    assert session.business_name is None
    assert session.sector is None
    assert session.city is None
    assert session.completed_user_id == user.id


def test_onboarding_access_link_is_hashed_single_use_and_requires_otp(client, db_session):
    wa = "+22897001002"
    _send(db_session, wa, "Bonjour")
    _send(db_session, wa, "Boutique Koffi")
    _send(db_session, wa, "2")
    _send(db_session, wa, "Kara")
    _send(db_session, wa, "j'accepte")
    done = _send(db_session, wa, "CONFIRMER")
    token = _link_token(_bodies(done)[0])

    user = _user_by_phone(db_session, wa)
    link = (
        db_session.query(WhatsAppAccessLink)
        .filter(WhatsAppAccessLink.user_id == user.id)
        .one()
    )
    assert len(link.token_hash) == 64
    assert link.token_hash == hash_access_token(token)
    assert token not in link.token_hash
    assert link.used_at is None
    created = link.created_at if link.created_at.tzinfo else link.created_at.replace(tzinfo=timezone.utc)
    expires = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
    assert timedelta(0) < expires - created <= timedelta(minutes=ACCESS_LINK_TTL_MINUTES)

    # Le lien seul ne délivre aucune session.
    exchange = client.post("/api/onboarding/access/exchange", json={"token": token})
    assert exchange.status_code == 200, exchange.text
    payload = exchange.json()
    assert "access_token" not in payload
    assert "phone_number" not in payload
    assert payload["phone_masked"]
    assert wa not in str(payload)
    assert payload["code"]
    db_session.expire_all()
    assert db_session.get(WhatsAppAccessLink, link.id).used_at is not None

    # L'OTP est obligatoire pour obtenir la session.
    verify = client.post(
        "/api/auth/otp/verify", json={"phone_number": wa, "code": payload["code"]}
    )
    assert verify.status_code == 200, verify.text
    assert verify.json()["access_token"]

    # Le code est à usage unique et le lien ne peut pas être rejoué.
    replay = client.post(
        "/api/auth/otp/verify", json={"phone_number": wa, "code": payload["code"]}
    )
    assert replay.status_code == 400
    again = client.post("/api/onboarding/access/exchange", json={"token": token})
    assert again.status_code == 400
    assert again.json()["detail"] == "Lien d'accès invalide ou expiré."


def test_access_link_stays_consumed_even_if_otp_delivery_fails(
    client, db_session, monkeypatch
):
    wa = "+22897001004"
    _send(db_session, wa, "Bonjour")
    _send(db_session, wa, "Boutique Fiable")
    _send(db_session, wa, "4")
    _send(db_session, wa, "Tsévié")
    _send(db_session, wa, "j'accepte")
    done = _send(db_session, wa, "CONFIRMER")
    token = _link_token(_bodies(done)[0])

    async def failing_send(*_args, **_kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(_simulated_provider, "send_text", failing_send)
    response = client.post("/api/onboarding/access/exchange", json={"token": token})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    assert "code" not in response.json()

    # Réponse générique et lien non rejouable : aucune fuite, aucun second essai.
    replay = client.post("/api/onboarding/access/exchange", json={"token": token})
    assert replay.status_code == 400
    assert replay.json()["detail"] == "Lien d'accès invalide ou expiré."


def test_access_link_expires_after_fifteen_minutes_and_is_revoked_by_a_new_link(
    client, db_session
):
    wa = "+22897001003"
    _send(db_session, wa, "Bonjour")
    _send(db_session, wa, "Boutique Ama")
    _send(db_session, wa, "3")
    _send(db_session, wa, "Sokodé")
    _send(db_session, wa, "j'accepte")
    done = _send(db_session, wa, "CONFIRMER")
    sent_token = _link_token(_bodies(done)[0])

    user = _user_by_phone(db_session, wa)
    business = _business_of(db_session, user)
    now = datetime.now(timezone.utc)
    fresh = issue_access_link(db_session, user=user, business=business, now=now)
    db_session.commit()

    # Un nouveau lien invalide l'ancien : un message déjà envoyé ne reste pas actif.
    assert (
        db_session.query(WhatsAppAccessLink)
        .filter(WhatsAppAccessLink.user_id == user.id)
        .count()
        == 1
    )
    revoked = client.post("/api/onboarding/access/exchange", json={"token": sent_token})
    assert revoked.status_code == 400

    try:
        exchange_access_link(
            db_session, token=fresh.token, now=now + timedelta(minutes=16)
        )
    except AccessLinkError as exc:
        assert "invalide" in str(exc).lower()
    else:  # pragma: no cover - le test doit échouer si le lien n'expire pas
        raise AssertionError("un lien de plus de 15 minutes doit être refusé")
    db_session.rollback()

    # Un jeton inconnu reçoit le même refus générique, sans détail.
    unknown = client.post("/api/onboarding/access/exchange", json={"token": "x" * 43})
    assert unknown.status_code == 400
    assert unknown.json()["detail"] == "Lien d'accès invalide ou expiré."


def test_existing_web_account_is_never_created_nor_attached(db_session):
    wa = "+22897002002"
    created = create_merchant_account(
        db_session,
        consent_accepted=True,
        phone_raw=wa,
        business_name="Boutique Web",
        sector="Services",
        city="Lomé",
    )
    db_session.commit()
    before = db_session.query(User).count()

    result = _send(db_session, wa, "Bonjour")
    body = _bodies(result)[0]
    assert "déjà rattaché" in body
    assert "connecter" in body.lower()
    assert db_session.query(User).count() == before
    assert db_session.query(Business).count() == 1
    assert db_session.query(WhatsAppIdentity).count() == 0
    assert db_session.query(Conversation).count() == 0
    assert db_session.query(WhatsAppAccessLink).count() == 0
    assert created.user.phone_e164 == wa


def test_known_whatsapp_identity_keeps_normal_business_flow(db_session):
    wa = "+22897002003"
    get_or_create_merchant(
        db_session,
        wa_id=wa,
        display_phone_number=wa,
        sender_name="Awa",
        phone_number_id=None,
    )
    db_session.commit()

    result = _send(db_session, wa, "J'ai vendu 5000 cash")
    bodies = _bodies(result)
    assert bodies
    # Le parcours métier existant reprend, sans réinscription.
    assert db_session.query(WhatsAppOnboardingSession).count() == 0
    assert "#acces=" not in " ".join(bodies)


def test_cancel_purges_collected_data_and_creates_nothing(db_session):
    wa = "+22897003001"
    _send(db_session, wa, "Bonjour")
    _send(db_session, wa, "Boutique Secrète")
    cancelled = _send(db_session, wa, "annuler")
    assert "annulée" in _bodies(cancelled)[0].lower()

    session = db_session.query(WhatsAppOnboardingSession).one()
    assert session.state == OnboardingState.CANCELLED
    assert session.business_name is None
    assert session.sector is None
    assert session.city is None
    assert db_session.query(User).count() == 0
    assert db_session.query(WhatsAppAccessLink).count() == 0


def test_sector_and_city_are_validated_before_consent(db_session):
    wa = "+22897003002"
    _send(db_session, wa, "Bonjour")
    _send(db_session, wa, "Boutique Ville")

    invalid_sector = _send(db_session, wa, "9")
    assert "secteur" in _bodies(invalid_sector)[0].lower()
    session = db_session.query(WhatsAppOnboardingSession).one()
    assert session.state == OnboardingState.AWAITING_SECTOR

    _send(db_session, wa, "Autre")
    free_text = _send(db_session, wa, "Réparation de motos")
    assert "ville" in _bodies(free_text)[0].lower()

    invalid_city = _send(db_session, wa, "?")
    assert "ville" in _bodies(invalid_city)[0].lower()
    session = db_session.query(WhatsAppOnboardingSession).one()
    assert session.state == OnboardingState.AWAITING_CITY
    assert session.sector == "Réparation de motos"
    assert session.city is None


def test_inactive_session_expires_without_creating_account(db_session):
    wa = "+22897004001"
    now = datetime.now(timezone.utc)
    session = WhatsAppOnboardingSession(
        wa_id=wa,
        wa_id_e164=wa,
        phone_number_id=None,
        sender_name="Awa",
        state=OnboardingState.AWAITING_CITY,
        business_name="Boutique Oubliée",
        sector="Alimentation",
        created_at=now - timedelta(days=1, hours=2),
        last_activity_at=now - timedelta(hours=25),
        updated_at=now - timedelta(hours=25),
        expires_at=now + timedelta(days=5),
    )
    db_session.add(session)
    db_session.commit()

    turn = handle_whatsapp_onboarding(
        db_session, wa_id=wa, phone_number_id=None, text="Lomé", now=now
    )
    assert turn is not None
    assert "expiré" in turn.replies[0].lower()
    db_session.refresh(session)
    assert session.state == OnboardingState.AWAITING_BUSINESS_NAME
    assert session.business_name is None
    assert session.sector is None
    assert db_session.query(User).count() == 0


def test_signup_requires_explicit_consent_message(db_session):
    wa = "+22897004002"
    _send(db_session, wa, "Bonjour")
    _send(db_session, wa, "Boutique Sans Accord")
    _send(db_session, wa, "5")
    _send(db_session, wa, "Atakpamé")

    question = _send(db_session, wa, "conditions")
    assert "version" in _bodies(question)[0]

    refused = _send(db_session, wa, "CONFIRMER")
    assert "j'accepte" in _bodies(refused)[0]
    session = db_session.query(WhatsAppOnboardingSession).one()
    assert session.consent_accepted_at is None
    assert session.state == OnboardingState.AWAITING_CONSENT
    assert db_session.query(User).count() == 0
