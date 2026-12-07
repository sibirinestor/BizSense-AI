"""Inscription autonome WhatsApp-first.

Règles non négociables appliquées ici :

- **Aucun rattachement automatique** : un numéro déjà utilisé par un compte ne
  crée ni ne rattache rien. Le message renvoie vers la connexion sécurisée.
- **Aucun compte sans consentement explicite puis confirmation finale** : le
  compte n'existe qu'après le mot « CONFIRMER » qui suit l'acceptation.
- **Secteur et ville obligatoires**, validés avant l'étape de consentement.
- **Expiration** : 24 h sans activité, 7 jours maximum. Les données saisies
  sont alors effacées et aucun compte n'est créé.
- **WhatsApp reste utilisable sans compte Web** : le lien d'accès est
  facultatif, à usage unique, valable 15 minutes, et exige un OTP.

Aucune conversation métier n'est créée pendant l'inscription : rien de
financier n'est attaché à un compte qui n'existe pas encore.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.consent import CONSENT_VERSION
from app.core.time_utils import as_utc
from app.core.phone import canonicalize_phone_number, legacy_normalize_phone_number
from app.models.merchant import User, WhatsAppIdentity
from app.models.onboarding import (
    ACTIVE_ONBOARDING_STATES,
    OnboardingState,
    WhatsAppOnboardingSession,
)
from app.services.audit_service import record_audit
from app.services.conversation_service import SIMULATED_PHONE_NUMBER_ID
from app.services.identity_service import find_identity_by_wa
from app.services.merchant_signup_service import (
    AccountAlreadyExists,
    SignupError,
    create_merchant_account,
    normalize_sector_key,
    validate_business_name,
    validate_city,
    validate_sector,
)
from app.services.phone_verification_service import (
    METHOD_WHATSAPP_META,
    mark_whatsapp_possession,
)
from app.services.whatsapp_access_service import (
    ACCESS_LINK_TTL_MINUTES,
    issue_access_link,
)

logger = logging.getLogger(__name__)

INACTIVITY_TIMEOUT = timedelta(hours=24)
MAX_LIFETIME = timedelta(days=7)

ENTRY_KNOWN_ACCOUNT = "known_account"
ENTRY_EXISTING_ACCOUNT_LINK_REQUIRED = "existing_account_link_required"
ENTRY_NEW_NUMBER = "new_number"

SECTORS: tuple[str, ...] = (
    "Alimentation",
    "Habillement",
    "Électronique",
    "Cosmétique",
    "Restauration",
    "Santé",
    "Services",
    "Autre",
)

INTRO_MESSAGE = (
    "Bonjour 👋 Bienvenue sur BizSense AI.\n\n"
    "Je peux créer ton compte ici, sur WhatsApp, en 2 minutes. "
    "Aucune donnée financière n'est demandée à cette étape.\n\n"
    "Tu pourras continuer à utiliser WhatsApp sans compte Web."
)

BUSINESS_NAME_QUESTION = "1️⃣ Quel est le nom de ton commerce ? (ex. « Boutique Awa »)"

SECTOR_QUESTION = (
    "Quel est ton secteur d'activité ?\n\n"
    + "\n".join(f"{index}. {label}" for index, label in enumerate(SECTORS, start=1))
    + "\n\nRéponds avec un numéro ou écris ton secteur."
)
SECTOR_OTHER_QUESTION = "Écris ton secteur d'activité en quelques mots."

CITY_QUESTION = "Dans quelle ville exerces-tu ? (ex. « Lomé »)"

CONDITIONS_SUMMARY = (
    f"Conditions d'utilisation BizSense AI (version {CONSENT_VERSION}), résumé :\n\n"
    "• BizSense enregistre les opérations que tu confirmes ; tu restes "
    "responsable de leur exactitude.\n"
    "• Tes données ne sont pas vendues. Elles servent à fournir le service et "
    "à produire tes rapports.\n"
    "• Tu peux demander la suppression de ton compte et de tes données.\n"
    "• WhatsApp reste utilisable sans compte Web.\n\n"
    "La version complète est fournie par l'éditeur ; celle-ci est enregistrée "
    "avec ton consentement."
)

CONSENT_REMINDER = (
    "Pour continuer, écris « j'accepte » afin d'accepter les conditions "
    "d'utilisation et la politique de confidentialité "
    f"(version {CONSENT_VERSION}). Aucun compte n'est créé sans ton accord."
)

FINAL_CONFIRMATION_REMINDER = (
    "Écris « CONFIRMER » pour créer ton compte, ou « annuler » pour arrêter. "
    "Aucun compte n'est créé sans cette confirmation."
)

CANCELLED_MESSAGE = (
    "Inscription annulée. Aucun compte n'a été créé et les informations saisies "
    "ont été effacées.\n\nÉcris « bonjour » si tu veux recommencer."
)

EXPIRED_MESSAGE = (
    "Cette inscription a expiré (24 h sans activité ou 7 jours maximum). "
    "Aucun compte n'a été créé et les informations saisies ont été effacées."
)

EXISTING_ACCOUNT_MESSAGE = (
    "Ce numéro est déjà rattaché à un compte BizSense. Aucune donnée n'a été "
    "créée, modifiée ni rattachée.\n\n"
    "Pour te connecter : ouvre la page de connexion et demande un code sur "
    "WhatsApp. Si ton compte utilise un e-mail, utilise « mot de passe oublié ».\n\n"
    "La récupération d'un compte ne se fait jamais par la simple possession "
    "d'un numéro."
)

ACCOUNT_EXISTS_AT_CREATION_MESSAGE = (
    "Ce numéro est déjà rattaché à un compte BizSense. Aucun nouveau compte "
    "n'a été créé et aucune donnée n'a été modifiée.\n\n"
    "Pour te connecter, demande un code depuis la page de connexion : il "
    "te sera envoyé ici sur WhatsApp."
)

UNEXPECTED_SIGNUP_MESSAGE = (
    "Je n'ai pas pu créer le compte avec ces informations. Aucun compte n'a "
    "été créé.\n\nReprenons : "
)

_ACCEPT_INTENTS = frozenset(
    {"jaccepted", "jaccepte", "accepter", "accepte", "jeaccepte", "ouijaccepte"}
)
_CONFIRM_INTENTS = frozenset({"confirmer", "confirme", "jeconfirme", "ouijeconfirme"})
_CANCEL_INTENTS = frozenset({"annuler", "annule", "cancel", "stop", "arreter"})
_HELP_INTENTS = frozenset(
    {"aide", "menu", "bonjour", "salut", "bonsoir", "hello", "recommencer", "?"}
)
_CONDITIONS_INTENTS = frozenset({"conditions", "cgu", "termes", "condition"})
_CHOICE_RE = re.compile(r"^[1-8]$")


@dataclass(frozen=True)
class OnboardingTurn:
    """Réponses à envoyer, sans objet métier associé."""

    replies: list[str]
    session_id: str
    account_created: bool = False


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _fold(value: str | None) -> str:
    folded = unicodedata.normalize("NFKD", value or "")
    ascii_text = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", ascii_text.lower())


def _intent(text: str | None) -> str | None:
    key = _fold(text)
    if not key:
        return None
    if key in _CANCEL_INTENTS:
        return "cancel"
    if key in _ACCEPT_INTENTS:
        return "accept"
    if key in _CONFIRM_INTENTS:
        return "confirm"
    if key in _CONDITIONS_INTENTS:
        return "conditions"
    if key in _HELP_INTENTS:
        return "help"
    # Salutation longue / découverte (« Bonjour BizSense AI, je souhaite
    # découvrir votre assistant… ») : ne jamais la consommer comme un nom de
    # commerce ou un secteur — reposer la question courante.
    folded_spaced = re.sub(
        r"[^a-z0-9]+",
        " ",
        "".join(
            ch
            for ch in unicodedata.normalize("NFKD", text or "")
            if not unicodedata.combining(ch)
        ).lower(),
    )
    if any(
        marker in folded_spaced
        for marker in (
            "bonjour",
            "salut",
            "bonsoir",
            "hello",
            "decouvrir",
            "comment ca marche",
            "a quoi sert",
            "presentez",
        )
    ):
        return "help"
    return None


def _mask(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    return f"***{digits[-3:]}" if len(digits) >= 3 else None


def resolve_whatsapp_entry(
    db: Session, *, wa_id: str, phone_number_id: str | None
) -> str:
    """Décide du parcours pour un message non authentifié.

    Un numéro qui possède déjà un compte n'entre jamais dans l'inscription :
    rien n'est créé, rien n'est rattaché.
    """
    normalized = legacy_normalize_phone_number(wa_id) or (wa_id or "").strip()
    if find_identity_by_wa(db, wa_id=normalized, phone_number_id=phone_number_id):
        return ENTRY_KNOWN_ACCOUNT

    canon = canonicalize_phone_number(wa_id)
    phone_e164 = canon.e164 if not canon.is_ambiguous else None
    owner = None
    if phone_e164:
        owner = db.execute(
            select(User.id).where(User.phone_e164 == phone_e164)
        ).scalars().first()
    if owner is None and normalized:
        owner = db.execute(
            select(User.id).where(User.phone_number == normalized)
        ).scalars().first()
    if owner is not None:
        return ENTRY_EXISTING_ACCOUNT_LINK_REQUIRED
    return ENTRY_NEW_NUMBER


def _supports_for_update(db: Session) -> bool:
    bind = db.get_bind()
    name = (getattr(getattr(bind, "dialect", None), "name", "") or "").lower()
    return name not in {"sqlite"}


def _load_session(
    db: Session,
    *,
    wa_id: str,
    phone_number_id: str | None,
    for_update: bool = False,
) -> WhatsAppOnboardingSession | None:
    stmt = select(WhatsAppOnboardingSession).where(WhatsAppOnboardingSession.wa_id == wa_id)
    if phone_number_id:
        stmt = stmt.where(WhatsAppOnboardingSession.phone_number_id == phone_number_id)
    else:
        stmt = stmt.where(WhatsAppOnboardingSession.phone_number_id.is_(None))
    if for_update and _supports_for_update(db):
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalars().first()


def _safe_savepoint_rollback(savepoint) -> None:
    """Annule un point de sauvegarde sans masquer l'erreur d'origine."""
    try:
        savepoint.rollback()
    except Exception:  # noqa: BLE001 - point déjà refermé : sans conséquence
        logger.debug("Savepoint already released; ignoring rollback", exc_info=True)


def _purge_sensitive_fields(session: WhatsAppOnboardingSession) -> None:
    """Efface les données d'inscription : rien ne survit à une annulation."""
    session.sender_name = None
    session.business_name = None
    session.sector = None
    session.city = None
    session.consent_version = None
    session.consent_requested_at = None
    session.consent_accepted_at = None
    session.final_confirmed_at = None


