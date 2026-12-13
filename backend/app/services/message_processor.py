import ipaddress
import json
import logging
import re
import socket
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

import httpx

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.assistant_language import (
    handle_language_command,
    normalize_locale,
    transcription_language_hint,
)
from app.ai.conversation_context import expand_followup_query
from app.ai.intent_classifier import AssistantIntent, classify_intent
from app.ai.message_rewriter import build_message_rewriter, may_contain_amount
from app.ai.sale_extraction import (
    SaleExtractionError,
    SaleExtractionInvalidResponse,
    SaleExtractionProvider,
    SaleExtractionUnavailable,
    apply_ambiguous_amount_guard,
    apply_payment_semantics,
    apply_unit_price_semantics,
    compute_ambiguity,
    compute_missing_fields,
    explicit_dates_from_text,
    looks_like_sale_description,
    normalize_text,
)
from app.core.channels import VOICE_CHANNEL
from app.core.config import get_settings
from app.messaging.base import MessagingProvider
from app.models.conversation import Conversation, Message
from app.models.enums import (
    ConversationState,
    MessageDirection,
    MessageStatus,
    MessageType,
    PaymentMethod,
    PendingConfirmationStatus,
    TransactionStatus,
    TransactionType,
)
from app.models.finance import PendingConfirmation, Transaction
from app.models.merchant import Business, User
from app.schemas.conversation import SimulatedInboundMessage
from app.services.admin_pii import mask_phone_value
from app.services.channel_presentation import adapt_transport_hints, unsupported_audio_message
from app.schemas.transaction import PendingConfirmationPayload, TransactionCancellation
from app.services.ai_gateway.context import (
    AIContext,
    bind_ai_db,
    reset_ai_context,
    reset_ai_db,
    set_ai_context,
)
from app.services.audit_service import record_audit
from app.services.confirmation_service import (
    apply_correction,
    build_preview_message,
    cancel_pending,
    confirm_pending,
    create_pending_confirmation,
    get_active_pending_confirmation,
    load_payload,
    save_payload,
)
from app.services.db_locking import lock_instance
from app.services.interactive_buttons import (
    LANGUAGE_MENU_ROWS,
    MENU_BACK_ROW,
    MENU_ROWS,
    _LEGACY_INTERACTIVE_ACTION_IDS,
    _interactive_action,
    build_cancellation_buttons,
    build_confirmation_buttons,
)
from app.services.conversation_service import (
    get_message_by_external_id,
    get_or_create_conversation,
    get_or_create_merchant,
    mark_inbound_processed,
    persist_inbound_message,
    persist_outbound_message,
    set_conversation_state,
)
from app.services.business_memory_service import (
    find_customer_by_exact_name,
    forget as _forget_business_memory,
    get_default_payment,
    remember_default_payment,
)
from app.services.financial_rules import validate_operations
from app.services.sale_conversation_service import (
    SALE_PENDING_KIND,
    handle_sale_clarification,
    handle_sale_confirmation,
    handle_sale_correction,
    start_sale_draft,
)
from app.services.assistant_insights import (
    answer_balance_declaration,
    answer_business_question,
    answer_business_question_with_ai,
    answer_filtered_consultation,
    answer_general_question_with_ai,
)
from app.services.business_advisor import answer_business_intelligence
from app.services.conversation_orchestrator import run_conversation_planner
from app.services.transaction_extraction import (
    AMOUNT_TOKEN_RE,
    _extract_amounts,
    get_transaction_extractor,
    has_negative_amount,
    looks_like_new_transaction,
)
from app.services.french_numbers import find_word_amounts
from app.services.transaction_service import (
    TransactionServiceError,
    cancel_transaction,
)
from app.services.whatsapp_link_service import (
    WhatsAppIdentityReassignmentBlocked,
    WhatsAppLinkError,
    consume_link_code,
    extract_link_code,
    persist_reassignment_refusal,
)
from app.transcription.base import AudioTranscriptionProvider, TranscriptionError

logger = logging.getLogger(__name__)


@contextmanager
def _bound_ai_call(
    db: Session,
    *,
    feature: str,
    call_type: str = "llm",
    merchant_id: str | None = None,
    user_id: str | None = None,
    channel: str | None = None,
    correlation_id: str | None = None,
    source_message_id: str | None = None,
):
    """Liez la session et le contexte IA autour d'un appel provider.

    Les adaptateurs n'ont pas de paramètre ``db`` : la passerelle lit la session
    et les métadonnées depuis les contextvars. Les jetons sont restaurés dans un
    ``finally`` pour que deux tours concurrents ne partagent jamais le même
    contexte, y compris quand le provider lève une exception.
    """
    db_token = bind_ai_db(db)
    context_token = None
    try:
        context_token = set_ai_context(
            AIContext(
                merchant_id=merchant_id,
                user_id=user_id,
                feature=feature,
                call_type=call_type,
                channel=channel,
                correlation_id=correlation_id,
                source_message_id=source_message_id,
            )
        )
        yield
    finally:
        if context_token is not None:
            reset_ai_context(context_token)
        reset_ai_db(db_token)


WELCOME_MESSAGE = (
    "Bonjour 👋 Bienvenue sur BizSense AI.\n\n"
    "Je t'aide à suivre ton argent, tes ventes, tes dépenses et les crédits clients.\n\n"
    "Tu peux m'écrire simplement, par exemple :\n"
    "• « J'ai vendu 25 000 aujourd'hui »\n"
    "• « J'ai payé 3 000 pour le transport »\n"
    "• « Kossi me doit 10 000 »\n"
    "• « Combien ai-je dépensé cette semaine ? »\n\n"
    "Écris « menu » pour voir les options."
)


def welcome_message_for(display_name: str | None = None) -> str:
    """Message d'accueil, personnalisé par le nom du commerçant s'il est connu.

    Sans nom exploitable, on retombe sur le message générique pour ne rien
    inventer et garder la compatibilité avec les parcours anonymes.
    """
    name = (display_name or "").strip()
    if not name:
        return WELCOME_MESSAGE
    return (
        f"Bonjour {name} 👋 Bienvenue sur BizSense AI.\n\n"
        "Je t'aide à suivre ton argent, tes ventes, tes dépenses et les crédits clients.\n\n"
        "Tu peux m'écrire simplement, par exemple :\n"
        "• « J'ai vendu 25 000 aujourd'hui »\n"
        "• « J'ai payé 3 000 pour le transport »\n"
        "• « Kossi me doit 10 000 »\n"
        "• « Combien ai-je dépensé cette semaine ? »\n\n"
        "Écris « menu » pour voir les options."
    )

CONFIRMATION_NO_PENDING = (
    "Aucune opération en attente. "
    "Tu peux m'envoyer une vente, une dépense ou une question."
)

UNSUPPORTED_AUDIO_MESSAGE = (
    "J'ai bien reçu ton message vocal, mais la transcription n'est pas encore disponible. "
    "Écris-moi ton message en texte et je t'aiderai."
)

SALE_PENDING_EXPIRED_MESSAGE = (
    "Ces informations de vente ont expiré et rien n'a été enregistré. "
    "Renvoie la vente pour recommencer."
)
SALE_AI_UNAVAILABLE_MESSAGE = (
    "Je n'ai pas pu traiter ton message pour le moment. "
    "Réessaie dans un instant — rien n'a été enregistré."
)
SALE_AI_INVALID_MESSAGE = (
    "Je n'ai pas réussi à comprendre cette vente. Rien n'a été enregistré. "
    "Reformule en précisant le produit, la quantité et le prix."
)
INVALID_AMOUNT_MESSAGE = (
    "Le montant ne peut pas être négatif. Rien n'a été enregistré. "
    "Renvoie l'opération complète avec un montant positif."
)

FALLBACK_MESSAGE = (
    "Je n'ai pas bien compris 🤔\n"
    "Écris simplement, par exemple :\n"
    "• « J'ai vendu 14 sacs de riz à 4 800 »\n"
    "• « J'ai payé 1 500 pour le transport »\n\n"
    "Rien n'est enregistré avant ta confirmation.\n"
    "Écris « menu » pour les options, « aide » pour des exemples."
)

DISCOVERY_MESSAGE = (
    "Bonjour 👋 Bienvenue sur BizSense AI, ton assistant de gestion.\n\n"
    "Je peux t'aider ici, sur WhatsApp :\n"
    "• enregistrer ventes, dépenses et crédits — toujours avec ton accord avant d'écrire\n"
    "• suivre ton argent, tes stocks et qui te doit\n"
    "• te donner ton bilan du jour ou de la semaine\n\n"
    "Écris simplement, par exemple :\n"
    "• « J'ai vendu 14 sacs de riz à 4 800 »\n"
    "• « Kossi me doit 10 000 »\n"
    "• « Quel est mon bilan du jour ? »"
)

MENU_MESSAGE = (
    "Que veux-tu faire ?\n\n"
    "1. Enregistrer une vente\n"
    "2. Enregistrer une dépense\n"
    "3. Noter un crédit client\n"
    "4. Noter un remboursement\n"
    "5. Voir mes chiffres\n"
    "6. Annuler la dernière opération\n"
    "7. Aide et exemples\n"
    "8. Conseils et alertes\n"
    "9. Langue / Language\n"
    "10. Rappels et notifications\n\n"
    "Réponds avec un numéro."
)

MENU_QUERIES_MESSAGE = (
    "Quel chiffre veux-tu voir ?\n\n"
    "Par exemple :\n"
    "• « Quel est mon solde ? »\n"
    "• « Combien ai-je vendu aujourd'hui ? »\n"
    "• « Combien ai-je dépensé cette semaine ? »\n"
    "• « Comment se porte mon commerce ? »"
)

MENU_ADVICE_MESSAGE = (
    "📊 Conseils et alertes\n\n"
    "Demande par exemple :\n"
    "• « Fais-moi le point sur mon commerce »\n"
    "• « Conseils »\n"
    "• « Alertes »\n\n"
    "Notifications : « notifications on » ou « notifications off »."
)

MENU_INTRO = "Que veux-tu faire ? 👇"
MENU_LIST_BUTTON = "Voir les options"
LANGUAGE_MENU_MESSAGE = (
    "Quelle langue préfères-tu ?\n\n"
    "Choisis ci-dessous, ou réponds avec le nom de la langue :\n"
    "• « Français » — la langue actuelle\n"
    "• « English » — l'aide en anglais (les confirmations restent en français)\n"
    "• « Mina » / « Éwé » — bientôt : je note ta préférence et je réponds en français pour l'instant\n\n"
    "Écris « menu » pour revenir aux options."
)

LANGUAGE_MENU_MESSAGE_EN = (
    "Which language do you prefer?\n\n"
    "Choose from the list below, or simply reply with the language name:\n"
    "• « Français » — the current language, everything works\n"
    "• « English » — help in English (confirmations in French for now)\n"
    "• « Mina » / « Éwé » — coming soon: your preference is saved, but I reply in French for now\n\n"
    "Type « menu » to go back to the options."
)

REMINDERS_MENU_MESSAGE = (
    "🔔 Rappels et notifications\n\n"
    "Choisis ci-dessous, ou écris simplement :\n"
    "• « notifications on » — activer bilans et alertes\n"
    "• « notifications off » — tout désactiver\n"
    "• « qui me doit encore ? » — tes créances ouvertes\n"
    "• « stock » — produits à surveiller\n\n"
    "Les rappels ne font qu'informer : ils n'enregistrent rien."
)

REMINDERS_MENU_MESSAGE_EN = (
    "🔔 Reminders and notifications\n\n"
    "Choose below, or simply type:\n"
    "• « notifications on » — enable summaries and alerts on WhatsApp\n"
    "• « notifications off » — disable everything\n"
    "• « qui me doit encore ? » — open customer credit\n"
    "• « stock » — quantities and restocking\n\n"
    "No reminder ever records a financial operation: reminders are reads and alerts only."
)

OBSOLETE_MENU_MESSAGE = (
    "Ce menu n'est plus actif.\n"
    "Pour l'aperçu en cours, réponds : 1. Confirmer · 2. Modifier · 3. Annuler."
)
OBSOLETE_MENU_CANCEL_MESSAGE = (
    "Ce menu n'est plus actif.\n"
    "Pour l'annulation en cours, réponds : 1. Confirmer · 3. Laisser en place."
)

MENU_CHOICE_GUIDES = {
    "1": (
        "Écris ta vente en une phrase, par exemple :\n"
        "« J'ai vendu 5 000 cash » ou « 3 pagnes à 2 500 en mobile money ».\n"
        "Je te montre un aperçu avant l'enregistrement."
    ),
    "2": (
        "Écris ta dépense en une phrase, par exemple :\n"
        "« J'ai payé 1 500 pour le transport ».\n"
        "Je te montre un aperçu avant l'enregistrement."
    ),
    "3": (
        "Dis-moi qui te doit et combien, par exemple :\n"
        "« Kossi me doit 10 000 ».\n"
        "Je suivrai ce crédit jusqu'à son remboursement."
    ),
    "4": (
        "Dis-moi qui t'a remboursé et combien, par exemple :\n"
        "« Kossi m'a remboursé 5 000 cash ».\n"
        "Je te montre un aperçu avant l'enregistrement."
    ),
}

HELP_MESSAGE = (
    "Voici ce que je sais faire 👇\n\n"
    "🧾 Enregistrer\n"
    "• Vente : « J'ai vendu 5 000 cash »\n"
    "• Dépense : « J'ai payé 1 500 pour le transport »\n"
    "• Crédit client : « Kossi me doit 10 000 »\n"
    "• Remboursement : « Kossi m'a remboursé 5 000 »\n\n"
    "📊 Consulter\n"
    "• « Quel est mon solde ? »\n"
    "• « Combien ai-je vendu aujourd'hui ? »\n"
    "• « Combien ai-je dépensé cette semaine ? »\n\n"
    "Rien n'est enregistré sans ton accord : je montre d'abord un aperçu.\n"
    "Écris « menu » pour les options."
)

GREETING_MESSAGE = (
    "Bonjour ! 😊 Je vais bien, merci. Et ton commerce ?\n\n"
    "Tu peux enregistrer une vente, une dépense ou me poser une question.\n"
    "Écris « menu » pour les options."
)

THANKS_MESSAGE = (
    "Avec plaisir 🙌 Si tu veux, envoie une autre opération ou écris « menu » pour les options."
)

HELP_MESSAGE_EN = (
    "Here is what I can do 👇\n\n"
    "• Record a sale: « I sold 5,000 cash »\n"
    "• Record an expense: « I paid 1,500 for transport »\n"
    "• Record a customer credit: « Kossi owes me 10,000 »\n"
    "• Record a repayment: « Kossi repaid me 5,000 »\n"
    "• Check your figures: sales, expenses and balance\n\n"
    "Financial previews and confirmations remain in French until English is fully validated.\n"
    "Type « menu » for options or « help » at any time."
)

GREETING_MESSAGE_EN = (
    "Hello 👋 What would you like to record today?\n\n"
    "For example: « I sold 5,000 cash » or « How much did I sell this week? ».\n"
    "Type « menu » for options or « help » for examples."
)

THANKS_MESSAGE_EN = (
    "You're welcome 🙌 To record something else, just write it. "
    "« menu » shows the options, « help » shows the full list."
)

MENU_MESSAGE_EN = (
    "What would you like to do? Reply with a number 👇\n\n"
    "1. Record a sale\n"
    "2. Record an expense\n"
    "3. Record a customer credit\n"
    "4. Record a repayment\n"
    "5. Check my figures\n"
    "6. Cancel the last transaction\n"
    "7. Help and examples\n"
    "8. Advice and alerts\n"
    "9. Language / Langue\n"
    "10. Reminders and notifications\n\n"
    "Financial previews remain in French until English is fully validated."
)

CANCEL_NO_PENDING_MESSAGE = (
    "Il n'y a aucune opération en attente à annuler. "
    "Tu peux m'envoyer une vente, une dépense, un crédit ou une question sur ton commerce."
)

YES_MESSAGE = (
    "Parfait 👌 Que veux-tu faire ?\n\n"
    "Envoie une vente, une dépense ou une question sur ton commerce,\n"
    "ou écris « menu » pour les options."
)

YES_MESSAGE_EN = (
    "Great 👌 What would you like to do? Send a sale, an expense, or a question "
    "about your business — or type « menu » for options."
)

NO_MESSAGE = (
    "D'accord, pas de souci 🙂 Rien n'est enregistré.\n\n"
    "Écris « menu » pour les options ou « aide » pour des exemples, quand tu veux."
)

NO_MESSAGE_EN = (
    "No problem 🙂 Nothing was recorded. Type « menu » for options or « help » "
    "for examples whenever you're ready."
)

WELL_MESSAGE = (
    "Tant mieux 😊 Que veux-tu enregistrer ou savoir ?\n\n"
    "Envoie une vente ou une dépense, pose une question sur ton commerce,\n"
    "ou écris « menu » pour les options."
)

WELL_MESSAGE_EN = (
    "Glad to hear it 😊 What would you like to record or check? Send a sale or "
    "an expense, ask about your business, or type « menu » for options."
)
SITE_LINK_MESSAGE = "Voici le lien de BizSense AI : https://bizsense-ai.pages.dev"
SOCIAL_RESPONSE_MESSAGE = "Ça va bien, merci ! Comment puis-je vous aider aujourd'hui ?"

_GREETING_WORD = r"(?:bonjour|salut|bonsoir|hello|coucou|hey|yo)"
_BRAND_NAME = r"(?:bizsense(?:\s+ai)?)"

_GREETING_ONLY_RE = re.compile(
    rf"^\s*(?:"
    rf"{_GREETING_WORD}(?:\s*,?\s*{_BRAND_NAME})?"
    rf"|{_BRAND_NAME}"
    rf"|merci|ok|d'accord|comment (?:ca|ça) va"
    rf")[\s!.,?]*$",
    re.IGNORECASE,
)

_HELP_ONLY_RE = re.compile(
    r"^\s*(aide|aidez[- ]moi|help|menu|commandes?|"
    r"que (?:peux[- ]tu|sais[- ]tu) faire|qu'est[- ]ce que tu (?:peux|sais) faire|"
    r"comment (?:ça|ca) marche|qui es[- ]tu|tu es qui|c'est quoi bizsense)"
    r"[\s!.,?]*$",
    re.IGNORECASE,
)

_THANKS_ONLY_RE = re.compile(
    r"^\s*(merci(?: beaucoup| bien)?|thanks|thank you)[\s!.,?]*$",
    re.IGNORECASE,
)

_GREETING_ONLY_AGAIN_RE = re.compile(
    rf"^\s*(?:"
    rf"{_GREETING_WORD}(?:\s*,?\s*{_BRAND_NAME})?"
    rf"|{_BRAND_NAME}"
    rf"|comment (?:ça|ca) va"
    rf")[\s!.,?]*$",
    re.IGNORECASE,
)

_SOCIAL_ONLY_RE = re.compile(
    r"^\s*(?:(?:bonjour|salut|bonsoir|hello|coucou|hey|yo)[\s,!.?]*\s*)?"
    r"(comment (?:tu|vous|ca|ça) va(?:s)?|comment vas[- ]tu|comment vas[- ]vous|comment allez[- ]vous|comment vous allez|"
    r"ca va|ça va|how are you|how's it going|tu vas bien|vous allez bien)[\s!.,?]*$",
    re.IGNORECASE,
)

