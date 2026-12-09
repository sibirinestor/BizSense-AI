"""Orchestration d'un tour : plan Claude → outils backend → réponse validée.

Le planificateur est optionnel et contrôlé par ``CONVERSATION_PLANNER_PROVIDER``.
Tant qu'il est désactivé, ou en cas d'échec, la fonction renvoie ``None`` et le
pipeline déterministe existant reprend la main sans aucune régression.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.conversation import Conversation, Message
from app.models.enums import MessageDirection
from app.models.merchant import User
from app.services.answer_composer import (
    AnswerComposerError,
    answer_is_grounded,
    build_answer_composer,
    render_fallback,
)
from app.services.conversation_planner import (
    WRITE_INTENTS,
    ConversationPlannerError,
    build_conversation_planner,
)
from app.services.conversation_tools import (
    ToolValidationError,
    execute_tool_calls,
)

logger = logging.getLogger(__name__)

OUT_OF_SCOPE_MESSAGE = (
    "Je suis là pour t'aider sur la gestion de ton commerce : ventes, dépenses, "
    "trésorerie, crédits clients et stock. Pose-moi une question dans ce cadre."
)

_MAX_MESSAGE_CHARS = 500


def _recent_context(
    db: Session,
    *,
    conversation: Conversation,
    exclude_message_id: str | None,
    limit: int,
) -> list[dict[str, str]]:
    """Fenêtre d'historique bornée, limitée à cette conversation."""
    if limit <= 0:
        return []
    rows = list(
        db.execute(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at.desc())
            .limit(limit + 1)
        )
        .scalars()
        .all()
    )
    history: list[dict[str, str]] = []
    for message in rows:
        if exclude_message_id and message.id == exclude_message_id:
            continue
        text = (message.transcription_text or message.body_text or "").strip()
        if not text:
            continue
        history.append(
            {
                "role": "user"
                if message.direction == MessageDirection.INBOUND
                else "assistant",
                "text": text[:_MAX_MESSAGE_CHARS],
            }
        )
        if len(history) >= limit:
            break
    history.reverse()
    return history


async def run_conversation_planner(
    db: Session,
    *,
    business_id: str,
    conversation: Conversation,
    text: str,
    locale: str,
    user: User | None,
    correlation_id: str | None,
    source_message_id: str | None,
) -> str | None:
    """Exécute le tour planifié, ou ``None`` pour laisser le déterministe agir."""
    settings = get_settings()
    planner = build_conversation_planner(settings)
    if planner is None:
        return None

    context = _recent_context(
        db,
        conversation=conversation,
        exclude_message_id=source_message_id,
        limit=settings.conversation_history_max_messages,
    )
    # Business Context Engine : profil + produits bornés du seul commerce
    # courant, partagé entre WhatsApp et web. Best-effort : ne casse jamais un
    # tour, et le budget d'entrée reste partagé avec l'historique.
    business_context: dict[str, Any] = {}
    try:
        from app.services.business_context_service import (
            MAX_CONTEXT_CHARS,
            build_business_context,
        )

        history_chars = sum(len(str(item.get("text") or "")) for item in context)
        source_chars = len((text or "").strip())
        budget = settings.conversation_planner_max_input_chars - (
            history_chars + source_chars + 600
        )
        if budget > 0:
            business_context = build_business_context(
                db,
                business_id=business_id,
                max_chars=min(MAX_CONTEXT_CHARS, budget),
            )
    except Exception as exc:  # noqa: BLE001 - contexte facultatif, jamais bloquant
        logger.warning("business_context_retrieve_failed (%s)", type(exc).__name__)
    try:
        plan = await planner.plan(
            db=db,
            text=text,
            context=context,
            locale=locale,
            business_context=business_context,
            merchant_id=business_id,
            user_id=user.id if user else None,
            channel=conversation.channel,
            correlation_id=correlation_id,
            source_message_id=source_message_id,
        )
    except ConversationPlannerError as exc:
        logger.info("conversation_plan_fallback (%s)", type(exc).__name__)
        return None

    # Une opération financière reste entièrement gérée par le flux déterministe
    # (aperçu + confirmation explicite). Le plan ne sert qu'à la compréhension.
    if plan.intent in WRITE_INTENTS:
        return None
    if plan.intent == "out_of_scope":
        return OUT_OF_SCOPE_MESSAGE
    if plan.needs_clarification:
        return plan.clarification_question
    if not plan.tool_calls:
        return None

    try:
        results = execute_tool_calls(
            db,
            business_id=business_id,
            calls=plan.tool_calls,
            max_calls=settings.conversation_planner_max_tool_calls,
        )
    except ToolValidationError as exc:
        logger.info("conversation_tools_rejected (%s)", type(exc).__name__)
        return None

    if not any(result.get("ok") for result in results):
        return None

    # Mode court : le template déterministe suffit et évite un second appel LLM.
    # Le rédacteur n'est sollicité que pour une analyse approfondie.
    if plan.response_mode == "analysis":
        composer = build_answer_composer(settings)
        if composer is not None:
            try:
                answer = await composer.compose(
                    db=db,
                    text=text,
                    tool_results=results,
                    locale=locale,
                    merchant_id=business_id,
                    user_id=user.id if user else None,
                    channel=conversation.channel,
                    correlation_id=correlation_id,
                    source_message_id=source_message_id,
                )
                if answer_is_grounded(answer, results):
                    return answer
                # Une seule reprise, avec une consigne renforcée : le contrôle
                # d'ancrage reste le juge final, aucune donnée n'est acceptée
                # parce que le modèle l'affirme deux fois.
                logger.warning("answer_composer_rejected_ungrounded")
                retry = await composer.compose(
                    db=db,
                    text=text,
                    tool_results=results,
                    locale=locale,
                    merchant_id=business_id,
                    user_id=user.id if user else None,
                    channel=conversation.channel,
                    correlation_id=correlation_id,
                    source_message_id=source_message_id,
                    strict=True,
                )
            except AnswerComposerError as exc:
                logger.info("answer_composer_fallback (%s)", type(exc).__name__)
            else:
                if answer_is_grounded(retry, results):
                    return retry
                logger.warning("answer_composer_rejected_ungrounded_after_retry")

    return render_fallback(results)
