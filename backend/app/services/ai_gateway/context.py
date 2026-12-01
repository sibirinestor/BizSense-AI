"""Contexte d'appel IA, isolé par tâche via :mod:`contextvars`.

Les adaptateurs de fournisseurs n'ont pas de paramètre ``db`` : la session est
liée par ``bind_ai_db`` dans la couche service, puis lue par la passerelle via
``get_ai_db``. Les jetons contextvars permettent de restaurer exactement
l'état précédent, y compris lorsque plusieurs requêtes sont concurrentes.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass


@dataclass(frozen=True)
class AIContext:
    """Métadonnées non sensibles jointes à un appel IA."""

    merchant_id: str | None = None
    user_id: str | None = None
    feature: str = "unknown"
    call_type: str = "llm"  # llm | stt | tts
    channel: str | None = None
    correlation_id: str | None = None
    source_message_id: str | None = None


_ai_context_var: ContextVar[AIContext] = ContextVar("ai_context", default=AIContext())
_ai_db_var: ContextVar[object | None] = ContextVar("ai_db", default=None)


def set_ai_context(ctx: AIContext) -> Token[AIContext]:
    """Installe le contexte IA et renvoie un jeton de restauration."""
    return _ai_context_var.set(ctx)


def reset_ai_context(token: Token[AIContext]) -> None:
    """Restaure le contexte IA précédent."""
    _ai_context_var.reset(token)


def get_ai_context() -> AIContext:
    """Retourne le contexte IA de la tâche courante."""
    return _ai_context_var.get()


def bind_ai_db(db: object | None) -> Token[object | None]:
    """Liaison contextuelle de la session DB utilisée pour quotas/usages."""
    return _ai_db_var.set(db)


def reset_ai_db(token: Token[object | None]) -> None:
    """Restaure la session DB précédemment liée."""
    _ai_db_var.reset(token)


def get_ai_db() -> object | None:
    """Retourne la session DB liée à la tâche courante (ou ``None``)."""
    return _ai_db_var.get()