def _reset_session(session: WhatsAppOnboardingSession, now: datetime) -> None:
    _purge_sensitive_fields(session)
    session.state = OnboardingState.AWAITING_BUSINESS_NAME
    session.failure_reason = None
    session.last_activity_at = now
    session.expires_at = now + MAX_LIFETIME


def _expiry_reason(session: WhatsAppOnboardingSession, now: datetime) -> str | None:
    expires_at = as_utc(session.expires_at)
    last_activity = as_utc(session.last_activity_at)
    if expires_at is not None and now >= expires_at:
        return "max_lifetime"
    if last_activity is not None and now - last_activity >= INACTIVITY_TIMEOUT:
        return "inactivity"
    return None


def _touch(session: WhatsAppOnboardingSession, now: datetime) -> None:
    session.last_activity_at = now
    session.updated_at = now


def _recap(session: WhatsAppOnboardingSession) -> str:
    return (
        f"• Commerce : {session.business_name}\n"
        f"• Secteur : {session.sector}\n"
        f"• Ville : {session.city}"
    )


def _consent_prompt(session: WhatsAppOnboardingSession) -> str:
    return (
        "Récapitulatif :\n"
        f"{_recap(session)}\n\n"
        "Avant de créer ton compte, tu dois accepter les conditions "
        f"d'utilisation et la politique de confidentialité (version {CONSENT_VERSION}).\n"
        "Écris « conditions » pour en lire le résumé.\n\n"
        "Écris « j'accepte » pour accepter. Aucun compte n'est créé sans ton accord."
    )