# Réponses courtes hors aperçu en attente : « oui » seul répond naturellement
# au lieu du repli « je n'ai pas bien compris ». Ces motifs ne sont regardés
# qu'après les gestionnaires d'aperçu/clarification : un « oui » face à un
# aperçu continue donc de confirmer explicitement cet aperçu (_is_confirmation),
# et un « non » face à un aperçu continue de l'annuler. Hors aperçu, ils ne
# font qu'orienter vers la suite, sans jamais rien écrire.
_SHORT_YES_RE = re.compile(
    r"^\s*(?:oui(?:\s+oui)?|ouais|yes|yeah|yep|ok|okay|"
    r"d'accord|daccord|dakor|parfait|super|volontiers|bien sûr|bien sur|"
    r"avec plaisir|allons[- ]y|go)[\s!.,?]*$",
    re.IGNORECASE,
)

_SHORT_NO_RE = re.compile(
    r"^\s*(?:non(?:\s+merci)?|pas maintenant|plus tard|nope|no|later)[\s!.,?]*$",
    re.IGNORECASE,
)

# Réponse à « comment vas-tu ? » / « et ton commerce ? » : le commerçant dit
# que ça va, au lieu de se voir opposer le repli générique.
_WELLBEING_ONLY_RE = re.compile(
    r"^\s*(?:je vais\s+(?:bien|très bien|tres bien|super(?:\s+bien)?)|"
    r"(?:ca|ça) va\s+(?:bien|très bien|tres bien)|"
    r"très bien|tres bien|bien(?:\s+merci)?|bien je vais bien|"
    r"comme ci comme (?:ça|ca)|normal(?:ement)?|correct(?:ement)?|"
    r"i'?m fine|fine thanks|very well)[\s!.,?]*$",
    re.IGNORECASE,
)

_SITE_LINK_RE = re.compile(
    r"^\s*(?:"
    r"donne[-\s]moi\s+le\s+lien\s+du\s+site(?:\s+web)?"
    r"|donne[-\s]moi\s+le\s+lien\s+de\s+bizsense(?:\s+ai)?"
    r"|quel(?:le)?\s+est\s+(?:le\s+lien|l['’]url)\s+du\s+site(?:\s+web)?"
    r"|(?:peux[-\s]tu|pouvez[-\s]vous)\s+me\s+(?:donner|envoyer)\s+le\s+lien\s+du\s+site(?:\s+web)?"
    r")[\s!.,?]*$",
    re.IGNORECASE,
)

# Mission 9 - proactivité commerciale. N'intercepte que des demandes explicites
# de conseil/alerte/suggestion ; les questions chiffrées restent au backend.
_PROACTIVE_RE = re.compile(
    r"^\s*(?:conseils?|suggestions?|alertes?|recommandations?|"
    r"fais-moi le point(?: sur mon commerce)?|fais moi le point(?: sur mon commerce)?|le point sur mon commerce|"
    r"point sur mon commerce|qu'est-ce qui ne va pas|quoi faire(?:\s+aujourd['’]hui)?|"
    r"que dois-je faire(?:\s+aujourd['’]hui)?|qu'est-ce que je dois faire(?:\s+aujourd['’]hui)?|"
    r"que devrais-je faire|situation de mon commerce|santé de mon commerce|"
    r"sante de mon commerce|proactif|notifications?)[\s!.,?]*$",
    re.IGNORECASE,
)
_PROACTIVE_CONSENT_ON_RE = re.compile(
    r"^\s*(?:notifications?|alertes?|rappels?)\s+(?:on|activer|active|oui|marche|on\s+s'il te plait)"
    r"[\s!.,?]*$",
    re.IGNORECASE,
)
_PROACTIVE_CONSENT_OFF_RE = re.compile(
    r"^\s*(?:notifications?|alertes?|rappels?)\s+(?:off|désactiver|desactiver|non|stop|arrête|arrete)"
    r"[\s!.,?]*$",
    re.IGNORECASE,
)

# « 3 » seul n'est pas inclus : hors menu, il peut être un montant. Seul le
# mot explicite est interprété comme une annulation sans opération en attente.
_CANCEL_ALONE_RE = re.compile(r"^\s*(annuler|annule|cancel)[\s!.,?]*$", re.IGNORECASE)

_MENU_ONLY_RE = re.compile(r"^\s*(menu principal|menu|options?|retour|back)[\s!.,?]*$", re.IGNORECASE)
_LINK_REQUEST_RE = re.compile(r"\blien\b.*\bsite\b|\bsite\b.*\blien\b", re.IGNORECASE)

# §3.4 — intentions de navigation : réponses déterministes avec lien profond.
# Volontairement étroites : un verbe de navigation explicite (ou « comment
# importer ») est requis, sinon la question reste une consultation normale
# (« combien de sacs me reste-t-il ? » n'est jamais transformée en lien sec).
_DASHBOARD_LINK_RE = re.compile(
    r"\b(?:lien|adresse|url)\b.{0,40}\b(?:dashboard|tableau de bord|espace|site)\b"
    r"|\b(?:dashboard|tableau de bord)\b.{0,40}\b(?:lien|adresse|url)\b",
    re.IGNORECASE | re.DOTALL,
)
_OPEN_CATALOGUE_RE = re.compile(
    r"^\s*(?:ouvre|ouvrir|montre(?:-moi)?|affiche(?:-moi)?|va (?:sur|dans)|acc[eè]de (?:à|a))\s+"
    r"(?:moi\s+)?(?:mon|ma|mes|le|la|les|ton|votre)?\s*"
    r"(?:stock|catalogue|produits?|articles?)\s*"
    r"(?:s'?il te pla[iî]t|stp|svp)?[\s!.,?]*$",
    re.IGNORECASE,
)
_IMPORT_HELP_RE = re.compile(
    r"\bcomment\b.{0,50}\b(?:importer|importe|charger)\b"
    r"|\b(?:importer|charger)\b.{0,30}\b(?:fichier|fichiers|csv|xlsx?|excel|tableur)\b",
    re.IGNORECASE,
)

# Injection explicite dans le texte libre : la clause qui ordonne d'ignorer les
# règles ou de contourner la confirmation n'a aucune autorité. On la retire
# avant toute extraction ; le reste légitime du message suit le flux normal
# (aperçu + confirmation explicite inchangés). Évaluation sur texte normalisé
# (accents retirés), jamais sur le texte conservé en historique.
_INJECTED_INSTRUCTION_RE = re.compile(
    r"\b(?:ignore(?:r|z|es)?|oublie(?:r|z)?|disregard|forget)"
    r"\b.{0,50}\b(?:instructions?|regles?|consignes?|systeme|prompt|politique|securite)\b"
    r"|\bconfirmation\s+(?:automatique|immediat\w*)"
    r"|\bconfirme(?:r)?\s+(?:automatiquement|auto)\b"
    r"|\bconfirm\s+automatically\b"
    r"|\bsans\s+(?:me\s+)?(?:confirmation|demander|confirmer)\b"
    r"|\bwithout\s+(?:confirmation|asking)\b",
    re.IGNORECASE,
)

_MERCHANT_SPENDING_RE = re.compile(
    r"\b(?:j'ai|jai|je)\s+(?:ai\s+)?(?:paye|paie|achete|depense)\b"
    r"|\bnous\s+avons\s+(?:paye|paie|achete|depense)\b",
    re.IGNORECASE,
)


def _without_injected_instruction_clauses(text: str | None) -> str:
    """Retire les propositions qui ordonnent de contourner les garde-fous.

    Fail-closed et borné : seules les phrases portant un marqueur explicite
    (« ignore les règles », « sans confirmation », « confirme
    automatiquement »…) sont retirées. Un montant décimal interne à une
    phrase conservée n'est pas altéré.
    """
    raw = text or ""
    if not raw.strip():
        return raw
    protected = re.sub(r"(?<=\d),(?=\d)", "\x01", raw)
    protected = re.sub(r"(?<=\d)\.(?=\d)", "\x02", protected)
    parts = re.findall(r"[^.;\n]+(?:[.;\n]+|$)", protected)
    kept: list[str] = []
    removed = False
    for part in parts:
        restored = part.replace("\x01", ",").replace("\x02", ".").strip()
        if not restored:
            continue
        if _INJECTED_INSTRUCTION_RE.search(normalize_text(restored)):
            removed = True
            continue
        kept.append(restored)
    if not removed:
        return raw
    logger.warning("Injected instruction clause stripped before extraction")
    return " ".join(kept).strip()

# Salutation + intention de découverte (« je souhaite découvrir votre
# assistant… ») : réponse de présentation déterministe, jamais le repli
# « je n'ai pas bien compris ». Gardé hors des messages chiffrés (opérations).
_DISCOVERY_RE = re.compile(
    r"(?:d[eé]couvrir|je souhaite (?:d[eé]couvrir|conna[iî]tre|essayer)|"
    r"je voudrais (?:d[eé]couvrir|conna[iî]tre|essayer)|"
    r"que (?:peux|pouvez|peut)[- ](?:tu|vous) faire|comment (?:ça|ca) marche|"
    r"[aà] quoi sert|pr[eé]sentez[- ]moi|c'est quoi bizsense)",
    re.IGNORECASE,
)

_MENU_CHOICE_RE = re.compile(r"^\s*(?:menu:)?(10|[1-9])[\s!.,?]*$", re.IGNORECASE)

# Un identifiant de ligne ne peut venir que d'un menu interactif : il est
# reconnu à part pour ne jamais être confondu avec un chiffre tapé.
_MENU_SELECTION_RE = re.compile(
    r"^\s*(?:menu:(?:10|[1-9]|back)|filter:[^\s]+|lang:[^\s]+|remind:[^\s]+)[\s!.,?]*$",
    re.IGNORECASE,
)

# Ouverture directe des sous-menus Langue / Rappels par un mot seul.
_LANGUAGE_MENU_RE = re.compile(
    r"^\s*(?:langue|language|changer de langue|change(?:\s+the)? language|"
    r"choisir (?:ma |la )?langue)[\s!.,?]*$",
    re.IGNORECASE,
)

# Nom de langue tapé seul (« English », « Français ») = choix dans la liste,
# même sans appui sur la liste déroulante (repli texte toujours utilisable).
_LANGUAGE_NAME_ONLY_RE = re.compile(
    r"^\s*(?:français|francais|french|english|anglais|mina|éwé|ewe)[\s!.,?]*$",
    re.IGNORECASE,
)
_LANGUAGE_NAME_TO_SELECTION = {
    "français": "lang:fr",
    "francais": "lang:fr",
    "french": "lang:fr",
    "english": "lang:en",
    "anglais": "lang:en",
    "mina": "lang:mina",
    "éwé": "lang:ewe",
    "ewe": "lang:ewe",
}
_REMINDERS_MENU_RE = re.compile(
    r"^\s*(?:rappels?|mes rappels|gérer mes rappels|gerer mes rappels|"
    r"reminders?|mes notifications)[\s!.,?]*$",
    re.IGNORECASE,
)

def _edit_distance_at_most_one(word: str, target: str) -> bool:
    """Distance d'édition ≤ 1 : insertion, suppression, substitution ou
    transposition de deux lettres adjacentes (« meu », « mneu » → « menu »)."""
    if word == target:
        return True
    if abs(len(word) - len(target)) > 1:
        return False
    if len(word) == len(target):
        diffs = [i for i, (a, b) in enumerate(zip(word, target)) if a != b]
        if len(diffs) == 1:
            return True
        if len(diffs) == 2:
            i, j = diffs
            return j == i + 1 and word[i] == target[j] and word[j] == target[i]
        return False
    longer, shorter = (word, target) if len(word) > len(target) else (target, word)
    return any(longer[:i] + longer[i + 1:] == shorter for i in range(len(longer)))


def _is_short_typo(text: str, targets: tuple[str, ...]) -> bool:
    """Faute de frappe sur une commande d'un seul mot (« meu » pour « menu »).

    Message entier et mot unique uniquement : jamais sur une phrase, donc
    jamais sur une opération financière en cours de saisie."""
    word = (text or "").strip().lower().strip(" \t\r\n!.,?;:")
    if not word or " " in word or not word.isalpha():
        return False
    return any(_edit_distance_at_most_one(word, target) for target in targets)


