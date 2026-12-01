"""Erreurs contrôlées de la passerelle IA.

Aucune de ces erreurs n'inclut le corps de requête, le prompt, les en-têtes
d'autorisation ou la réponse brute du fournisseur.
"""

from __future__ import annotations


class AIGatewayError(RuntimeError):
    """Base des erreurs décidées par la passerelle, avant ou après l'appel."""

    code = "gateway_error"


class AIRequestRejected(AIGatewayError):
    """Requête refusée par une politique locale (modèle, taille, quota)."""

    code = "request_rejected"


class AIProviderUnavailable(AIGatewayError):
    """Fournisseur indisponible ; aucun retry n'est tenté par la passerelle."""

    code = "provider_unavailable"


class AIQuotaExceeded(AIGatewayError):
    """Quota local épuisé.

    La classe canonique vit dans ``app.services.ai_usage_service`` ; cet alias
    permet à la passerelle de fonctionner même si ce module n'est pas encore
    chargé. Les deux classes portent le même code et sont traitées de la même
    façon (aucun appel réseau).
    """

    code = "quota_exceeded"