def _final_confirmation_prompt(session: WhatsAppOnboardingSession) -> str:
    accepted_at = as_utc(session.consent_accepted_at)
    accepted_label = accepted_at.strftime("%d/%m/%Y %H:%M UTC") if accepted_at else ""
    return (
        "Merci. Dernière étape avant la création du compte.\n\n"
        f"{_recap(session)}\n"
        f"• Conditions acceptées : {accepted_label} (version {CONSENT_VERSION})\n\n"
        "Écris « CONFIRMER » pour créer ton compte. "
        "WhatsApp reste utilisable sans compte Web."
    )


def _access_block(url: str | None) -> str:
    if url:
        return (
            "Pour ouvrir ton tableau de bord (facultatif) :\n"
            f"{url}\n\n"
            f"Ce lien personnel est valable {ACCESS_LINK_TTL_MINUTES} minutes et ne "
            "sert qu'une fois. Un code envoyé ici sur WhatsApp sera demandé : le "
            "lien seul ne connecte personne."
        )
    return (
        "Pour ouvrir ton tableau de bord (facultatif), utilise la page de "
        "connexion avec ce numéro : un code te sera envoyé ici sur WhatsApp."
    )


def _already_completed_reply(db: Session, session: WhatsAppOnboardingSession) -> OnboardingTurn:
    """Réponse idempotente quand la confirmation a déjà été traitée."""
    business_name = None
    if session.completed_business_id:
        from app.models.merchant import Business

        business = db.get(Business, session.completed_business_id)
        business_name = business.name if business is not None else None
    if not business_name:
        business_name = "ton commerce"
    reply = (
        "✅ Ton compte BizSense est déjà créé.\n\n"
        f"Commerce : {business_name}\n"
        "Ton assistant WhatsApp est prêt : tu peux déjà enregistrer une "
        "vente, une dépense ou un crédit, sans compte Web.\n\n"
        "Si tu as besoin d'un lien de connexion, demande un code depuis la page "
        "de connexion avec ce numéro."
    )
    return OnboardingTurn(replies=[reply], session_id=session.id, account_created=False)