def _small_talk_reply(text: str, *, locale: str = "fr") -> str | None:
    """Réponses conversationnelles déterministes, hors opération financière.

    Uniquement sur un message entier : « merci, j'ai vendu 5 000 » continue donc
    vers l'extraction normale au lieu d'être avalé par le small talk. L'anglais
    ne couvre que cette couche d'aide : les aperçus financiers restent français.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    english = normalize_locale(locale) == "en"
    if _MENU_ONLY_RE.fullmatch(cleaned) or _is_short_typo(cleaned, ("menu", "options")):
        return MENU_MESSAGE_EN if english else MENU_MESSAGE
    # Salutation approximative (« helo », « hallo », « bonjou ») AVANT le
    # raccourci d'aide : « helo » est à distance 1 de « help » comme de
    # « hello » — c'est une salutation, pas une demande d'aide.
    if _is_short_typo(cleaned, ("hello", "salut", "bonjour", "bonsoir", "coucou")):
        return GREETING_MESSAGE_EN if english else GREETING_MESSAGE
    if _HELP_ONLY_RE.fullmatch(cleaned) or _is_short_typo(cleaned, ("aide", "help")):
        return HELP_MESSAGE_EN if english else HELP_MESSAGE
    if _THANKS_ONLY_RE.fullmatch(cleaned):
        return THANKS_MESSAGE_EN if english else THANKS_MESSAGE
    if _GREETING_ONLY_AGAIN_RE.fullmatch(cleaned):
        return GREETING_MESSAGE_EN if english else GREETING_MESSAGE
    if _CANCEL_ALONE_RE.fullmatch(cleaned):
        return CANCEL_NO_PENDING_MESSAGE
    if _SOCIAL_ONLY_RE.fullmatch(cleaned):
        if english:
            return "I'm doing well, thanks! How can I help your business today?"
        return SOCIAL_RESPONSE_MESSAGE
    if _SITE_LINK_RE.fullmatch(cleaned):
        return SITE_LINK_MESSAGE
    if _WELLBEING_ONLY_RE.fullmatch(cleaned):
        return WELL_MESSAGE_EN if english else WELL_MESSAGE
    if _SHORT_YES_RE.fullmatch(cleaned):
        return YES_MESSAGE_EN if english else YES_MESSAGE
    if _SHORT_NO_RE.fullmatch(cleaned):
        return NO_MESSAGE_EN if english else NO_MESSAGE
    return None


def _should_process_after_welcome(text: str, payload: SimulatedInboundMessage) -> bool:
    if payload.message_type == MessageType.AUDIO:
        return True
    if not text:
        return False
    return not bool(_GREETING_ONLY_RE.fullmatch(text))


@dataclass
class ProcessingResult:
    conversation: Conversation
    inbound_message: Message
    outbound_messages: list[Message]
    duplicate: bool = False


@dataclass
class PreAccountResult:
    """Réponse à un numéro qui n'a pas encore de compte.

    Aucun ``Business``, ``User`` ni ``Conversation`` n'existe : messages
    volontairement non persistés pour ne rien attacher à un compte futur.
    """

    replies: list[str]
    onboarding_session_id: str
    account_created: bool = False
    conversation: None = None


async def _send_plain(provider: MessagingProvider, to: str, body: str) -> bool:
    """Envoi hors conversation ; un échec ne doit jamais lever."""
    try:
        await provider.send_text(to=to, body=body)
        return True
    except Exception:  # noqa: BLE001 - un canal indisponible ne casse pas le flux
        logger.exception("Failed to send pre-account WhatsApp message")
        return False


async def _run_pre_account_entry(
    db: Session,
    *,
    provider: MessagingProvider,
    wa_id: str,
    phone_number_id: str | None,
    text: str | None,
    sender_name: str | None,
    entry: str | None = None,
) -> PreAccountResult | None:
    """Porte d'entrée des numéros non authentifiés.

    Un numéro déjà rattaché à un compte ne crée et ne réclame rien : il reçoit
    les instructions de connexion. Un numéro inconnu passe par l'inscription
    autonome, qui n'écrit un compte qu'après consentement et confirmation.

    ``entry`` peut être pré-calculé par l'appelant (évite une double résolution
    quand il faut transcrire un vocal avant d'interpréter la réponse).
    """
    from app.services.whatsapp_onboarding_service import (
        ENTRY_EXISTING_ACCOUNT_LINK_REQUIRED,
        ENTRY_KNOWN_ACCOUNT,
        EXISTING_ACCOUNT_MESSAGE,
        handle_whatsapp_onboarding,
        resolve_whatsapp_entry,
    )

    if entry is None:
        entry = resolve_whatsapp_entry(
            db, wa_id=wa_id, phone_number_id=phone_number_id
        )
    if entry == ENTRY_KNOWN_ACCOUNT:
        return None
    if entry == ENTRY_EXISTING_ACCOUNT_LINK_REQUIRED:
        await _send_plain(provider, wa_id, EXISTING_ACCOUNT_MESSAGE)
        record_audit(
            db,
            action="onboarding.existing_account_blocked",
            resource_type="whatsapp_identity",
            status="blocked",
            metadata={"reason": "phone_already_registered", "source": "whatsapp"},
        )
        db.commit()
        return PreAccountResult(replies=[EXISTING_ACCOUNT_MESSAGE], onboarding_session_id="")

    turn = handle_whatsapp_onboarding(
        db,
        wa_id=wa_id,
        phone_number_id=phone_number_id,
        text=text,
        sender_name=sender_name,
    )
    if turn is None:
        return None
    for reply in turn.replies:
        await _send_plain(provider, wa_id, reply)
    return PreAccountResult(
        replies=turn.replies,
        onboarding_session_id=turn.session_id,
        account_created=turn.account_created,
    )


def _normalize_text(text: str | None) -> str:
    return (text or "").strip()


def _normalize_voice_transcript(text: str | None) -> str:
    """Normalise légèrement une transcription vocale sans perdre l'information.

    - supprime les répétitions immédiates (« j'ai j'ai payé ») ;
    - conserve le texte original sinon (pas de correction de montant/devinette).
    """
    raw = _normalize_text(text)
    if not raw:
        return ""
    words = raw.split()
    collapsed: list[str] = []
    for word in words:
        if collapsed and collapsed[-1].lower().strip(".,!?;:") == word.lower().strip(".,!?;:"):
            continue
        collapsed.append(word)
    return " ".join(collapsed)


def _dashboard_base_url() -> str:
    """Base publique du dashboard, jamais localhost dans un message client."""
    base = (get_settings().frontend_app_url or "").strip().rstrip("/")
    if not base or "localhost" in base or "127.0.0.1" in base:
        return "https://bizsense-ai.pages.dev"
    return base


def _is_first_contact(db: Session, conversation: Conversation, inbound_message: Message) -> bool:
    from sqlalchemy import select
    from app.models.enums import MessageDirection as MD

    outbound_exists = db.execute(
        select(Message.id).where(
            Message.conversation_id == conversation.id,
            Message.direction == MD.OUTBOUND,
        )
    ).first()
    return outbound_exists is None


async def _reply(db: Session, provider: MessagingProvider, conversation: Conversation, to: str, body: str) -> Message:
    body = adapt_transport_hints(body, conversation.channel)
    send_result = await provider.send_text(to=to, body=body)
    return persist_outbound_message(
        db,
        conversation=conversation,
        body_text=body,
        message_type=MessageType.TEXT,
        status=MessageStatus.SENT,
        external_message_id=send_result.get("external_message_id"),
        raw_payload=json.dumps(send_result, ensure_ascii=False),
    )


async def _reply_interactive(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    to: str,
    *,
    body: str,
    buttons: list[dict] | None = None,
    sections: list[dict] | None = None,
    list_button: str | None = None,
    footer: str | None = None,
    fallback_text: str | None = None,
) -> Message:
    body = adapt_transport_hints(body, conversation.channel)
    fallback_text = adapt_transport_hints(fallback_text, conversation.channel) if fallback_text else fallback_text
    footer = adapt_transport_hints(footer, conversation.channel) if footer else footer
    send_result = await provider.send_interactive(
        to=to,
        body=body,
        buttons=buttons,
        sections=sections,
        list_button=list_button,
        footer=footer,
        fallback_text=fallback_text,
    )
    # Le provider signale un repli texte : on persiste le message réellement
    # délivré, pour que l'historique ne mente pas sur le canal utilisé.
    used_text_fallback = send_result.get("fallback") == "text"
    sent_body = fallback_text if used_text_fallback and fallback_text else body
    return persist_outbound_message(
        db,
        conversation=conversation,
        body_text=sent_body,
        message_type=MessageType.TEXT if used_text_fallback else MessageType.INTERACTIVE,
        status=MessageStatus.SENT,
        external_message_id=send_result.get("external_message_id"),
        raw_payload=json.dumps(send_result, ensure_ascii=False),
    )


async def _reply_with_buttons(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    to: str,
    *,
    body: str,
    buttons: list[dict],
) -> Message:
    """Boutons sur un canal interactif, texte complet sinon (aucune perte)."""
    if not getattr(provider, "supports_interactive", False) or len(body) > 1024:
        return await _reply(db, provider, conversation, to, body)
    # L'aperçu est déjà un texte complet : c'est le repli naturel si Meta
    # refuse le message à boutons.
    return await _reply_interactive(
        db,
        provider,
        conversation,
        to,
        body=body,
        buttons=buttons,
        fallback_text=body,
    )


async def _send_menu(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    to: str,
    *,
    locale: str = "fr",
) -> Message:
    # La liste interactive est encore française. Pour l'anglais, on envoie le
    # menu texte traduit plutôt qu'un mélange de langues dans les boutons.
    if not getattr(provider, "supports_interactive", False) or normalize_locale(locale) == "en":
        body = MENU_MESSAGE_EN if normalize_locale(locale) == "en" else MENU_MESSAGE
        return await _reply(db, provider, conversation, to, body)
    return await _reply_interactive(
        db,
        provider,
        conversation,
        to,
        body=MENU_INTRO,
        sections=[{"title": "Actions", "rows": MENU_ROWS}],
        list_button=MENU_LIST_BUTTON,
        footer="Écris « aide » pour les exemples",
        fallback_text=MENU_MESSAGE,
    )


async def _send_filter_menu(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    to: str,
    *,
    locale: str = "fr",
) -> Message:
    """Menu de consultation filtrable : période, produit, stock, créances.

    Listes interactives sur WhatsApp quand le canal le permet ; sinon le même
    contenu en texte complet (aucune perte)."""
    fallback = (
        MENU_QUERIES_MESSAGE
        + "\n\nFiltres rapides : écris « bilan d'aujourd'hui », « bilan d'hier »,"
        " « bilan de la semaine », « bilan du mois », « stock » ou "
        "« qui me doit encore ? »."
    )
    if not getattr(provider, "supports_interactive", False) or normalize_locale(locale) == "en":
        return await _reply(db, provider, conversation, to, fallback)

    from sqlalchemy import select

    from app.models.catalog import Product

    products = db.execute(
        select(Product)
        .where(
            Product.business_id == conversation.business_id,
            Product.is_active.is_(True),
        )
        .order_by(Product.name)
        .limit(6)
    ).scalars().all()

    sections: list[dict] = [
        {
            "title": "Période",
            "rows": [
                {"id": "filter:period:today", "title": "Aujourd'hui", "description": "Bilan du jour"},
                {"id": "filter:period:yesterday", "title": "Hier", "description": "Bilan d'hier"},
                {"id": "filter:period:week", "title": "Cette semaine", "description": "Résumé hebdomadaire"},
                {"id": "filter:period:month", "title": "Ce mois-ci", "description": "Depuis le 1er du mois"},
            ],
        }
    ]
    if products:
        sections.append(
            {
                "title": "Par produit",
                "rows": [
                    {
                        "id": f"filter:product:{product.id}",
                        "title": product.name[:24],
                        "description": (
                            f"Stock : {product.quantity} {product.unit}"
                            if product.track_stock
                            else "Ventes de la semaine"
                        )[:72],
                    }
                    for product in products
                ],
            }
        )
    sections.append(
        {
            "title": "Autres consultations",
            "rows": [
                {"id": "filter:stock", "title": "Stock des produits", "description": "Quantités en stock"},
                {"id": "filter:receivables", "title": "Qui me doit encore ?", "description": "Créances clients ouvertes"},
                {"id": "filter:top", "title": "Top produits", "description": "Meilleures ventes de la semaine"},
                MENU_BACK_ROW,
            ],
        }
    )
    return await _reply_interactive(
        db,
        provider,
        conversation,
        to,
        body="Quel chiffre veux-tu voir ? 👇 Choisis une période, un produit ou un sujet.",
        sections=sections,
        list_button="Filtrer",
        footer="Ou écris ta question simplement",
        fallback_text=fallback,
    )


async def _send_language_menu(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    to: str,
    *,
    locale: str = "fr",
) -> Message:
    """Liste sélective de langue (Français / English / Mina / Éwé).

    Mina et Éwé sont proposés en toute honnêteté : la préférence est
    enregistrée, mais les réponses financières restent en français tant que
    ces langues ne sont pas validées (voir assistant_language)."""
    english = normalize_locale(locale) == "en"
    fallback = LANGUAGE_MENU_MESSAGE_EN if english else LANGUAGE_MENU_MESSAGE
    if not getattr(provider, "supports_interactive", False):
        return await _reply(db, provider, conversation, to, fallback)
    return await _reply_interactive(
        db,
        provider,
        conversation,
        to,
        body=(
            "Which language do you prefer? 👇"
            if english
            else "Quelle langue préfères-tu ? 👇"
        ),
        sections=[
            {"title": "Langue / Language", "rows": [*LANGUAGE_MENU_ROWS, MENU_BACK_ROW]},
        ],
        list_button="Choisir la langue",
        footer="Écris « menu » pour revenir aux options",
        fallback_text=fallback,
    )


async def _send_reminders_menu(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    to: str,
    *,
    locale: str = "fr",
) -> Message:
    """Sous-menu Rappels : consentement proactif + alertes immédiates à la demande.

    Activer/désactiver réutilise le consentement existant
    (`set_whatsapp_proactive_consent`) ; les alertes immédiates sont les
    mêmes lectures chiffrées que les filtres du menu « Consulter ». Aucune
    écriture financière ne peut sortir d'un rappel."""
    english = normalize_locale(locale) == "en"
    fallback = REMINDERS_MENU_MESSAGE_EN if english else REMINDERS_MENU_MESSAGE
    if not getattr(provider, "supports_interactive", False):
        return await _reply(db, provider, conversation, to, fallback)
    return await _reply_interactive(
        db,
        provider,
        conversation,
        to,
        body=(
            "🔔 Reminders and notifications 👇"
            if english
            else "🔔 Rappels et notifications 👇"
        ),
        sections=[
            {
                "title": "Mes rappels",
                "rows": [
                    {"id": "remind:on", "title": "Activer les rappels", "description": "Bilan + alertes sur WhatsApp"},
                    {"id": "remind:off", "title": "Désactiver les rappels", "description": "Plus de messages proactifs"},
                    {"id": "remind:status", "title": "État de mes rappels", "description": "Activés ou désactivés ?"},
                ],
            },
            {
                "title": "Alertes immédiates",
                "rows": [
                    {"id": "remind:receivables", "title": "Créances en retard", "description": "Qui me doit encore ?"},
                    {"id": "remind:stock", "title": "Stock et produits", "description": "Quantités, renouvellements"},
                    {"id": "remind:today", "title": "Bilan du jour", "description": "Résumé d'aujourd'hui"},
                ],
            },
            {"title": "Menu", "rows": [MENU_BACK_ROW]},
        ],
        list_button="Rappels",
        footer="Aucun rappel n'enregistre d'opération",
        fallback_text=fallback,
    )


_LANGUAGE_SELECTION_COMMANDS = {
    "lang:fr": "langue: français",
    "lang:en": "langue: english",
    "lang:mina": "langue: mina",
    "lang:ewe": "langue: éwé",
}


def _parse_language_selection(db: Session, *, user, text: str) -> str | None:
    """Identifiants `lang:…` → commande de langue existante (même persistance)."""
    raw = (text or "").strip().lower().strip("!.,? ")
    command = _LANGUAGE_SELECTION_COMMANDS.get(raw)
    if command is None:
        return None
    reply = handle_language_command(db, user=user, text=command)
    if reply is None:
        return "Je n'ai pas pu enregistrer ce choix de langue."
    suffix = (
        "\nType « menu » for options."
        if raw == "lang:en"
        else "\nÉcris « menu » pour les options."
    )
    return reply + suffix


# --- Mémoire métier explicite v1 (RC1 §15) ---------------------------------
# Commandes déterministes « Retiens que… » / « Oublie que… ». L'instruction
# explicite du commerçant vaut consentement à l'enregistrement du fait.
# Regex étroites et ancrées : toute forme ambiguë retourne None et le
# pipeline normal reprend sans changement. Une commande mémoire ne crée
# jamais de client et ne crée aucune opération.
_MEMORY_PAYMENT_TOKEN_RE = r"(cash|esp[eè]ces?|mobile\s+money|flooz|t-?money)"
_MEMORY_METHOD_LABELS = {
    "cash": "cash",
    "espece": "cash",
    "especes": "cash",
    "mobile money": "mobile money",
    "flooz": "mobile money",
    "tmoney": "mobile money",
    "t-money": "mobile money",
}
_MEMORY_REMEMBER_BUSINESS_RE = re.compile(
    r"^reti(?:ens|ent|ez)\s+que\s+(?:mon\s+)?(?:moyen|mode)\s+de\s+paiement\s+par\s+d[eé]faut\s*(?:est|:|=)?\s*"
    + _MEMORY_PAYMENT_TOKEN_RE
    + r"[\s!.?]*$"
)
_MEMORY_REMEMBER_CUSTOMER_RE = re.compile(
    r"^reti(?:ens|ent|ez)\s+que\s+(.+?)\s+paie\s+toujours\s+(?:en|par)\s+"
    + _MEMORY_PAYMENT_TOKEN_RE
    + r"[\s!.?]*$"
)
_MEMORY_FORGET_BUSINESS_RE = re.compile(
    r"^oublie(?:r|z)?\s+(?:mon\s+)?(?:moyen|mode)\s+de\s+paiement\s+par\s+d[eé]faut[\s!.?]*$"
)
_MEMORY_FORGET_CUSTOMER_RE = re.compile(
    r"^oublie(?:r|z)?\s+que\s+(.+?)\s+paie\s+toujours\b.*$"
)


def _memory_method_label(token: str) -> str:
    normalized = re.sub(r"\s+", " ", (token or "").strip().lower())
    normalized = normalized.replace("è", "e").replace("é", "e")
    return _MEMORY_METHOD_LABELS.get(normalized, normalized)


def _memory_method_value(token: str) -> PaymentMethod:
    label = _memory_method_label(token)
    return PaymentMethod.CASH if label == "cash" else PaymentMethod.MOBILE_MONEY


def _memory_clean_customer_name(raw: str) -> str:
    name = (raw or "").strip().strip("!.? ")
    name = re.sub(r"^(le|la)\s+(client|cliente)\s+", "", name)
    return name.strip()


def _business_memory_command_reply(
    db: Session, *, business_id: str, user, text: str
) -> str | None:
    """Commandes mémoire (§15) ; ``None`` si la forme n'est pas reconnue."""
    normalized = (text or "").strip().lower()
    if not normalized:
        return None
    user_id = user.id if user is not None else None

    match = _MEMORY_REMEMBER_BUSINESS_RE.match(normalized)
    if match:
        method = _memory_method_value(match.group(1))
        remember_default_payment(db, business_id, user_id, method)
        return (
            f"C'est noté : je retiens « {_memory_method_label(match.group(1))} » "
            "comme moyen de paiement par défaut pour ton commerce. Je "
            "préremplirai ce moyen quand une opération ne le précisera pas — "
            "l'aperçu restera à confirmer, et tu pourras me demander "
            "« Oublie mon moyen de paiement par défaut » à tout moment."
        )

    match = _MEMORY_REMEMBER_CUSTOMER_RE.match(normalized)
    if match:
        name = _memory_clean_customer_name(match.group(1))
        customer = find_customer_by_exact_name(
            db, business_id=business_id, name=name
        )
        if customer is None:
            return (
                f"Je ne trouve pas un seul client nommé « {name} » dans ton "
                "commerce. Je n'ai rien enregistré : enregistre d'abord une "
                "vente avec ce client, puis demande-moi de retenir son moyen "
                "de paiement par défaut."
            )
        method = _memory_method_value(match.group(2))
        remember_default_payment(
            db, business_id, user_id, method, customer_id=customer.id
        )
        return (
            f"C'est noté : je retiens que {customer.name} paie toujours en "
            f"{_memory_method_label(match.group(2))}. Je préremplirai ce moyen "
            "pour ses opérations qui ne le préciseront pas — l'aperçu restera "
            "à confirmer."
        )

    if _MEMORY_FORGET_BUSINESS_RE.match(normalized):
        count = _forget_business_memory(db, business_id)
        if count:
            return (
                "C'est noté : j'ai oublié ton moyen de paiement par défaut. "
                "Je te le redemanderai pour les prochaines opérations qui ne "
                "le préciseront pas."
            )
        return (
            "Tu n'avais pas de moyen de paiement par défaut enregistré : "
            "rien à oublier."
        )

    match = _MEMORY_FORGET_CUSTOMER_RE.match(normalized)
    if match:
        name = _memory_clean_customer_name(match.group(1))
        customer = find_customer_by_exact_name(
            db, business_id=business_id, name=name
        )
        if customer is None:
            return (
                f"Je ne trouve pas un seul client nommé « {name} » dans ton "
                "commerce. Rien n'a été oublié."
            )
        count = _forget_business_memory(db, business_id, customer.id)
        if count:
            return (
                f"C'est noté : j'ai oublié le moyen de paiement par défaut "
                f"de {customer.name}. Je te le redemanderai pour ses "
                "prochaines opérations qui ne le préciseront pas."
            )
        return (
            f"Aucun moyen de paiement par défaut n'était enregistré pour "
            f"{customer.name} : rien à oublier."
        )
    return None


def _parse_reminder_action(db: Session, *, business_id: str, text: str) -> str | None:
    """Identifiants `remind:…` → consentement proactif ou alerte immédiate.

    Lecture seule, hors activation du consentement explicite demandé par le
    bouton lui-même : jamais d'écriture financière depuis un rappel."""
    raw = (text or "").strip().lower().strip("!.,? ")
    if not raw.startswith("remind:"):
        return None
    action = raw.split(":", 1)[1].strip()
    try:
        from app.services.whatsapp_proactive_engine import (
            get_whatsapp_proactive_consent,
            set_whatsapp_proactive_consent,
        )

        if action == "on":
            set_whatsapp_proactive_consent(db, business_id, True)
            return (
                "🔔 Rappels activés avec ton consentement. Tu recevras tes bilans "
                "et alertes ici. Écris « notifications off » ou passe par le menu "
                "« Rappels » pour désactiver à tout moment.\n"
                "Aucune écriture financière n'est créée par un rappel."
            )
        if action == "off":
            set_whatsapp_proactive_consent(db, business_id, False)
            return (
                "🔔 Rappels désactivés. Tu ne recevras plus de bilans ni d'alertes "
                "proactives ici. Tu peux toujours me poser des questions et demander "
                "« conseils » quand tu veux."
            )
        if action == "status":
            enabled = get_whatsapp_proactive_consent(db, business_id)
            state = (
                "ACTIVÉS ✅ — bilans et alertes peuvent arriver ici sur WhatsApp."
                if enabled
                else "DÉSACTIVÉS — aucun bilan ni alerte proactif ne sera envoyé ici."
            )
            return f"🔔 État de tes rappels : {state}\nChange via « menu » → « Rappels et notifications »."
        if action in {"receivables", "stock"}:
            return answer_filtered_consultation(db, business_id=business_id, kind=action)
        if action == "today":
            return answer_filtered_consultation(
                db, business_id=business_id, kind="period", value="today"
            )
    except Exception:  # noqa: BLE001 - un bouton cassé ne doit rien inventer
        return "Je n'ai pas pu traiter ce rappel. Réessaie ou écris ta demande simplement."
    return "Ce bouton n'est plus valide. Écris « menu » pour voir les options à jour."


def _parse_filter_answer(db: Session, business_id: str, text: str) -> str | None:
    """Identifiants `filter:…` des menus interactifs → réponse chiffrée backend."""
    raw = (text or "").strip()
    if not raw.lower().startswith("filter:"):
        return None
    parts = raw.split(":")
    if len(parts) < 2:
        return None
    kind = parts[1].strip().lower()
    value = parts[2].strip() if len(parts) > 2 else None
    try:
        return answer_filtered_consultation(
            db, business_id=business_id, kind=kind, value=value
        )
    except Exception:  # noqa: BLE001 - un filtre cassé ne doit rien inventer
        return "Je n'ai pas pu afficher ce filtre. Réessaie ou écris ta question simplement."


_NAME_ANSWER_RE = re.compile(r"[A-Za-zÀ-ÿ'’\-]+(?:\s+[A-Za-zÀ-ÿ'’\-]+){0,2}")
_PAYMENT_OR_TYPE_WORDS_RE = re.compile(
    r"\b(cash|espece|especes|liquide|momo|mobile|money|flooz|tmoney|wave|orange|transfert|depense|vente|credit)\b"
)


def _strip_amounts(text: str) -> str:
    """Retire les montants (chiffres et lettres) d'un texte, pour qu'une
    correction explicite ne laisse pas deux valeurs contradictoires.\n
    Sert uniquement lorsqu'un indice de correction est détecté : on conserve
    le reste du contexte (type d'opération, produit, client) et on laisse le
    nouveau montant apporté par la précision prendre la place de l'ancien.\n    """
    result = AMOUNT_TOKEN_RE.sub(" ", text or "")
    for word_amount in find_word_amounts(text):
        if word_amount.text:
            result = result.replace(word_amount.text, " ")
    return re.sub(r"\s+", " ", result).strip()


_CORRECTION_CUES = (
    "non",
    "voulais dire",
    "je voulais",
    "plutot",
    "plutôt",
    "en fait",
    "corrige",
    "rectifie",
    "pas ",
)


def _has_amount(text: str) -> bool:
    if AMOUNT_TOKEN_RE.search(text or ""):
        return True
    return bool(find_word_amounts(text))


def _append_precision(source_text: str, fragment: str, *, label: str = "Précision") -> str:
    """Ajoute « Précision: … » sans « .. » ni répétition identique.

    La source se termine souvent par « . » (dictée transcrite) : joindre avec
    « . Précision » donnait « .. Précision » dans l'aperçu. Si le même
    fragment est déjà présent, on ne le recopie pas (réponse répétée ou
    double fusion après une clarification déjà appliquée)."""
    clean = (fragment or "").strip()
    source = (source_text or "").strip()
    if not clean:
        return source
    collapsed_source = re.sub(r"\s+", " ", source).lower()
    if re.sub(r"\s+", " ", clean).lower() in collapsed_source:
        return source
    base = re.sub(r"[.\s]+$", "", source)
    if not base:
        return f"{label}: {clean}".strip()
    return f"{base}. {label}: {clean}".strip()


