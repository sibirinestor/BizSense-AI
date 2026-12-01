"""Factory générique du provider d'analyse financière.

Le futur service d'orchestration importe uniquement ce module. Ajouter ou
remplacer un fournisseur ne nécessite donc aucune modification de ce service.
"""

from __future__ import annotations

import logging
import math
from urllib.parse import urlparse

import httpx

from app.core.config import Settings, get_settings
from app.schemas.financial_analysis import FinancialSnapshot
from app.services.financial_analysis_provider import (
    FinancialAnalysisAuthenticationError,
    FinancialAnalysisConfigurationError,
    FinancialAnalysisDisabled,
    FinancialAnalysisPaymentRequired,
    FinancialAnalysisProvider,
    FinancialAnalysisResult,
    FinancialAnalysisRateLimited,
    FinancialAnalysisTimeout,
    FinancialAnalysisUnavailable,
)
from app.services.providers.rodium_financial_provider import (
    RodiumFinancialAnalysisProvider,
)

logger = logging.getLogger(__name__)

DEFAULT_RODIUM_API_URL = "https://api.rodiumai.io/v1"
_ALLOWED_PROVIDERS = {"none", "rodium"}
_ALLOWED_TOKEN_PARAMETERS = {"max_tokens", "max_completion_tokens"}


class _DisabledFinancialAnalysisProvider:
    """Provider `none` : aucune requête réseau, erreur explicite et sûre."""

    name = "none"

    async def analyze(self, snapshot: FinancialSnapshot) -> FinancialAnalysisResult:
        raise FinancialAnalysisDisabled(
            "Le service d'analyse financière n'est pas configuré "
            "(FINANCIAL_ANALYSIS_PROVIDER=none). Les calculs financiers restent disponibles."
        )


class _FallbackFinancialAnalysisProvider:
    """Essaie les modèles dans l'ordre, un seul appel chacun.

    Le repli n'a lieu que sur une indisponibilité générique du modèle. Les
    limites (429), paiements insuffisants (402), authentifications, timeouts et
    réponses invalides sont terminaux : aucun second appel, afin de ne jamais
    contourner un quota ni répéter un appel dont l'issue est incertaine (D3, D12).
    """

    name = "rodium"

    def __init__(self, providers: list[RodiumFinancialAnalysisProvider]) -> None:
        self._providers = providers

    async def analyze(self, snapshot: FinancialSnapshot) -> FinancialAnalysisResult:
        for provider in self._providers[:-1]:
            try:
                return await provider.analyze(snapshot)
            except (
                FinancialAnalysisTimeout,
                FinancialAnalysisAuthenticationError,
                FinancialAnalysisRateLimited,
                FinancialAnalysisPaymentRequired,
            ):
                raise
            except FinancialAnalysisUnavailable as exc:
                logger.warning("Financial analysis falls back to next model (%s)", exc.code)
        return await self._providers[-1].analyze(snapshot)


def build_financial_analysis_provider(
    settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FinancialAnalysisProvider:
    """Construit le provider configuré, ou un provider désactivé explicite.

    ``transport`` est réservé aux tests : il permet d'injecter un transport
    httpx simulé sans jamais effectuer d'appel réseau réel.
    """
    cfg = settings or get_settings()
    provider_name = (cfg.financial_analysis_provider or "none").strip().lower()

    if provider_name in {"", "none"}:
        return _DisabledFinancialAnalysisProvider()

    if provider_name not in _ALLOWED_PROVIDERS:
        raise FinancialAnalysisConfigurationError(
            "FINANCIAL_ANALYSIS_PROVIDER must be 'none' or 'rodium'."
        )

    api_key = (cfg.rodium_api_key or "").strip()
    if not api_key:
        raise FinancialAnalysisConfigurationError(
            "RODIUM_API_KEY is required when FINANCIAL_ANALYSIS_PROVIDER=rodium."
        )

    model = (cfg.rodium_model or "").strip()
    if not model:
        raise FinancialAnalysisConfigurationError(
            "RODIUM_MODEL is required when FINANCIAL_ANALYSIS_PROVIDER=rodium."
        )

    api_url = (cfg.rodium_api_url or DEFAULT_RODIUM_API_URL).strip().rstrip("/")
    parsed_url = urlparse(api_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise FinancialAnalysisConfigurationError(
            "RODIUM_API_URL must be a valid http(s) URL."
        )

    timeout_seconds = float(cfg.rodium_timeout_seconds)
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise FinancialAnalysisConfigurationError(
            "RODIUM_TIMEOUT_SECONDS must be a positive number."
        )

    max_output_tokens = int(cfg.rodium_max_output_tokens)
    if max_output_tokens <= 0:
        raise FinancialAnalysisConfigurationError(
            "RODIUM_MAX_OUTPUT_TOKENS must be a positive integer."
        )

    token_parameter = (cfg.rodium_token_parameter or "max_tokens").strip().lower()
    if token_parameter not in _ALLOWED_TOKEN_PARAMETERS:
        raise FinancialAnalysisConfigurationError(
            "RODIUM_TOKEN_PARAMETER must be 'max_tokens' or "
            "'max_completion_tokens'."
        )

    models = [model]
    for name in (getattr(cfg, "rodium_fallback_models", "") or "").split(","):
        if name.strip() and name.strip() not in models:
            models.append(name.strip())

    providers = [
        RodiumFinancialAnalysisProvider(
            api_key=api_key,
            api_url=api_url,
            model=candidate,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
            json_mode=bool(cfg.rodium_json_mode),
            token_parameter=token_parameter,
            transport=transport,
        )
        for candidate in models
    ]
    if len(providers) == 1:
        return providers[0]
    return _FallbackFinancialAnalysisProvider(providers)