def _complete_signup(
    db: Session,
    *,
    session: WhatsAppOnboardingSession,
    now: datetime,
    phone_number_id: str | None,
) -> OnboardingTurn:
    """Crée le compte après consentement + confirmation, puis émet le lien.

    La création est protégée par un savepoint : une violation d'unicité due à
    une confirmation concurrente est traitée comme idempotente, jamais comme
    une erreur 500. Les véritables erreurs de base de données sont propagées.
    """
    savepoint = db.begin_nested()
    try:
        created = create_merchant_account(
            db,
            consent_accepted=bool(session.consent_accepted_at),
            phone_raw=session.wa_id_e164 or session.wa_id,
            display_name=session.sender_name,
            business_name=session.business_name,
            sector=session.sector,
            city=session.city,
            consent_version=session.consent_version or CONSENT_VERSION,
            audit_action="onboarding.completed",
            metadata={"source": "whatsapp", "onboarding_session_id": session.id},
        )
    except AccountAlreadyExists:
        savepoint.rollback()
        # Recharger l'état : un autre worker a pu compléter la session.
        db.refresh(session)
        if session.state == OnboardingState.COMPLETED:
            return _already_completed_reply(db, session)
        session.state = OnboardingState.CANCELLED
        session.failure_reason = "phone_already_registered"
        _purge_sensitive_fields(session)
        _touch(session, now)
        record_audit(
            db,
            action="onboarding.blocked_existing_account",
            resource_type="whatsapp_onboarding",
            resource_id=session.id,
            status="failure",
            metadata={"reason": "phone_already_registered", "phone": _mask(session.wa_id)},
        )
        db.commit()
        return OnboardingTurn(replies=[ACCOUNT_EXISTS_AT_CREATION_MESSAGE], session_id=session.id)
    except SignupError as exc:
        savepoint.rollback()
        logger.warning("Onboarding signup validation failed (session=%s)", session.id)
        _reset_session(session, now)
        db.commit()
        return OnboardingTurn(
            replies=[f"{UNEXPECTED_SIGNUP_MESSAGE}{exc.message}\n\n{BUSINESS_NAME_QUESTION}"],
            session_id=session.id,
        )
    except IntegrityError:
        _safe_savepoint_rollback(savepoint)
        # Course de confirmation : la contrainte d'unicité a gagné. On relit la
        # session ; si elle est déjà complétée, la réponse est idempotente.
        wa_id, phone_pk = session.wa_id, session.phone_number_id
        refreshed = _load_session(
            db, wa_id=wa_id, phone_number_id=phone_pk, for_update=True
        )
        if refreshed is not None and refreshed.state == OnboardingState.COMPLETED:
            return _already_completed_reply(db, refreshed)
        existing_user = db.execute(
            select(User.id).where(
                User.phone_e164 == (session.wa_id_e164 or session.wa_id)
            )
        ).scalars().first()
        if existing_user is not None and refreshed is not None:
            refreshed.state = OnboardingState.CANCELLED
            refreshed.failure_reason = "phone_already_registered"
            _purge_sensitive_fields(refreshed)
            _touch(refreshed, now)
            db.commit()
            return OnboardingTurn(
                replies=[ACCOUNT_EXISTS_AT_CREATION_MESSAGE], session_id=refreshed.id
            )
        # Violation inattendue : ne pas masquer une vraie erreur DB.
        raise

    try:
        user, business = created.user, created.business

        # Une livraison Meta réelle prouve la possession du numéro. Le simulateur
        # n'est jamais une preuve : il ne passe d'ailleurs jamais par ici.
        proof_method = None
        if phone_number_id and phone_number_id != SIMULATED_PHONE_NUMBER_ID:
            if mark_whatsapp_possession(
                db, user=user, phone_e164=user.phone_e164, method=METHOD_WHATSAPP_META, now=now
            ):
                proof_method = METHOD_WHATSAPP_META

        identity = db.execute(
            select(WhatsAppIdentity).where(
                WhatsAppIdentity.wa_id == session.wa_id,
                WhatsAppIdentity.phone_number_id == phone_number_id,
            )
        ).scalars().first()
        if identity is None:
            identity = WhatsAppIdentity(
                user_id=user.id,
                business_id=business.id,
                wa_id=session.wa_id,
                wa_id_e164=session.wa_id_e164,
                phone_number_id=phone_number_id,
                display_phone_number=session.wa_id_e164 or session.wa_id,
                is_primary=True,
                verification_method=proof_method,
                verified_at=now if proof_method else None,
            )
            db.add(identity)
            db.flush()

        # Le lien est facultatif : un échec d'émission ne doit jamais empêcher
        # l'usage de WhatsApp ni recréer un compte.
        access_url: str | None = None
        try:
            with db.begin_nested():
                issued = issue_access_link(db, user=user, business=business, now=now)
                access_url = issued.url or None
        except Exception:  # noqa: BLE001 - le compte reste valable sans lien
            logger.exception("Access link issuance failed (user=%s)", user.id)

        session.state = OnboardingState.COMPLETED
        session.final_confirmed_at = now
        session.completed_user_id = user.id
        session.completed_business_id = business.id
        session.failure_reason = None
        _touch(session, now)
        record_audit(
            db,
            action="onboarding.final_confirmed",
            resource_type="user",
            resource_id=user.id,
            business_id=business.id,
            actor=user,
            metadata={"source": "whatsapp", "onboarding_session_id": session.id},
        )
        # Les données d'inscription vivent désormais dans le compte : la session
        # n'en garde pas de copie. sender_name est aussi purgé.
        _purge_sensitive_fields(session)
        session.sender_name = None
        savepoint.commit()
        db.commit()
    except IntegrityError:
        # Le point de sauvegarde est déjà refermé : on annule la transaction
        # complète, puis on relit l'état réellement enregistré.
        wa_id, phone_pk = session.wa_id, session.phone_number_id
        phone_e164 = session.wa_id_e164 or wa_id
        _safe_savepoint_rollback(savepoint)
        db.rollback()
        refreshed = _load_session(
            db, wa_id=wa_id, phone_number_id=phone_pk, for_update=True
        )
        if refreshed is not None and refreshed.state == OnboardingState.COMPLETED:
            return _already_completed_reply(db, refreshed)
        # Le compte existe déjà pour ce numéro : la contrainte a fait son travail
        # (un seul compte possible), la réponse reste idempotente.
        existing = db.execute(
            select(User.id).where(User.phone_e164 == phone_e164)
        ).scalars().first()
        if existing is not None and refreshed is not None:
            refreshed.state = OnboardingState.CANCELLED
            refreshed.failure_reason = "phone_already_registered"
            _purge_sensitive_fields(refreshed)
            _touch(refreshed, now)
            record_audit(
                db,
                action="onboarding.blocked_existing_account",
                resource_type="whatsapp_onboarding",
                resource_id=refreshed.id,
                status="failure",
                metadata={"reason": "concurrent_confirmation", "phone": _mask(wa_id)},
            )
            db.commit()
            return OnboardingTurn(
                replies=[ACCOUNT_EXISTS_AT_CREATION_MESSAGE], session_id=refreshed.id
            )
        # Violation inattendue : ne jamais masquer une vraie erreur DB.
        raise

    reply = (
        "✅ Ton compte BizSense est créé.\n\n"
        f"Commerce : {business.name}\n"
        "Ton assistant WhatsApp est prêt : tu peux déjà enregistrer une "
        "vente, une dépense ou un crédit, sans compte Web.\n\n"
        f"{_access_block(access_url)}\n\n"
        "Besoin d'aide ? Écris « aide »."
    )
    return OnboardingTurn(replies=[reply], session_id=session.id, account_created=True)