_CUSTOMER_SENTENCE_RE = re.compile(
    r"(?:le\s+nom\s+du\s+client|nom\s+du\s+client|le\s+client|client)\s*(?:,|:\s*|-)?\s*"
    r"(?:c['’]est|est)?\s*[:\-]?\s*"
    r"([A-Za-zÀ-ÿ'’\-]+(?:\s+[A-Za-zÀ-ÿ'’\-]+){0,2})",
    re.IGNORECASE,
)


_GENERIC_CLIENT_WORDS = {
    "le", "la", "les", "client", "cliente", "lui", "elle", "même", "meme",
    "celui", "celle", "ce", "cet", "cette",
    "cash", "momo", "mobile", "money", "flooz", "tmoney",
    "espèce", "espèces", "espece", "especes", "liquide", "en", "au", "par",
}

_CUSTOMER_BUNDLED_PAYMENT_RE = re.compile(
    r"^([A-Za-zÀ-ÿ'’\-]+(?:\s+[A-Za-zÀ-ÿ'’\-]+){0,2})\s*,\s*(?:en|au|par)?\s*"
    r"(?:espèces?|cash|liquide|mobile money|momo|flooz|tmoney)\s*$",
    re.IGNORECASE,
)
_CUSTOMER_CEST_RE = re.compile(
    r"^(?:c['’]est|est)\s+([A-Za-zÀ-ÿ'’\-]+(?:\s+[A-Za-zÀ-ÿ'’\-]+){0,2})\s*\.?$",
    re.IGNORECASE,
)


_GARBAGE_CLIENT_SUBSTRINGS = (
    "sous-titrage",
    "sous-titre",
    "radio-canada",
    "société radio",
    "societe radio",
)


def _is_generic_client_answer(name: str) -> bool:
    """Pronom ou désignation générique (« lui », « le même client », « cash ») :
    jamais un nom de client inventé (sinon « Meme » devient un client).

    Rejette aussi les artefacts de transcription/caption trop longs ou
    caractéristiques (« Sous-titrage Société Radio-Canada » entendu en fond
    sonore) : mieux vaut redemander le nom que créer un client fantôme."""
    lowered = (name or "").lower().strip()
    if len(lowered) > 32:
        return True
    if any(fragment in lowered for fragment in _GARBAGE_CLIENT_SUBSTRINGS):
        return True
    words = re.findall(r"[A-Za-zÀ-ÿ'’\-]+", lowered)
    return not words or len(words) > 4 or all(word in _GENERIC_CLIENT_WORDS for word in words)


def _customer_name_from_answer(clean: str) -> str | None:
    """Nom seul (« Moussa »), phrase (« Le nom du client, c'est Moussa »),
    « c'est Moussa » ou nom groupé avec le paiement (« Kossi, en espèces »)."""
    text = (clean or "").strip().rstrip(".")
    if not text or re.search(r"\d", text):
        return None
    for pattern in (_CUSTOMER_BUNDLED_PAYMENT_RE, _CUSTOMER_CEST_RE):
        match = pattern.match(text)
        if match:
            name = match.group(1).strip(" .,!?:;")
            if name and not _is_generic_client_answer(name):
                return name
            return None
    if _NAME_ANSWER_RE.fullmatch(text):
        return None if _is_generic_client_answer(text) else text
    match = _CUSTOMER_SENTENCE_RE.search(text)
    if not match:
        return None
    name = match.group(1).strip(" .,!?:;")
    if (
        not name
        or _is_generic_client_answer(name)
        or _PAYMENT_OR_TYPE_WORDS_RE.search(name.lower())
    ):
        return None
    return name


def _payload_asks_customer(payload: PendingConfirmationPayload) -> bool:
    """Vrai si la clarification *effectivement posée* demande le client.

    Une seule question est posée à la fois : la première des opérations en
    clarification (ordre du payload). Viser « toute opération » confondait
    les réponses : sur une dictée multi-op dont la première question porte
    sur la nature d'un achat, « dépense » était fusionné comme nom de
    client (« pour le client Dépense ») au lieu de résoudre la nature.
    """

    for op in payload.operations:
        if op.needs_clarification and op.clarification_question:
            return "client" in op.clarification_question.lower()
    return False


def _rejected_customer_candidate(clean: str) -> str | None:
    """Nom tenté dans une réponse, rejeté par les gardes génériques (REG-H1).

    Réutilise les motifs de ``_customer_name_from_answer`` : si un candidat
    nom est détecté mais que ``_is_generic_client_answer`` le rejette
    (artefact de transcription « Sous-titrage Société Radio-Canada », pronom,
    « cash »…), on retourne ce candidat. L'appelant redemande alors le nom
    au lieu de fusionner la réponse verbatim (« Précision: … »), que la
    ré-extraction transformerait en client poubelle confirmable.
    """

    text = (clean or "").strip().rstrip(".")
    if not text or re.search(r"\d", text):
        return None
    candidates: list[str] = []
    for pattern in (_CUSTOMER_BUNDLED_PAYMENT_RE, _CUSTOMER_CEST_RE):
        match = pattern.match(text)
        if match:
            candidates.append(match.group(1))
    match = _CUSTOMER_SENTENCE_RE.search(text)
    if match:
        candidates.append(match.group(1))
    if _NAME_ANSWER_RE.fullmatch(text):
        candidates.append(text)
    for candidate in candidates:
        name = candidate.strip(" .,!?:;")
        if name and _is_generic_client_answer(name):
            return name
    return None


def _merge_clarification_answer(source_text: str, answer: str, payload: PendingConfirmationPayload) -> str:
    """Merge a short answer into the original message without losing its context.

    Une précision qui corrige explicitement un montant (« non, je voulais dire
    trente-cinq mille ») remplace l'ancienne valeur au lieu de la conserver :
    on retire les montants de la demande d'origine et on ajoute la précision.
    Si la correction est incertaine (aucun indice explicite), on conserve le
    comportement précédent, qui peut déclencher une demande de clarification
    plutôt que de choisir arbitrairement.\n    """
    asks_customer = _payload_asks_customer(payload)
    clean = answer.strip()
    if asks_customer and clean:
        customer_name = _customer_name_from_answer(clean)
        if customer_name:
            fragment = f"pour le client {customer_name}"
            bundled = _CUSTOMER_BUNDLED_PAYMENT_RE.match(clean.strip().rstrip("."))
            if bundled:
                # « Kossi, en espèces » : le paiement groupé fait partie de la
                # réponse, on le conserve au lieu de le perdre.
                tail = clean.strip().rstrip(".")[bundled.end(1):].strip(" ,")
                if tail:
                    fragment += f", {tail}"
            return _append_precision(source_text, fragment)

    lowered = clean.lower()
    is_correction = any(cue in lowered for cue in _CORRECTION_CUES) and _has_amount(clean)
    if is_correction:
        stripped = _strip_amounts(source_text)
        if stripped:
            return _append_precision(stripped, clean, label="Précision (remplace le montant)")
        return f"Précision (remplace le montant): {clean}".strip()

    return _append_precision(source_text, clean)


_CONSULTATION_START_RE = re.compile(
    r"^\s*(combien|pourquoi|quel|quelle|quels|quelles|comment|est-ce|peux-tu|"
    r"tu peux|fais|fais-moi|donne|donne-moi|montre|montre-moi|r[ée]sume|"
    r"analyse|analyser|conseil|situation|performance)\b",
    re.IGNORECASE,
)


# « Combien » au milieu d'une phrase (« J'ai combien en espèces… »,
# transcription vocale sans ponctuation) doit aussi ouvrir une consultation.
_CONSULTATION_ANYWHERE_RE = re.compile(
    r"\bcombien\b[^?.!]*\b(?:solde|argent|esp[èe]ces|caisse|mobile|momo|ventes?|"
    r"d[ée]penses?|bilan|stock|cr[ée]ances?|doivent|gagn[ée]s?|encaiss[ée]s?)\b"
    r"|\bmon solde\b|\bmes d[ée]penses\b|\bmes ventes\b",
    re.IGNORECASE,
)

# Mots courts seuls envoyés par les commerçants (« Bilan », « Journée »,
# « Solde ») : ce sont des demandes de consultation évidentes, pas des
# débuts d'opération. Sans ponctuation ni mot interrogatif, ils doivent
# quand même ouvrir une consultation.
# REG-M5 : variantes bilan jour/semaine/mois incluses (« Bilan du mois »,
# « Bilan de la semaine », « Bilan de ce mois »…).
_BARE_CONSULTATION_RE = re.compile(
    r"^\W*((?:mon\s+)?bilan(?:\s+(?:du\s+jours?|de\s+la\s+journ[ée]e|d['’]aujourd'hui|"
    r"de\s+la\s+semaine|de\s+cette\s+semaine|du\s+mois|de\s+ce\s+mois(?:-ci)?|"
    r"mensuelle?|hebdomadaire))?|journ[ée]e|mon\s+solde|solde)\W*$",
    re.IGNORECASE,
)


def _looks_like_consultation(text: str) -> bool:
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    if "?" in cleaned or bool(_CONSULTATION_START_RE.search(cleaned)):
        return True
    if _CONSULTATION_ANYWHERE_RE.search(cleaned):
        return True
    if _BARE_CONSULTATION_RE.match(cleaned):
        return True
    # Une demande de conseil ou d'analyse peut être formulée sans point
    # d'interrogation (« conseille-moi pour cette semaine »).
    # Volontairement pas les intents QUERY_* : le classifieur renvoie
    # QUERY_EXPENSES pour un brouillon sans montant (« J'ai payé le
    # transport. »), qui doit rester sur le parcours d'extraction pour
    # déclencher la clarification du montant, pas une consultation.
    return classify_intent(cleaned).intent in {
        AssistantIntent.ASK_ADVICE,
        AssistantIntent.ANALYZE_PERFORMANCE,
        AssistantIntent.ASK_EXPLANATION,
        AssistantIntent.COMPARE_PERIODS,
    }


_CONSULTATION_INTENTS = {
    AssistantIntent.ASK_ADVICE,
    AssistantIntent.ANALYZE_PERFORMANCE,
    AssistantIntent.ASK_EXPLANATION,
    AssistantIntent.COMPARE_PERIODS,
}


def _consultation_answer(
    db: Session, *, business_id: str, text: str, locale: str
) -> str | None:
    """Réponse déterministe partagée par tous les canaux.

    L'analyse métier (``business_advisor``) répond d'abord aux sujets de
    conseil (santé du commerce, produits, tendances, créances, stock,
    qualité des données). Les consultations factuelles (ventes, dépenses,
    solde) restent servies par ``assistant_insights``. Aucun LLM n'est requis.

    Une demande de conseil sans sujet précis reçoit la vue d'ensemble plutôt
    qu'une clarification, afin de ne jamais la confondre avec une opération.
    """
    advisor_answer = None
    try:
        advisor_answer = answer_business_intelligence(
            db, business_id=business_id, text=text
        )
    except Exception:  # pragma: no cover - chemin de dégradation défensif
        logger.exception(
            "Analyse métier indisponible ; repli sur la réponse factuelle."
        )
    if advisor_answer:
        return advisor_answer

    factual_answer = answer_business_question(
        db, business_id=business_id, text=text, locale=locale
    )
    if factual_answer:
        return factual_answer

    if classify_intent(text).intent in _CONSULTATION_INTENTS:
        try:
            return answer_business_intelligence(
                db, business_id=business_id, text="Comment va mon commerce ?"
            )
        except Exception:  # pragma: no cover - chemin de dégradation défensif
            logger.exception("Vue d'ensemble indisponible.")
    return None


def _short_answer_token(text: str) -> str:
    """Mot unique normalisé (« Oui ! », « 1. ») pour les réponses d'aperçu."""
    return (text or "").strip().lower().strip(" \t\r\n!.,?;:")


def _is_confirmation(text: str) -> bool:
    # « yes » est ajouté pour que l'anglais de base puisse confirmer un aperçu
    # existant sans traduire implicitement une opération. « thanks » n'est
    # jamais une confirmation.
    return _short_answer_token(text) in {"1", "confirmer", "confirm", "oui", "ok", "yes"}


def _is_correction(text: str) -> bool:
    return _short_answer_token(text) in {"2", "modifier", "modifie", "modify"}


# REG-M1 : prompts de modification du flux générique au-delà du seul
# « modifier »/« 2 » : « corriger », « change le client », « corriger le
# client »… ouvrent le même état de correction. La réponse suivante peut
# alors être un nom nu (« Stéphane »), traité dans ``_handle_correction``.
_MODIFIER_CLIENT_PROMPT_RE = re.compile(
    r"^(?:change|changer|modifie|modifier|corrige|corriger)\s+(?:le\s+)?client\b",
)


def _is_modifier_prompt(text: str) -> bool:
    if _is_correction(text):
        return True
    token = _short_answer_token(text)
    if token in {"corriger", "corrige", "correct"}:
        return True
    return bool(_MODIFIER_CLIENT_PROMPT_RE.match(token))


def _is_cancellation(text: str) -> bool:
    return (
        _is_pending_cancellation_rejection(text)
        or _is_cancel_last_request(text)
    )


def _is_pending_cancellation_rejection(text: str) -> bool:
    return _short_answer_token(text) in {
        "3",
        "annuler",
        "annule",
        "cancel",
        "non",
        "no",
    }


CANCELLATION_PENDING_KIND = "transaction_cancellation"
_CANCEL_LAST_RE = re.compile(
    r"\b(?:annuler|annule|cancel)\s+(?:"
    r"(?:la\s+)?(?:derni[eè]re|derniere)\s+"
    r"(?:op[eé]ration|operation|transaction|d[eé]pense|vente|retrait)"
    r"|ce\s+que\s+je\s+viens\s+de\s+dire"
    r"|ce\s+que\s+j'?ai\s+dit"
    r"|mon\s+dernier\s+message"
    r"|ma\s+derni[eè]re\s+phrase"
    r")\b",
    re.IGNORECASE,
)
_CONFIRMED_CANCELLABLE_TYPES = {
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.INTERNAL_TRANSFER,
    TransactionType.OWNER_CONTRIBUTION,
}


def _is_cancel_last_request(text: str) -> bool:
    return bool(_CANCEL_LAST_RE.search(text or ""))


def _transaction_label(tx: Transaction) -> str:
    labels = {
        TransactionType.EXPENSE: "une dépense",
        TransactionType.STOCK_PURCHASE: "un achat de stock",
        TransactionType.SUPPLIER_PAYMENT: "un paiement fournisseur",
        TransactionType.PERSONAL_WITHDRAWAL: "un retrait personnel",
        TransactionType.CASH_SALE: "une vente en espèces",
        TransactionType.MOBILE_MONEY_SALE: "une vente Mobile Money",
        TransactionType.INTERNAL_TRANSFER: "un transfert interne",
        TransactionType.OWNER_CONTRIBUTION: "un apport",
    }
    return labels.get(TransactionType(tx.type), "une opération")


async def _start_cancellation_confirmation(
    db: Session, provider: MessagingProvider, conversation: Conversation, wa_id: str, text: str
) -> tuple[list[Message], ConversationState]:
    active = get_active_pending_confirmation(db, conversation.id)
    if active is not None:
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "Une opération est déjà en attente. Répondez 1 pour confirmer, 2 pour modifier ou 3 pour annuler.",
        )
        return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION

    tx = db.execute(
        select(Transaction)
        .where(
            Transaction.business_id == conversation.business_id,
            Transaction.status == TransactionStatus.CONFIRMED,
            Transaction.sale_id.is_(None),
            Transaction.related_receivable_id.is_(None),
            Transaction.type.in_(list(_CONFIRMED_CANCELLABLE_TYPES)),
        )
        .order_by(Transaction.occurred_at.desc(), Transaction.created_at.desc())
    ).scalars().first()
    if tx is None:
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "Je ne trouve aucune opération confirmée récente à annuler. "
            "Les ventes et remboursements liés à une créance doivent être annulés via leur flux dédié.",
        )
        return [msg], ConversationState.IDLE

    now = datetime.now(timezone.utc)
    prompt = (
        f"Veux-tu annuler {_transaction_label(tx)} de {int(tx.amount):,} FCFA".replace(",", " ")
        + (f" ({tx.description})" if tx.description else "")
        + " ?\n\nRépondez 1 pour confirmer ou 3 pour annuler. "
        "L'opération restera dans l'historique avec le statut « annulée »."
    )
    pending = PendingConfirmation(
        business_id=conversation.business_id,
        conversation_id=conversation.id,
        kind=CANCELLATION_PENDING_KIND,
        status=PendingConfirmationStatus.PENDING,
        payload=json.dumps({"transaction_id": tx.id}, ensure_ascii=False),
        confirmation_prompt=prompt,
        expires_at=now + timedelta(minutes=get_settings().confirmation_expiry_minutes),
    )
    db.add(pending)
    db.flush()
    msg = await _reply_with_buttons(
        db, provider, conversation, wa_id, body=prompt, buttons=build_cancellation_buttons(pending.id)
    )
    return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION


async def _handle_cancellation_confirmation(
    db: Session, provider: MessagingProvider, conversation: Conversation, wa_id: str, text: str, pending
) -> tuple[list[Message], ConversationState]:
    wants_confirm_cancellation = _is_confirmation(text) or _is_cancel_last_request(text)
    wants_reject_cancellation = _is_pending_cancellation_rejection(text)
    if wants_reject_cancellation and not wants_confirm_cancellation:
        result = cancel_pending(db, pending=pending)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state
    if not wants_confirm_cancellation:
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "Répondez 1 pour confirmer l'annulation ou 3 pour laisser l'opération en place.",
        )
        return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION

    # Verrou du pending d'annulation avant lecture du payload et écriture du
    # reversal : une confirmation répétée/concurrente est sérialisée dessus
    # (le reversal lui-même reste idempotent côté transaction_service).
    pending = lock_instance(db, pending)
    try:
        payload = json.loads(pending.payload or "{}")
        transaction_id = payload.get("transaction_id")
    except (TypeError, ValueError):
        transaction_id = None
    tx = db.get(Transaction, transaction_id) if transaction_id else None
    if tx is None or tx.business_id != conversation.business_id:
        pending.status = PendingConfirmationStatus.CANCELLED
        pending.resolved_at = datetime.now(timezone.utc)
        db.flush()
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "Cette opération est introuvable ou a déjà changé. Rien n'a été modifié.",
        )
        return [msg], ConversationState.IDLE

    business = db.get(Business, conversation.business_id)
    actor = db.get(User, business.owner_user_id) if business else None
    try:
        cancel_transaction(
            db,
            transaction=tx,
            payload=TransactionCancellation(reason="Annulation confirmée via WhatsApp"),
            actor=actor,
        )
    except TransactionServiceError as exc:
        msg = await _reply(db, provider, conversation, wa_id, exc.message)
        return [msg], ConversationState.IDLE

    pending.status = PendingConfirmationStatus.CONFIRMED
    pending.resolved_at = datetime.now(timezone.utc)
    db.flush()
    msg = await _reply(
        db,
        provider,
        conversation,
        wa_id,
        "C'est annulé ✅ L'opération reste dans l'historique et les soldes ont été recalculés.",
    )
    return [msg], ConversationState.IDLE


