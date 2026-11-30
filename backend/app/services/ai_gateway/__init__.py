"""Passerelle IA centralisée.

Tous les appels HTTP vers un fournisseur IA passent par
:func:`app.services.ai_gateway.gateway.execute_http_call`. Aucun modèle n'est
activé automatiquement : la liste blanche et le registre sont pilotés par la
configuration explicite du déploiement.
"""

from app.services.ai_gateway.context import (
    AIContext,
    bind_ai_db,
    get_ai_context,
    get_ai_db,
    reset_ai_context,
    reset_ai_db,
    set_ai_context,
)
from app.services.ai_gateway.errors import (
    AIGatewayError,
    AIProviderUnavailable,
    AIQuotaExceeded,
    AIRequestRejected,
)

__all__ = [
    "AIContext",
    "AIGatewayError",
    "AIProviderUnavailable",
    "AIQuotaExceeded",
    "AIRequestRejected",
    "bind_ai_db",
    "get_ai_context",
    "get_ai_db",
    "reset_ai_context",
    "reset_ai_db",
    "set_ai_context",
]