def purge_abandoned_onboarding_sessions(
    db: Session,
    *,
    now: datetime | None = None,
    batch_size: int = 200,
) -> dict[str, int]:
    """Purge les sessions d'inscription abandonnées sans dépendre d'un message.

    - Sessions actives inactives depuis 24 h ou créées depuis plus de 7 j :
      passage en EXPIRED + effacement des champs PII.
    - Sessions terminales (completed/cancelled/expired) conservant encore des
      champs PII : effacement défensif.

    La fonction est idempotente et peut être appelée périodiquement (cron,
    Render Cron Job, tâche planifiée).
    """
    now_dt = now or utcnow()
    inactive_cutoff = now_dt - INACTIVITY_TIMEOUT
    max_age_cutoff = now_dt - MAX_LIFETIME
    terminal_states = [
        OnboardingState.COMPLETED,
        OnboardingState.CANCELLED,
        OnboardingState.EXPIRED,
    ]
    stats = {"expired_inactive": 0, "expired_max_age": 0, "pii_cleared": 0}

    # 1) Sessions actives dépassant la fenêtre d'inactivité.
    inactive_rows = db.execute(
        select(WhatsAppOnboardingSession)
        .where(
            WhatsAppOnboardingSession.state.in_(list(ACTIVE_ONBOARDING_STATES)),
            WhatsAppOnboardingSession.last_activity_at < inactive_cutoff,
        )
        .order_by(WhatsAppOnboardingSession.last_activity_at.asc())
        .limit(batch_size)
    ).scalars().all()
    for session in inactive_rows:
        session.state = OnboardingState.EXPIRED
        session.failure_reason = "purged_inactive"
        _purge_sensitive_fields(session)
        session.last_activity_at = now_dt
        stats["expired_inactive"] += 1
    if inactive_rows:
        db.commit()

    # 2) Sessions actives dépassant la durée de vie maximale.
    max_age_rows = db.execute(
        select(WhatsAppOnboardingSession)
        .where(
            WhatsAppOnboardingSession.state.in_(list(ACTIVE_ONBOARDING_STATES)),
            WhatsAppOnboardingSession.created_at < max_age_cutoff,
        )
        .order_by(WhatsAppOnboardingSession.created_at.asc())
        .limit(batch_size)
    ).scalars().all()
    for session in max_age_rows:
        session.state = OnboardingState.EXPIRED
        session.failure_reason = "purged_max_age"
        _purge_sensitive_fields(session)
        session.last_activity_at = now_dt
        stats["expired_max_age"] += 1
    if max_age_rows:
        db.commit()

    # 3) Défense en profondeur : aucune session terminale ne doit conserver
    #    de PII d'inscription.
    pii_rows = db.execute(
        select(WhatsAppOnboardingSession)
        .where(
            WhatsAppOnboardingSession.state.in_(terminal_states),
            (
                WhatsAppOnboardingSession.sender_name.is_not(None)
                | WhatsAppOnboardingSession.business_name.is_not(None)
                | WhatsAppOnboardingSession.sector.is_not(None)
                | WhatsAppOnboardingSession.city.is_not(None)
            ),
        )
        .order_by(WhatsAppOnboardingSession.created_at.asc())
        .limit(batch_size)
    ).scalars().all()
    for session in pii_rows:
        _purge_sensitive_fields(session)
        stats["pii_cleared"] += 1
    if pii_rows:
        db.commit()

    total = stats["expired_inactive"] + stats["expired_max_age"] + stats["pii_cleared"]
    if total:
        logger.info(
            "Onboarding purge: expired_inactive=%s expired_max_age=%s pii_cleared=%s",
            stats["expired_inactive"],
            stats["expired_max_age"],
            stats["pii_cleared"],
        )
    return stats