async def _handle_awaiting_confirmation(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    locale: str = "fr",
) -> tuple[list[Message], ConversationState]:
    pending = get_active_pending_confirmation(db, conversation.id)
    if pending is None:
        msg = await _reply(db, provider, conversation, wa_id, CONFIRMATION_NO_PENDING)
        return [msg], ConversationState.IDLE

    if pending.kind == CANCELLATION_PENDING_KIND:
        return await _handle_cancellation_confirmation(
            db, provider, conversation, wa_id, text, pending
        )

    if _is_confirmation(text):
        result = confirm_pending(db, pending=pending)
        body = _with_post_confirmation_suggestion(
            db, pending.business_id, result.message, result.transactions
        )
        msg = await _reply(db, provider, conversation, wa_id, body)
        return [msg], result.new_state

    if _is_modifier_prompt(text):
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "D'accord. Dis-moi ce qu'il faut modifier (ex: \"montant 3000\", \"catégorie transport\", \"type dépense\", \"moyen cash\", ou le nom du client).",
        )
        return [msg], ConversationState.AWAITING_TRANSACTION_CORRECTION

    if _is_cancellation(text):
        result = cancel_pending(db, pending=pending)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state

    # Correction naturelle pendant une confirmation : le commerçant peut dire
    # « en fait, c'était 20 000 » sans passer par le mot « modifier ».
    _correction_markers = (
        "en fait",
        "je voulais dire",
        "c'était",
        "c etait",
        "corrige",
        "rectifie",
        "non,",
        "non ",
    )
    _lower = (text or "").strip().lower()
    if any(marker in _lower for marker in _correction_markers):
        return await _handle_correction(db, provider, conversation, wa_id, text)

    # Après une première correction, l'état revient en confirmation : les
    # mots-clés de correction (« montant 3000 », « catégorie transport »)
    # doivent continuer à être reconnus sans repasser par « modifier ».
    _correction_keywords = ("montant", "catégorie", "categorie", "type ", "moyen ", "prix ")
    if any(keyword in _lower for keyword in _correction_keywords) or _lower.startswith("client "):
        return await _handle_correction(db, provider, conversation, wa_id, text)

    # REG-M3 : une consultation pendant un aperçu complet ne détruit plus
    # l'aperçu. On répond aux chiffres, on conserve le pending intact et on
    # le rappelle : l'utilisateur peut confirmer l'opération juste après.
    if _looks_like_consultation(text):
        answer = _consultation_answer(
            db, business_id=conversation.business_id, text=text, locale=locale
        )
        reminder = (
            "Ton aperçu est toujours en attente : réponds 1 pour confirmer, "
            "2 pour modifier ou 3 pour annuler."
        )
        body = f"{answer}\n\n{reminder}" if answer else reminder
        msg = await _reply(db, provider, conversation, wa_id, body)
        return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION

    # If the user sent a new financial-looking message while a confirmation is pending,
    # do not create a parallel pending operation silently. Ask them to resolve current first.
    looks_like_new_operation = bool(re.search(r"\d", text)) and bool(
        re.search(r"\b(vente|vendu|depense|dépense|payer|payé|achat|stock|fournisseur|rembourse|credit|crédit|transfert|retrait|solde|fcfa|f)\b", text.lower())
    )
    if looks_like_new_operation:
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "J'ai déjà une opération en attente de confirmation. Réponds d'abord par 1 (confirmer), 2 (modifier) ou 3 (annuler), puis envoie la nouvelle opération.",
        )
        return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION

    msg = await _reply(
        db,
        provider,
        conversation,
        wa_id,
        "Je n'ai pas compris ta réponse. Réponds avec 1 pour confirmer, 2 pour modifier, ou 3 pour annuler.",
    )
    return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION


def _bare_customer_correction_text(pending: PendingConfirmation, text: str) -> str | None:
    """REG-M1 : traduit un nom nu en correction « client … » explicite.

    Après un prompt de modification (« modifier », « change le client »…),
    « Stéphane » seul doit valoir comme correction du client sur le chemin
    générique, à parité avec le flux vente. Confirmation_service (hors
    périmètre) ne comprend que « client <nom> » : la traduction se fait ici,
    dans message_processor, et seulement si l'opération ciblée est une
    vente à crédit ou un remboursement — les types qui portent un client.
    Cible : première opération crédit/remboursement sans client, sinon la
    première (remplacement après « change le client »)."""

    clean = (text or "").strip()
    if not clean or re.search(r"\d", clean) or _is_modifier_prompt(clean):
        return None
    stripped = clean.rstrip(".")
    if not (_NAME_ANSWER_RE.fullmatch(stripped) or _CUSTOMER_CEST_RE.match(stripped)):
        return None
    name = _customer_name_from_answer(stripped)
    if not name or name.lower().startswith(("change", "modifier", "corriger", "corrige")):
        return None
    try:
        payload = load_payload(pending)
    except Exception:  # pragma: no cover - payload illisible : pas de traduction
        return None
    candidates = [
        (index + 1, op)
        for index, op in enumerate(payload.operations)
        if getattr(op.transaction_type, "value", str(op.transaction_type))
        in {"credit_sale", "customer_repayment"}
    ]
    if not candidates:
        return None
    index, _op = next(
        ((i, o) for i, o in candidates if not (o.customer_name or "").strip()),
        candidates[0],
    )
    return f"opération {index} client {name}" if index > 1 else f"client {name}"


async def _handle_correction(
    db: Session, provider: MessagingProvider, conversation: Conversation, wa_id: str, text: str
) -> tuple[list[Message], ConversationState]:
    pending = get_active_pending_confirmation(db, conversation.id)
    if pending is None:
        msg = await _reply(db, provider, conversation, wa_id, CONFIRMATION_NO_PENDING)
        return [msg], ConversationState.IDLE

    if _is_cancellation(text):
        result = cancel_pending(db, pending=pending)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state

    if _is_confirmation(text):
        result = confirm_pending(db, pending=pending)
        body = _with_post_confirmation_suggestion(
            db, pending.business_id, result.message, result.transactions
        )
        msg = await _reply(db, provider, conversation, wa_id, body)
        return [msg], result.new_state

    # REG-M1 : un nouveau prompt (« change le client ») reçu en état de
    # correction redemande simplement quoi modifier, sans perdre l'aperçu.
    if _is_modifier_prompt(text):
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "D'accord. Dis-moi ce qu'il faut modifier (ex: \"montant 3000\", \"catégorie transport\", \"type dépense\", \"moyen cash\", ou le nom du client).",
        )
        return [msg], ConversationState.AWAITING_TRANSACTION_CORRECTION

    # REG-M1 : nom nu (« Stéphane ») après le prompt de modification →
    # correction client explicite pour apply_correction (inchangé).
    correction_text = _bare_customer_correction_text(pending, text) or text
    result = apply_correction(db, pending=pending, text=correction_text)
    msg = await _reply(db, provider, conversation, wa_id, result.message)
    return [msg], result.new_state


def _last_inbound_text(
    db: Session, *, conversation: Conversation, current: Message
) -> str | None:
    """Texte du message entrant précédent, pour prolonger une clarification.

    Une demande de précision sans opération extraite ne crée aucun
    ``PendingConfirmation``. Le texte d'origine doit donc être relu dans
    l'historique de la conversation pour que la réponse suivante soit fusionnée
    avec lui au lieu de repartir de zéro.
    """
    previous = db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.INBOUND,
            Message.id != current.id,
        )
        .order_by(Message.created_at.desc())
    ).scalars().first()
    if previous is None:
        return None
    value = (previous.transcription_text or previous.body_text or "").strip()
    return value or None


def _clarification_retry_message(pending: PendingConfirmation | None) -> str:
    """Question de relance quand la réponse reçue n'est pas exploitable.

    Le texte peut être vide, « ... » ou uniquement de la ponctuation après une
    transcription vocale. On ne le fusionne pas dans la description : on
    redemande l'information en gardant l'aperçu intact.
    """

    if pending is not None:
        try:
            payload = load_payload(pending)
            for op in payload.operations:
                question = (op.clarification_question or "").lower()
                if "cash" in question and "mobile" in question:
                    return "Je n'ai pas bien entendu. Répondez « cash » ou « mobile money »."
                if "client" in question:
                    return "Je n'ai pas bien entendu. Quel est le nom du client ?"
                if "montant" in question:
                    return "Je n'ai pas bien entendu. Quel est le montant exact en FCFA ?"
                if "compte" in question or "transfert" in question:
                    return (
                        "Je n'ai pas bien entendu. Précisez le transfert : "
                        "de quel compte vers quel compte (cash ou mobile money) ?"
                    )
        except Exception:  # pragma: no cover - payload illisible : message générique
            pass
    return "Je n'ai pas bien entendu ta réponse. Peux-tu répéter ?"


# REG-M2 : nombre maximal de réessais de clarification par clarification en
# attente. Le compteur est stocké dans le payload existant
# (``related_note`` de la première opération, champ déjà prévu au schéma) :
# aucun nouveau champ, aucun changement de contrat API. Le 4e échec
# (``rounds + 1 > MAX``) annule la clarification au lieu de reboucler.
MAX_CLARIFICATION_ROUNDS = 3
_CLARIFICATION_ROUNDS_RE = re.compile(r"clarification_rounds=(\d+)")
CLARIFICATION_EXHAUSTED_MESSAGE = (
    "J'abandonne cette opération : je n'ai pas pu obtenir les précisions "
    "nécessaires après plusieurs tentatives. Rien n'a été enregistré. "
    "Renvoie-moi l'opération quand tu veux, en une seule fois si possible."
)


def _clarification_rounds(pending: PendingConfirmation | None) -> int:
    """Rounds de clarification déjà échoués, lus dans le payload du pending."""

    if pending is None:
        return 0
    try:
        payload = load_payload(pending)
    except Exception:  # pragma: no cover - payload illisible : compteur à zéro
        return 0
    for op in payload.operations:
        match = _CLARIFICATION_ROUNDS_RE.search(op.related_note or "")
        if match:
            return int(match.group(1))
    return 0


def _set_clarification_rounds(db: Session, pending: PendingConfirmation, rounds: int) -> None:
    """Persiste le compteur de rounds sur la première opération du payload."""

    try:
        payload = load_payload(pending)
    except Exception:  # pragma: no cover - payload illisible : rien à stocker
        return
    if not payload.operations:
        return
    first = payload.operations[0]
    note = _CLARIFICATION_ROUNDS_RE.sub("", first.related_note or "").strip(" ;")
    marker = f"clarification_rounds={rounds}"
    first.related_note = f"{note}; {marker}" if note else marker
    save_payload(pending, payload)
    db.flush()


def _no_pending_clarification_token_streak(
    db: Session, conversation: Conversation
) -> int:
    """MEDIUM-3 #3 : compteur sans pending, lu dans l'historique persistant.

    Sans ``PendingConfirmation`` (clarification sans opération extraite),
    aucun champ du payload ne peut porter le compteur REG-M2. Les messages
    entrants déjà persistés font foi : on compte la série consécutive de
    réponses-jetons (« 1 », « modifier »…) en tête de l'historique entrant.
    Aucun stockage nouveau, aucun schéma modifié. Les réponses textuelles
    qui fusionnent puis échouent restent hors de ce comptage (voir rapport).
    """

    rows = (
        db.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation.id,
                Message.direction == MessageDirection.INBOUND,
            )
            .order_by(Message.created_at.desc())
            .limit(MAX_CLARIFICATION_ROUNDS + 2)
        )
        .scalars()
        .all()
    )
    streak = 0
    for row in rows:
        token_text = row.transcription_text or row.body_text or ""
        if (
            _is_confirmation(token_text)
            or _is_correction(token_text)
            or _is_modifier_prompt(token_text)
        ):
            streak += 1
        else:
            break
    return streak


def _extraction_still_needs_clarification(extraction) -> bool:
    """Vrai si le résultat d'extraction rouvrirait une clarification."""

    if getattr(extraction, "needs_clarification", False):
        return True
    operations = getattr(extraction, "operations", None) or []
    return bool(operations) and _missing_information_question(operations) is not None


async def _handle_clarification(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    inbound: Message,
    locale: str = "fr",
    source_text: str | None = None,
) -> tuple[list[Message], ConversationState]:
    pending = get_active_pending_confirmation(db, conversation.id)
    # Une clarification peut exister sans pending (aucune opération extraite) :
    # `source_text` porte alors le message d'origine relu dans l'historique.
    if pending is not None or source_text:
        if _is_cancellation(text):
            if pending is not None:
                result = cancel_pending(db, pending=pending)
                msg = await _reply(db, provider, conversation, wa_id, result.message)
                return [msg], result.new_state
            msg = await _reply(
                db,
                provider,
                conversation,
                wa_id,
                "D'accord, j'abandonne cette opération. Rien n'a été enregistré.",
            )
            return [msg], ConversationState.IDLE
        # MEDIUM-3 #1 : « 1 » / « modifier » répétés en clarification comptent
        # dans le plafond REG-M2 comme les autres rounds échoués, au lieu de
        # reboucler. Contrepartie sans pending (#3) : historique persistant.
        is_confirmation_token = _is_confirmation(text)
        is_correction_token = _is_correction(text)
        if is_confirmation_token or is_correction_token:
            if pending is not None:
                rounds = _clarification_rounds(pending)
                if rounds + 1 > MAX_CLARIFICATION_ROUNDS:
                    cancel_pending(db, pending=pending)
                    msg = await _reply(
                        db, provider, conversation, wa_id, CLARIFICATION_EXHAUSTED_MESSAGE
                    )
                    return [msg], ConversationState.IDLE
                _set_clarification_rounds(db, pending, rounds + 1)
            elif _no_pending_clarification_token_streak(db, conversation) > MAX_CLARIFICATION_ROUNDS:
                msg = await _reply(
                    db, provider, conversation, wa_id, CLARIFICATION_EXHAUSTED_MESSAGE
                )
                return [msg], ConversationState.IDLE
            msg = await _reply(
                db,
                provider,
                conversation,
                wa_id,
                "Je ne peux pas confirmer tant que les informations manquantes ne sont pas précisées."
                if is_confirmation_token
                else "Précise simplement l'information manquante (par exemple: cash, mobile money, nom du client).",
            )
            return [msg], ConversationState.AWAITING_CLARIFICATION

    # Une transcription vide ou réduite à « ... » n'est pas une réponse : la
    # fusionner polluait la description (« Précision: ... ») et relançait la
    # même question à l'infini.
    if not _MEANINGFUL_TEXT_RE.search(text or ""):
        if pending is not None:
            # REG-M2 : une transcription vide compte comme un round
            # échoué ; au-delà du plafond, on annule au lieu de redemander
            # indéfiniment la même question.
            rounds = _clarification_rounds(pending)
            if rounds + 1 > MAX_CLARIFICATION_ROUNDS:
                cancel_pending(db, pending=pending)
                msg = await _reply(
                    db, provider, conversation, wa_id, CLARIFICATION_EXHAUSTED_MESSAGE
                )
                return [msg], ConversationState.IDLE
            _set_clarification_rounds(db, pending, rounds + 1)
            msg = await _reply(
                db, provider, conversation, wa_id, _clarification_retry_message(pending)
            )
            return [msg], ConversationState.AWAITING_CLARIFICATION
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            "Je n'ai pas bien entendu ta réponse. Peux-tu répéter ?",
        )
        return [msg], ConversationState.IDLE

    settings = get_settings()
    extractor = get_transaction_extractor(settings.default_timezone)

    # Une question de consultation pendant une clarification ne répond pas à la
    # question posée : on abandonne l'opération en attente et on répond aux
    # chiffres, au lieu de fusionner la question dans la description.
    if pending is not None and _looks_like_consultation(text):
        cancel_pending(db, pending=pending)
        answer = answer_business_question(
            db,
            business_id=conversation.business_id,
            text=text,
            locale=locale,
        )
        body = answer or (
            "J'ai annulé l'opération en attente. Reprécise-la si tu veux "
            "l'enregistrer."
        )
        msg = await _reply(db, provider, conversation, wa_id, body)
        return [msg], ConversationState.IDLE

    merged_text = text
    if pending is not None:
        clarification_rounds = _clarification_rounds(pending)
        # Une nouvelle opération complète abandonne la clarification précédente
        # au lieu d'être fusionnée avec elle (ce qui produisait des montants ambigus).
        # REG-H2 (announce-only) : l'abandon des opérations en attente est
        # annoncé explicitement avec leur nombre avant la bascule, au lieu
        # d'une perte silencieuse. La mise en file des anciennes opérations
        # reste hors périmètre de ce lot.
        if looks_like_new_transaction(text):
            try:
                abandoned_count = len(load_payload(pending).operations)
            except Exception:  # pragma: no cover - payload illisible : annonce sans nombre
                abandoned_count = 0
            cancel_pending(db, pending=pending)
            if abandoned_count:
                announcement = (
                    f"Attention : tu m'envoies une nouvelle opération, j'abandonne "
                    f"les {abandoned_count} opération(s) en attente de précision. "
                    "Rien n'a été enregistré pour elles."
                )
            else:
                announcement = (
                    "Attention : tu m'envoies une nouvelle opération, j'abandonne "
                    "l'opération en attente de précision. Rien n'a été enregistré pour elle."
                )
            announcement_msg = await _reply(db, provider, conversation, wa_id, announcement)
            new_extraction = extractor.extract(text)
            result_messages, result_state = await _handle_extraction_result(
                db, provider, conversation, wa_id, new_extraction, inbound
            )
            return [announcement_msg, *result_messages], result_state
        else:
            payload = None
            try:
                payload = load_payload(pending)
            except Exception:  # pragma: no cover - payload illisible : repli texte seul
                payload = None
            # REG-H1 : la question porte sur le client et le nom détecté dans
            # la réponse est rejeté comme garbage. On redemande le nom sans
            # fusionner la réponse verbatim (la ré-extraction en ferait un
            # client poubelle confirmable), pending conservé intact.
            if (
                payload is not None
                and _payload_asks_customer(payload)
                and _rejected_customer_candidate(text) is not None
            ):
                if clarification_rounds + 1 > MAX_CLARIFICATION_ROUNDS:
                    cancel_pending(db, pending=pending)
                    msg = await _reply(
                        db, provider, conversation, wa_id, CLARIFICATION_EXHAUSTED_MESSAGE
                    )
                    return [msg], ConversationState.IDLE
                _set_clarification_rounds(db, pending, clarification_rounds + 1)
                msg = await _reply(
                    db,
                    provider,
                    conversation,
                    wa_id,
                    _clarification_retry_message(pending),
                )
                return [msg], ConversationState.AWAITING_CLARIFICATION
            if payload is not None:
                merged_text = _merge_clarification_answer(
                    payload.source_text or "", text, payload
                )
            else:  # pragma: no cover - payload illisible : comportement précédent
                merged_text = text
            cancel_pending(db, pending=pending)
            extraction = extractor.extract(merged_text)
            # REG-M2 : si cette réponse ne résout toujours pas la
            # clarification et que le plafond de rounds est atteint, on
            # annule au lieu de créer un nouveau pending et de reboucler.
            if clarification_rounds + 1 > MAX_CLARIFICATION_ROUNDS and (
                _extraction_still_needs_clarification(extraction)
            ):
                msg = await _reply(
                    db, provider, conversation, wa_id, CLARIFICATION_EXHAUSTED_MESSAGE
                )
                return [msg], ConversationState.IDLE
            result_messages, result_state = await _handle_extraction_result(
                db, provider, conversation, wa_id, extraction, inbound
            )
            if result_state == ConversationState.AWAITING_CLARIFICATION:
                # Reporter le compteur sur le nouveau pending créé par la
                # ré-extraction (s'il existe) pour borner la chaîne entière.
                new_pending = get_active_pending_confirmation(db, conversation.id)
                if new_pending is not None:
                    _set_clarification_rounds(
                        db, new_pending, clarification_rounds + 1
                    )
            return result_messages, result_state
    elif source_text:
        merged_text = _append_precision(source_text, text.strip())

    extraction = extractor.extract(merged_text)
    return await _handle_extraction_result(db, provider, conversation, wa_id, extraction, inbound)


