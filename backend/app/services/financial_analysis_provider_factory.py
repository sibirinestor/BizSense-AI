"""Factory générique du provider d'analyse financière.

Le futur service d'orchestration importe uniquement ce module. Ajouter ou
remplacer un fournisseur ne nécessite donc aucune modification de ce service.
"""

from __future__ import annotations

import math
from urllib.parse import urlparse

import httpx

from app.core.config import Settings, get_settings
from app.schemas.financial_analysis import FinancialSnapshot
from app.services.financial_analysis_provider import (
    FinancialAnalysisConfigurationError,
    FinancialAnalysisDisabled,
    FinancialAnalysisProvider,
    FinancialAnalysisResult,
)
from app.services.providers.rodium_financial_provider import (
    RodiumFinancialAnalysisProvider,
)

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

    return RodiumFinancialAnalysisProvider(
        api_key=api_key,
        api_url=api_url,
        model=model,
        timeout_seconds=timeout_seconds,
        max_output_tokens=max_output_tokens,
        json_mode=bool(cfg.rodium_json_mode),
        token_parameter=token_parameter,
        transport=transport,
    )