def handle_whatsapp_onboarding(
    db: Session,
    *,
    wa_id: str,
    phone_number_id: str | None,
    text: str | None,
    sender_name: str | None = None,
    now: datetime | None = None,
) -> OnboardingTurn | None:
    """Fait avancer l'inscription d'un numéro non rattaché.

    Retourne ``None`` quand le numéro possède déjà un compte : le flux métier
    normal reprend alors la main.
    """
    now_dt = now or utcnow()
    raw_wa = (wa_id or "").strip()
    normalized = legacy_normalize_phone_number(raw_wa) or raw_wa
    if not normalized:
        return None
    canon = canonicalize_phone_number(raw_wa)
    wa_id_e164 = canon.e164 if not canon.is_ambiguous else None

    session = _load_session(
        db, wa_id=normalized, phone_number_id=phone_number_id, for_update=True
    )
    if session is not None and session.state == OnboardingState.COMPLETED:
        return None

    text_clean = (text or "").strip()
    intent = _intent(text_clean)

    if session is None:
        session = WhatsAppOnboardingSession(
            wa_id=normalized,
            wa_id_e164=wa_id_e164,
            phone_number_id=phone_number_id,
            sender_name=(sender_name or "").strip()[:120] or None,
            state=OnboardingState.AWAITING_BUSINESS_NAME,
            created_at=now_dt,
            last_activity_at=now_dt,
            expires_at=now_dt + MAX_LIFETIME,
        )
        db.add(session)
        try:
            db.flush()
            record_audit(
                db,
                action="onboarding.started",
                resource_type="whatsapp_onboarding",
                resource_id=session.id,
                metadata={"source": "whatsapp", "phone": _mask(normalized)},
            )
            db.commit()
        except IntegrityError:
            # Course sur le premier message : une autre transaction a créé la
            # session entre notre lecture et l'insertion. On relit puis on
            # poursuit le traitement normal ci-dessous.
            db.rollback()
            session = _load_session(
                db, wa_id=normalized, phone_number_id=phone_number_id, for_update=True
            )
            if session is None:
                raise
            if session.state == OnboardingState.COMPLETED:
                return None
        else:
            return OnboardingTurn(
                replies=[f"{INTRO_MESSAGE}\n\n{BUSINESS_NAME_QUESTION}"],
                session_id=session.id,
            )

    if session.state not in ACTIVE_ONBOARDING_STATES:
        _reset_session(session, now_dt)
        if sender_name and not session.sender_name:
            session.sender_name = sender_name.strip()[:120] or None
        db.commit()
        return OnboardingTurn(
            replies=[f"{CANCELLED_MESSAGE}\n\n{BUSINESS_NAME_QUESTION}"],
            session_id=session.id,
        )

    expiry = _expiry_reason(session, now_dt)
    if expiry is not None:
        _reset_session(session, now_dt)
        session.failure_reason = None
        if sender_name and not session.sender_name:
            session.sender_name = sender_name.strip()[:120] or None
        record_audit(
            db,
            action="onboarding.expired",
            resource_type="whatsapp_onboarding",
            resource_id=session.id,
            status="expired",
            metadata={"reason": expiry},
        )
        db.commit()
        return OnboardingTurn(
            replies=[f"{EXPIRED_MESSAGE}\n\n{BUSINESS_NAME_QUESTION}"],
            session_id=session.id,
        )

    if sender_name and not session.sender_name:
        session.sender_name = sender_name.strip()[:120] or None

    if intent == "cancel":
        session.state = OnboardingState.CANCELLED
        session.failure_reason = "cancelled_by_user"
        _purge_sensitive_fields(session)
        _touch(session, now_dt)
        record_audit(
            db,
            action="onboarding.cancelled",
            resource_type="whatsapp_onboarding",
            resource_id=session.id,
            status="cancelled",
        )
        db.commit()
        return OnboardingTurn(replies=[CANCELLED_MESSAGE], session_id=session.id)

    if intent == "conditions":
        extra = ""
        if session.state == OnboardingState.AWAITING_CONSENT:
            extra = f"\n\n{CONSENT_REMINDER}"
        _touch(session, now_dt)
        db.commit()
        return OnboardingTurn(
            replies=[f"{CONDITIONS_SUMMARY}{extra}"], session_id=session.id
        )

    if intent == "help":
        _touch(session, now_dt)
        db.commit()
        return OnboardingTurn(
            replies=[_current_question(session)], session_id=session.id
        )

    if session.state == OnboardingState.AWAITING_BUSINESS_NAME:
        try:
            business_name = validate_business_name(text_clean)
        except SignupError as exc:
            _touch(session, now_dt)
            db.commit()
            return OnboardingTurn(
                replies=[f"{exc.message}\n\n{BUSINESS_NAME_QUESTION}"],
                session_id=session.id,
            )
        session.business_name = business_name
        session.state = OnboardingState.AWAITING_SECTOR
        _touch(session, now_dt)
        db.commit()
        return OnboardingTurn(replies=[SECTOR_QUESTION], session_id=session.id)

    if session.state == OnboardingState.AWAITING_SECTOR:
        # « Autre » fonctionne au numéro comme au texte : le secteur reste
        # vide, la question libre est reposée et le message suivant sera lu
        # comme le secteur.
        is_other = _fold(text_clean) in {"autre", "autres", "8"}
        if is_other:
            _touch(session, now_dt)
            db.commit()
            return OnboardingTurn(replies=[SECTOR_OTHER_QUESTION], session_id=session.id)
        if _CHOICE_RE.fullmatch(text_clean):
            index = int(text_clean) - 1
            sector = SECTORS[index]
        else:
            try:
                sector = validate_sector(text_clean)
            except SignupError as exc:
                _touch(session, now_dt)
                db.commit()
                return OnboardingTurn(
                    replies=[f"{exc.message}\n\n{SECTOR_QUESTION}"],
                    session_id=session.id,
                )
            if not sector:
                _touch(session, now_dt)
                db.commit()
                return OnboardingTurn(replies=[SECTOR_QUESTION], session_id=session.id)
            canonical_label = {normalize_sector_key(label): label for label in SECTORS}
            sector = canonical_label.get(normalize_sector_key(sector), sector)
        session.sector = sector
        session.state = OnboardingState.AWAITING_CITY
        _touch(session, now_dt)
        db.commit()
        return OnboardingTurn(replies=[CITY_QUESTION], session_id=session.id)

    if session.state == OnboardingState.AWAITING_CITY:
        try:
            city = validate_city(text_clean)
        except SignupError as exc:
            _touch(session, now_dt)
            db.commit()
            return OnboardingTurn(
                replies=[f"{exc.message}\n\n{CITY_QUESTION}"], session_id=session.id
            )
        if not city:
            _touch(session, now_dt)
            db.commit()
            return OnboardingTurn(replies=[CITY_QUESTION], session_id=session.id)
        session.city = city
        session.state = OnboardingState.AWAITING_CONSENT
        session.consent_requested_at = now_dt
        _touch(session, now_dt)
        db.commit()
        return OnboardingTurn(
            replies=[_consent_prompt(session)], session_id=session.id
        )

    if session.state == OnboardingState.AWAITING_CONSENT:
        if intent != "accept":
            _touch(session, now_dt)
            db.commit()
            return OnboardingTurn(replies=[CONSENT_REMINDER], session_id=session.id)
        session.consent_version = CONSENT_VERSION
        session.consent_accepted_at = now_dt
        session.state = OnboardingState.AWAITING_CONFIRMATION
        _touch(session, now_dt)
        record_audit(
            db,
            action="onboarding.consent_accepted",
            resource_type="whatsapp_onboarding",
            resource_id=session.id,
            metadata={"consent_version": CONSENT_VERSION},
        )
        db.commit()
        return OnboardingTurn(
            replies=[_final_confirmation_prompt(session)], session_id=session.id
        )

    if session.state == OnboardingState.AWAITING_CONFIRMATION:
        if intent != "confirm":
            _touch(session, now_dt)
            db.commit()
            return OnboardingTurn(
                replies=[FINAL_CONFIRMATION_REMINDER], session_id=session.id
            )
        return _complete_signup(
            db, session=session, now=now_dt, phone_number_id=phone_number_id
        )

    # État inconnu : ne jamais créer de compte sur un état incohérent.
    _reset_session(session, now_dt)
    db.commit()
    return OnboardingTurn(replies=[BUSINESS_NAME_QUESTION], session_id=session.id)


def _current_question(session: WhatsAppOnboardingSession) -> str:
    if session.state == OnboardingState.AWAITING_BUSINESS_NAME:
        return BUSINESS_NAME_QUESTION
    if session.state == OnboardingState.AWAITING_SECTOR:
        return SECTOR_QUESTION
    if session.state == OnboardingState.AWAITING_CITY:
        return CITY_QUESTION
    if session.state == OnboardingState.AWAITING_CONSENT:
        return _consent_prompt(session)
    if session.state == OnboardingState.AWAITING_CONFIRMATION:
        return _final_confirmation_prompt(session)
    return BUSINESS_NAME_QUESTION


def existing_account_message() -> str:
    """Message pour un numéro déjà connu : jamais de création ni de rattachement."""
    return EXISTING_ACCOUNT_MESSAGE