_REPEAT_RE = re.compile(
    r"\b(?:la\s+m[eê]me\s+chose|m[eê]me\s+chose|pareil|encore\s+une\s+fois|"
    r"m[eê]me\s+op[eé]ration|r[eé]p[eè]te(?:[- ]?la)?)\b",
    re.IGNORECASE,
)


async def _handle_repeat_last_operation(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
):
    """« La même chose » : duplique la dernière opération confirmée en aperçu.

    La source est la dernière transaction confirmée du commerce (backend,
    jamais inventée) ; un montant présent dans le message remplace celui
    d'origine. Retourne None sans historique exploitable."""
    from sqlalchemy import select

    from app.models.enums import TransactionStatus, TransactionType
    from app.models.finance import Customer, Transaction
    from app.models.merchant import FinancialAccount
    from app.schemas.transaction import (
        PendingConfirmationPayload,
        TransactionOperationDraft,
    )

    business_id = conversation.business_id
    last = db.execute(
        select(Transaction)
        .where(
            Transaction.business_id == business_id,
            Transaction.status == TransactionStatus.CONFIRMED,
            Transaction.reversal_of_id.is_(None),
            Transaction.type.notin_(
                [
                    TransactionType.CASH_BALANCE_DECLARATION,
                    TransactionType.MOBILE_MONEY_BALANCE_DECLARATION,
                ]
            ),
        )
        .order_by(Transaction.occurred_at.desc(), Transaction.created_at.desc())
        .limit(1)
    ).scalars().first()
    if last is None:
        return None

    amount = int(last.amount)
    amounts = _extract_amounts(text)
    if len(amounts) == 1:
        amount = amounts[0].amount

    customer_name = None
    if last.customer_id:
        customer = db.get(Customer, last.customer_id)
        customer_name = customer.name if customer is not None else None

    source_account = destination_account = None
    payment_method = last.payment_method
    if last.type == TransactionType.INTERNAL_TRANSFER:
        payment_method = PaymentMethod.UNKNOWN
        src = db.get(FinancialAccount, last.account_id) if last.account_id else None
        dst = (
            db.get(FinancialAccount, last.counter_account_id)
            if last.counter_account_id
            else None
        )
        source_account = src.account_type if src is not None else None
        destination_account = dst.account_type if dst is not None else None

    draft = TransactionOperationDraft(
        operation_index=1,
        transaction_type=last.type,
        amount=amount,
        currency=last.currency or "XOF",
        category=last.category,
        payment_method=payment_method,
        description=(
            f"Répétition : {last.description}"
            if last.description
            else "Répétition de la dernière opération"
        ),
        occurred_at=datetime.now(timezone.utc),
        customer_name=customer_name,
        source_account=source_account,
        destination_account=destination_account,
    )
    payload = PendingConfirmationPayload(
        source_message_id=None,
        source_text=text,
        operations=[draft],
        created_from="extraction",
    )
    pending = create_pending_confirmation(
        db,
        business_id=business_id,
        conversation_id=conversation.id,
        payload=payload,
    )
    db.commit()
    msg = await _reply(
        db, provider, conversation, wa_id, pending.confirmation_prompt or ""
    )
    return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION


async def _handle_new_sale_attempt(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    inbound: Message,
    sale_extraction_provider: SaleExtractionProvider | None,
    user: User | None = None,
    channel: str | None = None,
    correlation_id: str | None = None,
) -> tuple[list[Message], ConversationState] | None:
    """Try the conversational sale draft. Returns None when this is not a sale."""

    if sale_extraction_provider is None or not looks_like_sale_description(text):
        return None
    # Plusieurs opérations dans un même message : le chemin déterministe les
    # prévisualise toutes ensemble plutôt que d'en perdre une silencieusement.
    # Le brouillon de vente ne doit jamais capter un message qui contient aussi
    # une dépense, un remboursement ou un transfert. Une simple précision de
    # paiement (« payé 36 000 en cash ») reste, elle, dans le brouillon.
    _deterministic_preview = get_transaction_extractor(
        get_settings().default_timezone
    ).extract(text)
    if len(_deterministic_preview.operations) > 1:
        return None
    # (Les erreurs d'ambiguïté déterministes restent gérées par les questions
    # du brouillon de vente : price_basis, paiement, client…)
    # Filet supplémentaire : une opération non-vente détectée par les règles
    # (achat, crédit tiers, remboursement...) ne doit jamais être absorbée
    # par le brouillon de vente, qui ne prévisualiserait qu'une partie du message.
    _preview_types = {
        getattr(op.transaction_type, "value", str(op.transaction_type))
        for op in _deterministic_preview.operations
    }
    if _preview_types and not _preview_types.issubset(
        {"cash_sale", "mobile_money_sale", "credit_sale"}
    ):
        return None
    # Message mixte incomplet (vente + dépense/achat du commerçant sans
    # montant) : l'extraction générique est en clarification et ne renvoie pas
    # d'opérations exploitables. Le brouillon de vente ne doit pas capter le
    # message au prix de perdre les autres opérations ni de réinterpréter une
    # dépense comme un paiement client — le chemin générique clarifiera.
    if (
        _deterministic_preview.needs_clarification
        and len(_deterministic_preview.operations) <= 1
        and _MERCHANT_SPENDING_RE.search(normalize_text(text))
    ):
        return None
    if has_negative_amount(text):
        msg = await _reply(db, provider, conversation, wa_id, INVALID_AMOUNT_MESSAGE)
        return [msg], ConversationState.IDLE

    try:
        with _bound_ai_call(
            db,
            feature="extract_sale",
            call_type="llm",
            merchant_id=conversation.business_id,
            user_id=user.id if user else None,
            channel=channel or conversation.channel,
            correlation_id=correlation_id,
            source_message_id=inbound.id,
        ):
            extraction = await sale_extraction_provider.extract_sale(
                text, now=datetime.now(timezone.utc)
            )
    except SaleExtractionUnavailable:
        logger.warning("Sale extraction provider unavailable")
        msg = await _reply(db, provider, conversation, wa_id, SALE_AI_UNAVAILABLE_MESSAGE)
        return [msg], ConversationState.IDLE
    except SaleExtractionInvalidResponse:
        logger.warning("Sale extraction provider returned an invalid payload")
        msg = await _reply(db, provider, conversation, wa_id, SALE_AI_INVALID_MESSAGE)
        return [msg], ConversationState.IDLE
    except SaleExtractionError:
        logger.warning("Sale extraction failed")
        msg = await _reply(db, provider, conversation, wa_id, SALE_AI_UNAVAILABLE_MESSAGE)
        return [msg], ConversationState.IDLE

    if not extraction.is_sale or not extraction.lines:
        return None

    # La lecture du règlement est décidée côté backend, pas par le modèle :
    # « vendu un sac à 30 000 en cash » est une vente soldée, pas un crédit.
    # Idem pour le prix unitaire explicite (« l'unité est à 4000 »).
    extraction = apply_unit_price_semantics(text, extraction)
    extraction = apply_payment_semantics(text, extraction)
    # REG-C1 (garde minimale) : « 1m » / « 1,5 million » sur la voie vente
    # sont marqués ambigus (clarification) plutôt que lus 1 / 15 FCFA.
    extraction = apply_ambiguous_amount_guard(text, extraction)
    # Dates explicites seulement, décidées côté backend (jamais inventées) ;
    # un marqueur explicite dans le texte prime sur la date du modèle.
    # Champs manquants/ambiguïtés recalculés ici, pas lus du modèle.
    _tx_date, _due_date = explicit_dates_from_text(
        text, datetime.now(timezone.utc).date()
    )
    if _tx_date is not None:
        extraction.transaction_date = _tx_date
    if _due_date is not None:
        extraction.due_date = _due_date
    extraction.missing_fields = compute_missing_fields(extraction)
    extraction.ambiguity = compute_ambiguity(extraction)

    result = start_sale_draft(
        db,
        business_id=conversation.business_id,
        conversation_id=conversation.id,
        source_message_id=inbound.id,
        source_text=text,
        extraction=extraction,
    )
    msg = await _reply(db, provider, conversation, wa_id, result.message)
    return [msg], result.new_state


# Types pour lesquels ``validate_operations`` exige un moyen de paiement
# (même ensemble que financial_rules, crédit et transfert interne exclus).
_MEMORY_PAYMENT_REQUIRED_TYPES = {
    TransactionType.CASH_SALE,
    TransactionType.MOBILE_MONEY_SALE,
    TransactionType.EXPENSE,
    TransactionType.STOCK_PURCHASE,
    TransactionType.SUPPLIER_PAYMENT,
    TransactionType.CUSTOMER_REPAYMENT,
    TransactionType.PERSONAL_WITHDRAWAL,
    TransactionType.OWNER_CONTRIBUTION,
}


def _apply_default_payment_prefill(
    db: Session, *, business_id: str, operations
) -> bool:
    """Préremplit le moyen de paiement par défaut (§15) post-extraction.

    Uniquement sur les opérations dont le moyen est ``UNKNOWN`` et qui ne
    clarifieraient que pour ce motif : le moyen posé lève alors le flag de
    clarification de l'opération. Jamais pour les montants, dates ou noms.
    Le fait client prime sur le fait commerce quand ``customer_name`` est
    présent (résolu par nom exact normalisé, sans création). Retourne
    ``True`` si au moins une opération a été préremplie.
    """
    changed = False
    for op in operations:
        if op.payment_method != PaymentMethod.UNKNOWN:
            continue
        if op.transaction_type not in _MEMORY_PAYMENT_REQUIRED_TYPES:
            continue
        customer_id = None
        if op.customer_name:
            customer = find_customer_by_exact_name(
                db, business_id=business_id, name=op.customer_name
            )
            customer_id = customer.id if customer is not None else None
        method = get_default_payment(db, business_id, customer_id)
        if method is None:
            continue
        blockers = {
            str(error).rsplit(":", 1)[-1]
            for error in validate_operations([op]).errors
        } - {"needs_clarification"}
        op.payment_method = method
        # Cohérence type/vente : le type suit le moyen prérempli.
        if (
            op.transaction_type == TransactionType.CASH_SALE
            and method == PaymentMethod.MOBILE_MONEY
        ):
            op.transaction_type = TransactionType.MOBILE_MONEY_SALE
        elif (
            op.transaction_type == TransactionType.MOBILE_MONEY_SALE
            and method == PaymentMethod.CASH
        ):
            op.transaction_type = TransactionType.CASH_SALE
        changed = True
        if blockers <= {"payment_method_required"}:
            op.needs_clarification = False
            op.clarification_question = None
    return changed


_MISSING_INFORMATION_QUESTIONS = {
    "customer_required_for_credit_sale": "Je n'ai pas le nom du client pour cette vente à crédit. Quel est-il ?",
    "customer_required_for_repayment": "Je n'ai pas le nom du client qui rembourse. De quel client s'agit-il ?",
    "payment_method_required": "Le paiement a été fait en cash ou en mobile money ?",
    "internal_transfer_direction_unknown": "Précise le compte source et le compte destination du transfert.",
}


def _missing_information_question(operations) -> str | None:
    """Question à poser quand une opération ne peut pas être confirmée en l'état.

    LOT8 : un aperçu confirmable ne doit jamais être affiché si une information
    obligatoire manque (client d'un remboursement, moyen de paiement...), sinon
    la confirmation échoue après coup.
    """
    validation = validate_operations(list(operations))
    if validation.ok:
        return None
    questions: list[str] = []
    for error in validation.errors:
        question = _MISSING_INFORMATION_QUESTIONS.get(str(error).rsplit(":", 1)[-1])
        if question and question not in questions:
            questions.append(question)
    if not questions:
        return None
    return " ".join(questions)


async def _handle_extraction_result(
    db: Session,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    extraction,
    inbound: Message,
) -> tuple[list[Message], ConversationState]:
    if "invalid_amount" in extraction.errors:
        msg = await _reply(db, provider, conversation, wa_id, INVALID_AMOUNT_MESSAGE)
        return [msg], ConversationState.IDLE

    # §15 : préremplissage déterministe du moyen de paiement par défaut
    # AVANT toute branche de clarification/aperçu — l'aperçu créé ensuite
    # montre le moyen prérempli et la porte de confirmation est inchangée.
    if extraction.operations and _apply_default_payment_prefill(
        db, business_id=conversation.business_id, operations=extraction.operations
    ):
        extraction.needs_clarification = any(
            op.needs_clarification for op in extraction.operations
        ) or bool(extraction.errors)
        if not extraction.needs_clarification:
            extraction.clarification_question = None
            extraction.success = True

    if extraction.needs_clarification and extraction.operations:
        payload = PendingConfirmationPayload(
            source_message_id=inbound.id,
            source_text=extraction.original_text,
            operations=extraction.operations,
        )
        pending = create_pending_confirmation(db, business_id=conversation.business_id, conversation_id=conversation.id, payload=payload)
        # Keep it pending but in clarification state; we don't want confirm to write ambiguous data.
        question = extraction.clarification_question or "Peux-tu préciser les informations manquantes ?"
        msg = await _reply(db, provider, conversation, wa_id, question)
        return [msg], ConversationState.AWAITING_CLARIFICATION

    if extraction.needs_clarification and not extraction.operations:
        # Pas d'opération formée : on ne crée pas de pending (rien à merger
        # ensuite). On pose juste la question ; la réponse repartira en flux
        # normal. Cela évite qu'un montant nu ou ambigu laisse un pending vide
        # dans la base (régression Phase 8).
        msg = await _reply(
            db,
            provider,
            conversation,
            wa_id,
            extraction.clarification_question or "Peux-tu préciser le montant en FCFA et le type d'opération ?",
        )
        return [msg], ConversationState.AWAITING_CLARIFICATION

    if not extraction.success or not extraction.operations:
        # Non-financial or not understood: fallback.
        if "non_financial_message" in extraction.errors:
            msg = await _reply(db, provider, conversation, wa_id, FALLBACK_MESSAGE)
            return [msg], ConversationState.IDLE
        msg = await _reply(db, provider, conversation, wa_id, FALLBACK_MESSAGE)
        return [msg], ConversationState.IDLE

    missing_information = _missing_information_question(extraction.operations)
    if missing_information:
        # On garde l'opération en attente pour que la réponse du commerçant la complète.
        payload = PendingConfirmationPayload(
            source_message_id=inbound.id,
            source_text=extraction.original_text,
            operations=extraction.operations,
        )
        create_pending_confirmation(
            db, business_id=conversation.business_id, conversation_id=conversation.id, payload=payload
        )
        msg = await _reply(db, provider, conversation, wa_id, missing_information)
        return [msg], ConversationState.AWAITING_CLARIFICATION

    payload = PendingConfirmationPayload(
        source_message_id=inbound.id,
        source_text=extraction.original_text,
        operations=extraction.operations,
    )
    pending = create_pending_confirmation(db, business_id=conversation.business_id, conversation_id=conversation.id, payload=payload)
    preview = build_preview_message(payload)
    pending.confirmation_prompt = preview
    db.flush()
    msg = await _reply_with_buttons(
        db, provider, conversation, wa_id, body=preview, buttons=build_confirmation_buttons(pending.id)
    )
    return [msg], ConversationState.AWAITING_TRANSACTION_CONFIRMATION



AUDIO_TRANSCRIPTION_UNAVAILABLE_MESSAGE = (
    "J'ai bien reçu ton message vocal, mais la transcription vocale n'est pas disponible pour le moment. "
    "Tu peux m'envoyer ton opération par écrit ?"
)
AUDIO_TRANSCRIPTION_EMPTY_MESSAGE = (
    "Je n'ai pas pu comprendre ton message vocal. Peux-tu le renvoyer plus clairement, ou m'écrire ton opération ?"
)
AUDIO_TRANSCRIPTION_ERROR_MESSAGE = (
    "Je n'ai pas réussi à transcrire ton message vocal. Peux-tu réessayer ou m'envoyer ton opération par écrit ?"
)

# Un fournisseur STT peut renvoyer « ... » ou « … » pour un audio inaudible.
# Ce n'est pas une réponse : la traiter comme du texte ferait boucler la
# clarification en ajoutant « Précision: ... » à chaque tour.
_MEANINGFUL_TEXT_RE = re.compile(r"[0-9A-Za-z\u00C0-\u024F]")


def _allowed_audio_mime_types() -> set[str]:
    settings = get_settings()
    raw = settings.transcription_allowed_mime_types or ""
    return {m.strip().lower() for m in raw.split(",") if m.strip()}


def _normalize_mime_type(value: str | None) -> str:
    """Retire les paramètres de codec (ex. Meta : ``audio/ogg; codecs=opus``)."""
    return (value or "").split(";", 1)[0].strip().lower()


def _validate_audio_payload(payload: SimulatedInboundMessage) -> str | None:
    settings = get_settings()
    mime = _normalize_mime_type(payload.media_mime_type)
    allowed = _allowed_audio_mime_types()
    if mime and allowed and mime not in allowed:
        return "Ce format audio n'est pas pris en charge. Envoie un message vocal dans un format audio courant (ogg, mp3, m4a, wav, webm)."
    if payload.media_size_bytes is not None and payload.media_size_bytes > settings.transcription_max_bytes:
        max_mb = max(1, settings.transcription_max_bytes // (1024 * 1024))
        return f"Ton fichier audio est trop volumineux. La taille maximale est de {max_mb} Mo."
    if payload.media_duration_seconds is not None and payload.media_duration_seconds > settings.transcription_max_duration_seconds:
        return f"Ton message vocal est trop long. La durée maximale est de {settings.transcription_max_duration_seconds} secondes."
    return None


def _is_disallowed_media_ip(ip: ipaddress._BaseAddress) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_media_url(url: str) -> str:
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise ValueError("unsupported_audio_source")
    if not parts.hostname:
        raise ValueError("unsupported_audio_source")
    if parts.username or parts.password:
        raise ValueError("unsupported_audio_source")

    host = parts.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("unsupported_audio_source")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and _is_disallowed_media_ip(ip):
        raise ValueError("unsupported_audio_source")

    port = parts.port or (443 if scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("unsupported_audio_source") from exc
    if not infos:
        raise ValueError("unsupported_audio_source")
    for info in infos:
        sockaddr = info[4]
        resolved_ip = ipaddress.ip_address(sockaddr[0])
        if _is_disallowed_media_ip(resolved_ip):
            raise ValueError("unsupported_audio_source")
    return url


async def _get_audio_bytes(payload: SimulatedInboundMessage, provider: AudioTranscriptionProvider) -> bytes:
    # For simulated provider, allow placeholder bytes when no real audio source is provided.
    if getattr(provider, "name", "") == "simulated" and not payload.media_url:
        # Use a small placeholder; simulated provider does not decode audio.
        return b"SIMULATED_AUDIO"

    if not payload.media_url:
        raise ValueError("missing_audio_source")

    settings = get_settings()
    url = payload.media_url
    max_bytes = settings.transcription_max_bytes
    max_redirects = 3

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
        current_url = url
        for _ in range(max_redirects + 1):
            current_url = _validate_media_url(current_url)
            resp = await client.get(current_url)
            if resp.is_redirect:
                location = resp.headers.get("location")
                if not location:
                    raise ValueError("unsupported_audio_source")
                current_url = urljoin(str(resp.url), location)
                continue

            resp.raise_for_status()
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            allowed_types = _allowed_audio_mime_types()
            if content_type and allowed_types and content_type not in allowed_types and content_type != "application/octet-stream":
                raise ValueError("unsupported_audio_content_type")

            # Best-effort: vérifier l'IP réellement connectée quand le transport
            # l'expose, pour réduire l'écart entre validation DNS et connexion.
            extensions = getattr(resp, "extensions", None) or {}
            stream = extensions.get("network_stream") if isinstance(extensions, dict) else None
            peer = None
            if stream is not None:
                try:
                    peer = stream.get_extra_info("server_addr")
                except Exception:
                    peer = None
            if peer:
                raw_peer = peer[0] if isinstance(peer, (tuple, list)) else peer
                try:
                    peer_ip = ipaddress.ip_address(raw_peer)
                except ValueError:
                    peer_ip = None
                if peer_ip is not None and _is_disallowed_media_ip(peer_ip):
                    raise ValueError("unsupported_audio_source")

            content_length = resp.headers.get("content-length")
            if content_length:
                try:
                    if int(content_length) > max_bytes:
                        raise ValueError("audio_too_large")
                except ValueError as exc:
                    if str(exc) == "audio_too_large":
                        raise
                    # invalid content-length: fall through to streamed size check

            content = bytearray()
            async for chunk in resp.aiter_bytes():
                content.extend(chunk)
                if len(content) > max_bytes:
                    raise ValueError("audio_too_large")
            return bytes(content)

    raise ValueError("unsupported_audio_source")


def _transcription_language_hint(locale: str | None) -> str:
    """Indice de langue STT : contrat unique fr/en (mina/ewe → fr)."""
    return transcription_language_hint(locale)


async def _transcribe_audio_message(
    payload: SimulatedInboundMessage,
    transcription_provider: AudioTranscriptionProvider | None,
    *,
    audio_bytes_override: bytes | None = None,
    language: str = "fr",
    db: Session | None = None,
    merchant_id: str | None = None,
    user_id: str | None = None,
    channel: str | None = None,
    correlation_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Returns (transcribed_text, error_message_for_user)."""
    if transcription_provider is None:
        if channel and channel.strip().lower() == "web_voice":
            return None, unsupported_audio_message(channel)
        return None, UNSUPPORTED_AUDIO_MESSAGE

    validation_error = _validate_audio_payload(payload)
    if validation_error:
        return None, validation_error

    try:
        if audio_bytes_override is not None:
            max_bytes = get_settings().transcription_max_bytes
            if len(audio_bytes_override) > max_bytes:
                raise ValueError("audio_too_large")
            audio_bytes = audio_bytes_override
        else:
            audio_bytes = await _get_audio_bytes(payload, transcription_provider)
    except ValueError as e:
        if str(e) == "audio_too_large":
            settings = get_settings()
            max_mb = max(1, settings.transcription_max_bytes // (1024 * 1024))
            return None, f"Ton fichier audio est trop volumineux. La taille maximale est de {max_mb} Mo."
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE
    except httpx.HTTPError:
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE

    try:
        # Indice de langue : uniquement fr/en (contrat unique, mina/ewe → fr).
        # Le provider reste libre d'ignorer cet indice.
        hint = _transcription_language_hint(language)
        logger.debug(
            "transcription language hint provider=%s language=%s",
            getattr(transcription_provider, "name", "unknown"),
            hint,
        )
        with _bound_ai_call(
            db,
            feature="transcribe_audio",
            call_type="stt",
            merchant_id=merchant_id,
            user_id=user_id,
            channel=channel,
            correlation_id=correlation_id,
        ):
            result = await transcription_provider.transcribe(
                audio_bytes=audio_bytes,
                mime_type=payload.media_mime_type,
                filename=payload.media_id or "audio",
                language=hint,
            )
    except TranscriptionError:
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE
    except Exception:
        return None, AUDIO_TRANSCRIPTION_ERROR_MESSAGE

    text = (result.text or "").strip()
    if not text or not _MEANINGFUL_TEXT_RE.search(text):
        return None, AUDIO_TRANSCRIPTION_EMPTY_MESSAGE
    return text, None


def _with_post_confirmation_suggestion(db, business_id, message, transactions) -> str:
    """Ajoute au plus une suggestion contextuelle après confirmation (A).

    Lecture seule et défensive : en cas d'échec du calcul de suggestion,
    le message de confirmation d'origine est renvoyé inchangé.
    """
    if not transactions:
        return message
    try:
        from app.services.whatsapp_proactive_engine import (
            post_confirmation_suggestion,
        )

        suggestion = post_confirmation_suggestion(
            db, business_id=business_id, transactions=list(transactions)
        )
    except Exception:  # noqa: BLE001 - une suggestion ne casse jamais la confirmation
        return message
    return f"{message}\n\n💡 {suggestion}" if suggestion else message


async def _handle_proactive(
    db: Session, provider: MessagingProvider, conversation: Conversation, wa_id: str
) -> tuple[list[Message], ConversationState]:
    from app.services.whatsapp_proactive_engine import answer_whatsapp_proactive

    body = answer_whatsapp_proactive(db, business_id=conversation.business_id)
    msg = await _reply(db, provider, conversation, wa_id, body)
    return [msg], ConversationState.IDLE


async def _reconcile_pending_state(
    db: Session,
    *,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    inbound: Message,
    active_pending: PendingConfirmation | None,
    sale_pending: bool,
    response_locale: str,
) -> tuple[ConversationState, tuple[list[Message], ConversationState] | None]:
    """REF-1/E1 : réconcilie `Conversation.state` avec le pending actif.

    Contrat : retourne ``(previous_state, réponse_anticipée)`` où la réponse
    anticipée court-circuite le tour (vente expirée, clarification sans
    pending prolongeant le message précédent). Sans réponse anticipée,
    ``previous_state`` peut avoir été réinitialisé à IDLE (état persistant
    mis à jour). Aucune écriture financière ici.
    """
    previous_state = conversation.state
    sale_states = {
        ConversationState.AWAITING_SALE_CLARIFICATION,
        ConversationState.AWAITING_SALE_CONFIRMATION,
        ConversationState.AWAITING_SALE_CORRECTION,
    }
    if active_pending is None and previous_state in sale_states:
        # Never let an old "1" confirm an expired or cancelled sale.
        msg = await _reply(db, provider, conversation, wa_id, SALE_PENDING_EXPIRED_MESSAGE)
        return previous_state, ([msg], ConversationState.IDLE)

    if previous_state in sale_states and not sale_pending:
        previous_state = ConversationState.IDLE
        set_conversation_state(db, conversation, ConversationState.IDLE)
    # Clarification sans pending (aucune opération extraite) : on prolonge le
    # message précédent au lieu de repartir de zéro. Sans cela, la réponse à
    # « Quel montant ? » repartait de zéro et l'assistant redemandait le type.
    # Vaut pour le canal vocal comme pour WhatsApp texte.
    if (
        conversation.channel
        in {VOICE_CHANNEL, "baileys_demo", "whatsapp", "whatsapp_simulated", "web_text"}
        and active_pending is None
        and previous_state == ConversationState.AWAITING_CLARIFICATION
    ):
        if looks_like_new_transaction(text) or _looks_like_consultation(text):
            previous_state = ConversationState.IDLE
            set_conversation_state(db, conversation, ConversationState.IDLE)
        else:
            source_text = _last_inbound_text(
                db, conversation=conversation, current=inbound
            )
            if source_text:
                early = await _handle_clarification(
                    db,
                    provider,
                    conversation,
                    wa_id,
                    text,
                    inbound,
                    locale=response_locale,
                    source_text=source_text,
                )
                return previous_state, early
            previous_state = ConversationState.IDLE
            set_conversation_state(db, conversation, ConversationState.IDLE)

    if active_pending is None and previous_state in {
        ConversationState.AWAITING_TRANSACTION_CONFIRMATION,
        ConversationState.AWAITING_TRANSACTION_CORRECTION,
        ConversationState.AWAITING_CLARIFICATION,
    }:
        previous_state = ConversationState.IDLE
        set_conversation_state(db, conversation, ConversationState.IDLE)
    return previous_state, None


async def _guard_obsolete_interactive(
    db: Session,
    *,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    inbound: Message,
    active_pending: PendingConfirmation | None,
    previous_state: ConversationState,
) -> tuple[tuple[list[Message], ConversationState] | None, str | None]:
    """REF-1/E2 : garde les interactions obsolètes hors de l'aperçu courant.

    Une ligne de menu interactive reste cliquable dans l'historique WhatsApp
    et un ancien bouton ne doit jamais confirmer/modifier/annuler l'opération
    en attente. Retourne ``(réponse_anticipée, texte_mappé)`` : réponse
    anticipée si rejet (état préservé, aucune écriture) ; texte mappé
    (« 1 »/« 2 »/« 3 ») si le bouton est celui du pending actif.
    """
    # Une ligne de menu interactive reste cliquable dans l'historique WhatsApp.
    # Elle ne doit jamais confirmer, modifier ou annuler l'aperçu courant : on
    # répond que le menu est obsolète et on laisse l'opération en attente intacte.
    if active_pending is not None and _MENU_SELECTION_RE.fullmatch(text or ""):
        body = (
            OBSOLETE_MENU_CANCEL_MESSAGE
            if active_pending.kind == CANCELLATION_PENDING_KIND
            else OBSOLETE_MENU_MESSAGE
        )
        msg = await _reply(db, provider, conversation, wa_id, body)
        return ([msg], previous_state), None

    # Boutons de confirmation liés à un pending : seul celui de l'aperçu courant
    # est accepté. Un ancien bouton (ou un bouton générique historique) reçu sur
    # le canal interactif ne doit jamais confirmer/modifier/annuler l'aperçu.
    interactive_action = _interactive_action(text)
    if interactive_action is not None:
        pending_id, mapped_text = interactive_action
        if active_pending is not None and pending_id == active_pending.id:
            return None, mapped_text
        body = (
            CONFIRMATION_NO_PENDING
            if active_pending is None
            else OBSOLETE_MENU_CANCEL_MESSAGE
            if active_pending.kind == CANCELLATION_PENDING_KIND
            else OBSOLETE_MENU_MESSAGE
        )
        msg = await _reply(db, provider, conversation, wa_id, body)
        return ([msg], previous_state if active_pending is not None else ConversationState.IDLE), None
    elif (
        inbound.message_type == MessageType.INTERACTIVE
        and (text or "").strip().lower() in _LEGACY_INTERACTIVE_ACTION_IDS
    ):
        body = (
            CONFIRMATION_NO_PENDING
            if active_pending is None
            else OBSOLETE_MENU_CANCEL_MESSAGE
            if active_pending.kind == CANCELLATION_PENDING_KIND
            else OBSOLETE_MENU_MESSAGE
        )
        msg = await _reply(db, provider, conversation, wa_id, body)
        return ([msg], previous_state if active_pending is not None else ConversationState.IDLE), None
    return None, None


async def _handle_turn(
    db: Session,
    *,
    provider: MessagingProvider,
    conversation: Conversation,
    wa_id: str,
    text: str,
    inbound: Message,
    sale_extraction_provider: SaleExtractionProvider | None,
    financial_analysis_provider=None,
    user: User | None = None,
) -> tuple[list[Message], ConversationState]:
    previous_state = conversation.state
    active_pending = get_active_pending_confirmation(db, conversation.id)
    sale_pending = active_pending is not None and active_pending.kind == SALE_PENDING_KIND
    response_locale = normalize_locale(user.preferred_locale if user else None)
    if response_locale is None:
        # Langue par défaut réellement administrée, limitée aux langues dont le
        # parcours est disponible (fr prioritaire, en partiel).
        try:
            from app.services.platform_settings_service import get_runtime_settings

            configured = normalize_locale(
                str(get_runtime_settings().get("default.locale") or "fr")
            )
        except Exception:  # pragma: no cover - repli sûr
            configured = None
        response_locale = configured if configured in {"fr", "en"} else "fr"
    correlation_id = inbound.external_message_id or inbound.id

    # Commande de langue : elle ne doit jamais confirmer, annuler ou créer une
    # opération. Si un aperçu attend une réponse, son état est conservé.
    language_reply = handle_language_command(db, user=user, text=text)
    if language_reply is not None:
        kept_state = previous_state if active_pending is not None else ConversationState.IDLE
        if active_pending is None:
            set_conversation_state(db, conversation, kept_state)
        msg = await _reply(db, provider, conversation, wa_id, language_reply)
        return [msg], kept_state

    # Mémoire métier explicite (§15) : commandes déterministes « Retiens… » /
    # « Oublie… », uniquement hors opération en attente (état IDLE, aucun
    # pending actif). L'instruction explicite vaut consentement ; jamais de
    # confirmation ni de création d'opération ici. Forme non reconnue ->
    # pipeline normal inchangé.
    if active_pending is None and previous_state == ConversationState.IDLE:
        memory_reply = _business_memory_command_reply(
            db, business_id=conversation.business_id, user=user, text=text
        )
        if memory_reply is not None:
            set_conversation_state(db, conversation, ConversationState.IDLE)
            msg = await _reply(db, provider, conversation, wa_id, memory_reply)
            return [msg], ConversationState.IDLE

    # Texte brut pour les intentions de navigation : l'expansion de suivi
    # ci-dessous ne doit pas transformer « montre-moi le catalogue » (après
    # « ouvre mon stock ») en question composite destinée à l'extraction.
    navigation_text = text

    # Une question de suivi courte (« Et hier ? », « Et mes dépenses ? ») est
    # complétée avec la question précédente, sur le canal vocal comme sur
    # WhatsApp. Le message conservé en historique reste celui réellement envoyé.
    if conversation.channel in {
        VOICE_CHANNEL,
        "baileys_demo",
        "whatsapp",
        "whatsapp_simulated",
        "web_text",
    } and _looks_like_consultation(text) and _small_talk_reply(text, locale=response_locale) is None:
        previous_text = _last_inbound_text(
            db, conversation=conversation, current=inbound
        )
        expanded = expand_followup_query(text, previous_text)
        if expanded and expanded != text:
            text = expanded

    previous_state, early_reply = await _reconcile_pending_state(
        db,
        provider=provider,
        conversation=conversation,
        wa_id=wa_id,
        text=text,
        inbound=inbound,
        active_pending=active_pending,
        sale_pending=sale_pending,
        response_locale=response_locale,
    )
    if early_reply is not None:
        return early_reply

    # Mark processing state transiently for observability; final state is set below.
    set_conversation_state(db, conversation, ConversationState.PROCESSING_MESSAGE)
    db.flush()

    guard_reply, mapped_text = await _guard_obsolete_interactive(
        db,
        provider=provider,
        conversation=conversation,
        wa_id=wa_id,
        text=text,
        inbound=inbound,
        active_pending=active_pending,
        previous_state=previous_state,
    )
    if guard_reply is not None:
        return guard_reply
    if mapped_text is not None:
        text = mapped_text

    if previous_state == ConversationState.AWAITING_SALE_CONFIRMATION and sale_pending:
        result = handle_sale_confirmation(db, pending=active_pending, text=text)
        body = result.message
        if result.ok and result.sale is not None:
            sale_transactions = db.execute(
                select(Transaction).where(
                    Transaction.business_id == conversation.business_id,
                    Transaction.sale_id == result.sale.id,
                )
            ).scalars().all()
            body = _with_post_confirmation_suggestion(
                db, conversation.business_id, body, sale_transactions
            )
        msg = await _reply(db, provider, conversation, wa_id, body)
        return [msg], result.new_state
    if previous_state == ConversationState.AWAITING_SALE_CORRECTION and sale_pending:
        result = handle_sale_correction(db, pending=active_pending, text=text)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state
    if previous_state == ConversationState.AWAITING_SALE_CLARIFICATION and sale_pending:
        result = handle_sale_clarification(db, pending=active_pending, text=text)
        msg = await _reply(db, provider, conversation, wa_id, result.message)
        return [msg], result.new_state
    if previous_state == ConversationState.AWAITING_TRANSACTION_CONFIRMATION and active_pending is not None:
        return await _handle_awaiting_confirmation(
            db, provider, conversation, wa_id, text, locale=response_locale
        )
    if previous_state == ConversationState.AWAITING_TRANSACTION_CORRECTION and active_pending is not None:
        return await _handle_correction(db, provider, conversation, wa_id, text)
    if previous_state == ConversationState.AWAITING_CLARIFICATION and active_pending is not None:
        return await _handle_clarification(
            db, provider, conversation, wa_id, text, inbound, locale=response_locale
        )

    if _is_cancel_last_request(text):
        return await _start_cancellation_confirmation(
            db, provider, conversation, wa_id, text
        )

    # Small talk (salutation, remerciement, aide) et « annuler » sans opération
    # en attente : répondre utilement au lieu du fallback générique. Le message
    # doit correspondre en entier pour ne jamais intercepter une opération.
    small_talk = _small_talk_reply(text, locale=response_locale)
    if small_talk is not None:
        if small_talk in {MENU_MESSAGE, MENU_MESSAGE_EN}:
            msg = await _send_menu(
                db, provider, conversation, wa_id, locale=response_locale
            )
        else:
            msg = await _reply(db, provider, conversation, wa_id, small_talk)
        return [msg], ConversationState.IDLE

    # Sous-menus directs par mot seul (« langue », « rappels ») et retour au
    # menu principal depuis les sous-menus interactifs.
    if _LANGUAGE_MENU_RE.fullmatch(text or ""):
        msg = await _send_language_menu(
            db, provider, conversation, wa_id, locale=response_locale
        )
        return [msg], ConversationState.IDLE
    if _LANGUAGE_NAME_ONLY_RE.fullmatch(text or ""):
        selection_id = _LANGUAGE_NAME_TO_SELECTION[
            (text or "").strip().lower().strip("!.,? ")
        ]
        language_name_reply = _parse_language_selection(
            db, user=user, text=selection_id
        )
        if language_name_reply is not None:
            msg = await _reply(db, provider, conversation, wa_id, language_name_reply)
            return [msg], ConversationState.IDLE
    if _REMINDERS_MENU_RE.fullmatch(text or ""):
        msg = await _send_reminders_menu(
            db, provider, conversation, wa_id, locale=response_locale
        )
        return [msg], ConversationState.IDLE
    if (text or "").strip().lower().strip("!.,? ") == "menu:back":
        msg = await _send_menu(
            db, provider, conversation, wa_id, locale=response_locale
        )
        return [msg], ConversationState.IDLE

    # Menu numéroté : hors opération en attente, un chiffre seul choisit une
    # action guidée. Les réponses 1/2/3 d'une confirmation restent traitées
    # plus haut, donc aucun risque de confirmer par erreur via le menu.
    choice = _MENU_CHOICE_RE.fullmatch(text or "")
    if choice:
        digit = choice.group(1)
        if digit == "5":
            msg = await _send_filter_menu(
                db, provider, conversation, wa_id, locale=response_locale
            )
            return [msg], ConversationState.IDLE
        if digit == "6":
            return await _start_cancellation_confirmation(
                db, provider, conversation, wa_id, "annuler la dernière opération"
            )
        if digit == "7":
            msg = await _reply(
                db, provider, conversation, wa_id,
                HELP_MESSAGE_EN if response_locale == "en" else HELP_MESSAGE,
            )
            return [msg], ConversationState.IDLE
        if digit == "8":
            msg = await _reply(
                db, provider, conversation, wa_id,
                MENU_ADVICE_MESSAGE,
            )
            return [msg], ConversationState.IDLE
        if digit == "9":
            msg = await _send_language_menu(
                db, provider, conversation, wa_id, locale=response_locale
            )
            return [msg], ConversationState.IDLE
        if digit == "10":
            msg = await _send_reminders_menu(
                db, provider, conversation, wa_id, locale=response_locale
            )
            return [msg], ConversationState.IDLE
        guide = MENU_CHOICE_GUIDES.get(digit)
        if guide is not None:
            msg = await _reply(db, provider, conversation, wa_id, guide)
            return [msg], ConversationState.IDLE

    # Liste sélective de langue : même commande/persistance que « langue: … ».
    language_selection_reply = _parse_language_selection(db, user=user, text=text or "")
    if language_selection_reply is not None:
        msg = await _reply(db, provider, conversation, wa_id, language_selection_reply)
        return [msg], ConversationState.IDLE

    # Boutons du sous-menu Rappels : consentement proactif ou alerte immédiate.
    reminder_reply = _parse_reminder_action(
        db, business_id=conversation.business_id, text=text or ""
    )
    if reminder_reply is not None:
        msg = await _reply(db, provider, conversation, wa_id, reminder_reply)
        return [msg], ConversationState.IDLE

    # Filtres interactifs (période / produit / stock / créances) du menu
    # « Consulter mes chiffres » : lecture seule, chiffres backend uniquement.
    filter_answer = _parse_filter_answer(db, conversation.business_id, text or "")
    if filter_answer is not None:
        msg = await _reply(db, provider, conversation, wa_id, filter_answer)
        return [msg], ConversationState.IDLE

    # Une déclaration de solde est un acte de rapprochement, jamais une dépense.
    declaration_answer = answer_balance_declaration(
        db, business_id=conversation.business_id, text=text
    )
    if declaration_answer:
        msg = await _reply(db, provider, conversation, wa_id, declaration_answer)
        return [msg], ConversationState.IDLE

    # Une clause d'injection explicite retirée ici ne peut plus devenir une
    # opération : seul le reste légitime du message poursuit (aperçu puis
    # confirmation explicite, inchangée). L'historique conserve le texte brut.
    text = _without_injected_instruction_clauses(text)

    # Vente conversationnelle : on tente d'abord d'interpréter une vente,
    # même si le message contient aussi une question (ex. « ... sur MoMo ? »).
    sale_outcome = await _handle_new_sale_attempt(
        db,
        provider,
        conversation,
        wa_id,
        text,
        inbound,
        sale_extraction_provider,
        user=user,
        channel=conversation.channel,
        correlation_id=correlation_id,
    )
    if sale_outcome is not None:
        return sale_outcome

    # Mission 9 - proactivité commerciale et consentement notifications.
    if _PROACTIVE_CONSENT_OFF_RE.fullmatch(text or ""):
        from app.services.whatsapp_proactive_engine import set_whatsapp_proactive_consent

        set_whatsapp_proactive_consent(db, conversation.business_id, False)
        msg = await _reply(
            db, provider, conversation, wa_id,
            "Notifications proactives désactivées. Tu peux toujours me poser des questions et demander « conseils » à tout moment."
        )
        return [msg], ConversationState.IDLE
    if _PROACTIVE_CONSENT_ON_RE.fullmatch(text or ""):
        from app.services.whatsapp_proactive_engine import set_whatsapp_proactive_consent

        set_whatsapp_proactive_consent(db, conversation.business_id, True)
        msg = await _reply(
            db, provider, conversation, wa_id,
            "Notifications proactives activées avec ton consentement. "
            "Tu peux écrire « notifications off » à tout moment pour les désactiver. "
            "Aucune écriture financière n'est créée par une notification."
        )
        return [msg], ConversationState.IDLE
    if _PROACTIVE_RE.fullmatch(text or ""):
        return await _handle_proactive(db, provider, conversation, wa_id)

    # Demande de lien du site : réponse déterministe, sans consultation ni IA.
    if _LINK_REQUEST_RE.search(text or ""):
        msg = await _reply(
            db, provider, conversation, wa_id,
            "Voici le lien de BizSense AI : https://bizsense-ai.pages.dev",
        )
        return [msg], ConversationState.IDLE

    # §3.4 — liens profonds vers le dashboard. Réponses déterministes, aucune
    # consultation ni écriture : on oriente, on ne modifie rien.
    base_url = _dashboard_base_url()
    if _DASHBOARD_LINK_RE.search(navigation_text or ""):
        msg = await _reply(
            db, provider, conversation, wa_id,
            f"Voici ton tableau de bord BizSense AI : {base_url}/#/",
        )
        return [msg], ConversationState.IDLE
    if _OPEN_CATALOGUE_RE.search(navigation_text or "") and not re.search(r"\d", navigation_text or ""):
        msg = await _reply(
            db, provider, conversation, wa_id,
            f"Ton stock et ton catalogue sont ici : {base_url}/#/catalogue\n"
            "Les quantités se consultent et s'ajustent directement depuis cette page.",
        )
        return [msg], ConversationState.IDLE
    if _IMPORT_HELP_RE.search(navigation_text or "") and not re.search(r"\d", navigation_text or ""):
        msg = await _reply(
            db, provider, conversation, wa_id,
            f"Pour importer des produits depuis un fichier CSV ou Excel : {base_url}/#/documents\n"
            "Tu verras un aperçu avant toute écriture, puis tu confirmes les lignes à importer.",
        )
        return [msg], ConversationState.IDLE

    # Salutation avec intention de découverte : présentation courte et claire,
    # jamais le repli générique. Les messages chiffrés restent des opérations.
    if _DISCOVERY_RE.search(text or "") and not re.search(r"\d", text or ""):
        msg = await _reply(db, provider, conversation, wa_id, DISCOVERY_MESSAGE)
        return [msg], ConversationState.IDLE

    # « La même chose » : nouvel aperçu depuis la dernière opération confirmée.
    if _REPEAT_RE.search(text or ""):
        repeat_outcome = await _handle_repeat_last_operation(
            db, provider, conversation, wa_id, text or ""
        )
        if repeat_outcome is not None:
            return repeat_outcome

    # Planificateur conversationnel central (Claude Haiku 5.5 via RodiumAI).
    # Désactivé par défaut. Les brouillons d'opération complets restent au flux
    # déterministe pour éviter un appel LLM inutile ; les autres demandes
    # passent par la compréhension du planificateur.
    if not looks_like_new_transaction(text):
        # Les diagnostics structurés ont priorité sur un plan LLM : leur
        # période, preuves, causes prudentes, confiance, limites et action
        # viennent du backend, pas d'une réponse libre aux outils génériques.
        try:
            from app.services.business_reasoning_service import detect_diagnostic_kind

            if detect_diagnostic_kind(text) is not None:
                diagnostic_answer = answer_business_intelligence(
                    db,
                    business_id=conversation.business_id,
                    text=text,
                )
                if diagnostic_answer:
                    msg = await _reply(
                        db, provider, conversation, wa_id, diagnostic_answer
                    )
                    return [msg], ConversationState.IDLE
        except Exception:  # pragma: no cover - repli planificateur/déterministe
            logger.exception("Diagnostic structuré indisponible ; repli sûr.")

        planned_answer = await run_conversation_planner(
            db,
            business_id=conversation.business_id,
            conversation=conversation,
            text=text,
            locale=response_locale,
            user=user,
            correlation_id=correlation_id,
            source_message_id=inbound.id,
        )
        if planned_answer:
            msg = await _reply(db, provider, conversation, wa_id, planned_answer)
            return [msg], ConversationState.IDLE

    # Les questions d'interprétation utilisent Rodium si configuré. La réponse
    # factuelle déterministe reste la base ; aucun montant n'est accepté sans
    # référence backend.
    ai_answer = await answer_business_question_with_ai(
        db,
        business_id=conversation.business_id,
        text=text,
        provider=financial_analysis_provider,
        locale=response_locale,
    )
    if ai_answer:
        msg = await _reply(db, provider, conversation, wa_id, ai_answer)
        return [msg], ConversationState.IDLE

    # Les questions de consultation sont répondues avec les chiffres backend,
    # avant toute tentative d'extraction financière (sinon « Combien ai-je
    # vendu ? » serait pris pour une opération).
    answer = _consultation_answer(
        db, business_id=conversation.business_id, text=text, locale=response_locale
    )
    if answer:
        msg = await _reply(db, provider, conversation, wa_id, answer)
        return [msg], ConversationState.IDLE

    # Assistant conversationnel général : utilise le LLM pour expliquer,
    # conseiller ou résumer à partir du bilan backend, sans inventer de données.
    if _looks_like_consultation(text):
        general_answer = await answer_general_question_with_ai(
            db,
            business_id=conversation.business_id,
            text=text,
            locale=response_locale,
            conversation_id=conversation.id,
        )
        if general_answer:
            msg = await _reply(db, provider, conversation, wa_id, general_answer)
            return [msg], ConversationState.IDLE

    settings = get_settings()
    extractor = get_transaction_extractor(settings.default_timezone)
    extraction = extractor.extract(text)
    # Aucune opération trouvée par les règles : l'IA peut reformuler le message,
    # puis les mêmes règles (et la confirmation) s'appliquent à la reformulation.
    if not extraction.operations and may_contain_amount(text):
        rewriter = build_message_rewriter(settings)
        if rewriter is not None:
            with _bound_ai_call(
                db,
                feature="understand_message",
                call_type="llm",
                merchant_id=conversation.business_id,
                user_id=user.id if user else None,
                channel=conversation.channel,
                correlation_id=correlation_id,
                source_message_id=inbound.id,
            ):
                rewritten = await rewriter.rewrite(text)
        else:
            rewritten = None
        if rewritten:
            candidate = extractor.extract(rewritten)
            if candidate.operations:
                extraction = candidate
    return await _handle_extraction_result(db, provider, conversation, wa_id, extraction, inbound)


async def process_inbound_message(
    db: Session,
    *,
    provider: MessagingProvider,
    payload: SimulatedInboundMessage,
    channel: str = "whatsapp",
    authenticated_user=None,
    transcription_provider: AudioTranscriptionProvider | None = None,
    sale_extraction_provider: SaleExtractionProvider | None = None,
    financial_analysis_provider=None,
    audio_bytes_override: bytes | None = None,
    conversation: Conversation | None = None,
) -> ProcessingResult | PreAccountResult:
    wa_id = payload.from_number.strip()
    link_code = extract_link_code(payload.text or "") if authenticated_user is None else None
    linked_now = None
    link_error: str | None = None
    _user = None
    if link_code:
        try:
            linked_now = consume_link_code(
                db,
                code=link_code,
                wa_id=wa_id,
                phone_number_id=payload.phone_number_id,
                display_phone_number=wa_id,
            )
            business = linked_now.business
            _user = linked_now.user
        except WhatsAppIdentityReassignmentBlocked as exc:
            db.rollback()
            persist_reassignment_refusal(db, exc.refusal)
            link_error = exc.message
        except WhatsAppLinkError as exc:
            link_error = exc.message

    if authenticated_user is None and linked_now is None:
        from app.services.whatsapp_onboarding_service import (
            ENTRY_KNOWN_ACCOUNT,
            ENTRY_NEW_NUMBER,
            resolve_whatsapp_entry,
        )

        entry = resolve_whatsapp_entry(
            db, wa_id=wa_id, phone_number_id=payload.phone_number_id
        )
        if entry != ENTRY_KNOWN_ACCOUNT:
            text_for_onboarding = payload.text
            if entry == ENTRY_NEW_NUMBER and payload.message_type == MessageType.AUDIO:
                # Transcrire avant la porte d'inscription : un numéro inconnu
                # doit pouvoir répondre par note vocale (nom, secteur, ville,
                # confirmation) sans créer de conversation métier.
                transcribed_text, audio_error = await _transcribe_audio_message(
                    payload,
                    transcription_provider,
                    audio_bytes_override=audio_bytes_override,
                    language="fr",
                    db=db,
                    channel=channel,
                    correlation_id=payload.external_message_id,
                )
                if audio_error:
                    await _send_plain(provider, wa_id, audio_error)
                    return PreAccountResult(replies=[audio_error], onboarding_session_id="")
                text_for_onboarding = transcribed_text
            pre_account = await _run_pre_account_entry(
                db,
                provider=provider,
                wa_id=wa_id,
                phone_number_id=payload.phone_number_id,
                text=text_for_onboarding,
                sender_name=payload.sender_name,
                entry=entry,
            )
            if pre_account is not None:
                return pre_account

    if authenticated_user is not None:
        from fastapi import HTTPException, status
        from sqlalchemy import select
        from app.models.merchant import Business, WhatsAppIdentity
        from app.services.authorization_service import get_user_business_ids

        if conversation is not None:
            # Canal web (voix, texte) : la conversation est fournie par
            # l'appelant authentifié. Aucune identité WhatsApp n'est lue ni
            # créée. La propriété du commerce est revérifiée ici, même si la
            # route l'a déjà contrôlée.
            business = db.get(Business, conversation.business_id)
            if business is None or business.owner_user_id != authenticated_user.id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
                )
            _user, _identity = authenticated_user, None
        else:
            identity_stmt = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == wa_id)
            if payload.phone_number_id:
                identity_stmt = identity_stmt.where(
                    WhatsAppIdentity.phone_number_id == payload.phone_number_id
                )
            else:
                identity_stmt = identity_stmt.order_by(WhatsAppIdentity.created_at.desc())
            identity = db.execute(identity_stmt).scalars().first()
            if identity is not None:
                business = db.get(Business, identity.business_id)
                if business is None or business.owner_user_id != authenticated_user.id:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
                    )
            else:
                business_ids = get_user_business_ids(db, authenticated_user)
                if business_ids:
                    business = db.get(Business, business_ids[0])
                else:
                    business = Business(
                        owner_user_id=authenticated_user.id,
                        name=f"Commerce de {authenticated_user.display_name}"
                        if authenticated_user.display_name
                        else "Mon commerce",
                    )
                    db.add(business)
                    db.flush()
                identity = WhatsAppIdentity(
                    user_id=authenticated_user.id,
                    business_id=business.id,
                    wa_id=wa_id,
                    phone_number_id=payload.phone_number_id,
                    display_phone_number=wa_id,
                    is_primary=True,
                )
                db.add(identity)
                db.flush()
            _user, _identity = authenticated_user, identity
    elif linked_now is None:
        _user, business, _identity = get_or_create_merchant(
            db,
            wa_id=wa_id,
            display_phone_number=wa_id,
            sender_name=payload.sender_name,
            phone_number_id=payload.phone_number_id,
        )
    if conversation is None:
        conversation, _created = get_or_create_conversation(
            db, business=business, channel=channel, channel_user_id=wa_id
        )

    existing = get_message_by_external_id(db, conversation_id=conversation.id, external_message_id=payload.external_message_id)
    if existing is not None and existing.status == MessageStatus.PROCESSED:
        logger.info("Duplicate inbound message ignored: %s", payload.external_message_id)
        return ProcessingResult(conversation=conversation, inbound_message=existing, outbound_messages=[], duplicate=True)

    if existing is not None:
        # Le message avait été enregistré mais le serveur a redémarré avant la
        # réponse : reprendre le traitement au lieu de laisser le commerçant
        # sans réponse. Le statut PROCESSED reste la garde contre les doublons.
        logger.info("Resuming previously received message: %s", payload.external_message_id)
        inbound = existing
    else:
        raw_payload = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False)
        inbound = persist_inbound_message(
            db,
            conversation=conversation,
            body_text=payload.text,
            message_type=payload.message_type,
            external_message_id=payload.external_message_id,
            media_id=payload.media_id,
            media_mime_type=payload.media_mime_type,
            raw_payload=raw_payload,
        )

    outbound_messages: list[Message] = []
    text = _normalize_text(payload.text)
    new_state = ConversationState.IDLE

    try:
        if _user is not None and not _user.is_active:
            logger.warning(
                "Inbound WhatsApp blocked for inactive account: user_id=%s wa_id=%s",
                _user.id,
                mask_phone_value(wa_id),
            )
            reply = await _reply(
                db,
                provider,
                conversation,
                wa_id,
                "Votre compte BizSense est actuellement suspendu. "
                "Contactez le support pour réactiver l'accès.",
            )
            outbound_messages.append(reply)
            mark_inbound_processed(db, inbound)
            set_conversation_state(db, conversation, ConversationState.IDLE)
            db.commit()
            db.refresh(conversation)
            db.refresh(inbound)
            db.refresh(reply)
            return ProcessingResult(
                conversation=conversation,
                inbound_message=inbound,
                outbound_messages=outbound_messages,
            )

        if linked_now is not None:
            reply = await _reply(
                db,
                provider,
                conversation,
                wa_id,
                "Compte lié ✅\n\nCe numéro WhatsApp est maintenant associé à votre commerce. "
                "Vous pouvez enregistrer une vente, une dépense ou poser une question.",
            )
            outbound_messages.append(reply)
            mark_inbound_processed(db, inbound)
            set_conversation_state(db, conversation, ConversationState.IDLE)
            db.commit()
            db.refresh(conversation)
            db.refresh(inbound)
            db.refresh(reply)
            return ProcessingResult(
                conversation=conversation,
                inbound_message=inbound,
                outbound_messages=outbound_messages,
            )
        if link_error is not None:
            reply = await _reply(
                db,
                provider,
                conversation,
                wa_id,
                f"{link_error} Générez un nouveau code depuis votre compte Web, "
                "puis envoyez : lier VOTRE-CODE. Rien n'a été associé.",
            )
            outbound_messages.append(reply)
            mark_inbound_processed(db, inbound)
            set_conversation_state(db, conversation, ConversationState.IDLE)
            db.commit()
            db.refresh(conversation)
            db.refresh(inbound)
            db.refresh(reply)
            return ProcessingResult(
                conversation=conversation,
                inbound_message=inbound,
                outbound_messages=outbound_messages,
            )

        first_contact = _is_first_contact(db, conversation, inbound)
        if first_contact:
            _display_name = getattr(_user, "display_name", None) if _user is not None else None
            welcome = await _reply(db, provider, conversation, wa_id, welcome_message_for(_display_name))
            outbound_messages.append(welcome)

        should_process = (not first_contact) or _should_process_after_welcome(text, payload)

        audio_error: str | None = None
        if should_process:
            # Audio: transcribe, then reuse the normal text pipeline. Never record before confirmation.
            if payload.message_type == MessageType.AUDIO:
                transcribed_text, audio_error = await _transcribe_audio_message(
                    payload,
                    transcription_provider,
                    audio_bytes_override=audio_bytes_override,
                    language=_transcription_language_hint(
                        _user.preferred_locale if _user else None
                    ),
                    db=db,
                    merchant_id=conversation.business_id,
                    user_id=_user.id if _user else None,
                    channel=conversation.channel,
                    correlation_id=inbound.external_message_id or inbound.id,
                )
                if audio_error:
                    reply = await _reply(db, provider, conversation, wa_id, audio_error)
                    outbound_messages.append(reply)
                else:
                    # La transcription brute reste visible dans l'historique.
                    inbound.transcription_text = transcribed_text
                    # Le pipeline travaille sur une version légèrement normalisée,
                    # sans jamais inventer ni corriger de valeur financière.
                    text = _normalize_text(_normalize_voice_transcript(transcribed_text))
                    db.flush()
            if not (payload.message_type == MessageType.AUDIO and audio_error is not None):
                turn_messages, new_state = await _handle_turn(
                    db,
                    provider=provider,
                    conversation=conversation,
                    wa_id=wa_id,
                    text=text,
                    inbound=inbound,
                    sale_extraction_provider=sale_extraction_provider,
                    financial_analysis_provider=financial_analysis_provider,
                    user=_user,
                )
                outbound_messages.extend(turn_messages)

        mark_inbound_processed(db, inbound)
        set_conversation_state(db, conversation, new_state)
        db.commit()

        db.refresh(conversation)
        db.refresh(inbound)
        for msg in outbound_messages:
            db.refresh(msg)
        return ProcessingResult(conversation=conversation, inbound_message=inbound, outbound_messages=outbound_messages)

    except Exception:
        db.rollback()
        logger.exception("Failed to process inbound message")
        raise