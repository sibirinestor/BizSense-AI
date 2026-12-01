"""Point de passage unique de tous les appels HTTP IA.

Une seule requête httpx est effectuée, sans retry. La passerelle réserve le
quota par fonctionnalité ET le quota global avant l'appel, borne l'entrée,
vérifie la liste blanche, mesure la latence, relève uniquement les compteurs
d'usage et ``x-request-id``, estime le coût puis enregistre l'usage. Jamais le
prompt, le corps ou un secret n'est journalisé.
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from time import perf_counter
from typing import Any, Iterator

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.ai_gateway.context import AIContext, get_ai_context, get_ai_db
from app.services.ai_gateway.contracts import (
    FEATURE_ANALYZE_FINANCIAL_SNAPSHOT,
    FEATURE_EXTRACT_SALE,
    FEATURE_TRANSCRIBE_AUDIO,
    FEATURE_UNDERSTAND_MESSAGE,
    UsageMetadata,
    complete_usage_metadata,
    extract_request_id,
    has_reported_tokens,
)
from app.services.ai_gateway.errors import (
    AIProviderUnavailable,  # noqa: F401 - API publique de la passerelle
    AIQuotaExceeded,  # noqa: F401 - réexporté pour les appelants
    AIRequestRejected,
)
from app.services.ai_gateway.registry import model_is_allowed, model_publisher

try:
    from app.services.ai_usage_service import GLOBAL_QUOTA_FEATURE
except ImportError:  # service livré par une autre mission
    GLOBAL_QUOTA_FEATURE = "__all__"

logger = logging.getLogger(__name__)

# Aucun timeout global de 30 s : chaque fonctionnalité lit son propre réglage.
_TIMEOUT_SETTINGS: dict[str, tuple[str, float]] = {
    FEATURE_ANALYZE_FINANCIAL_SNAPSHOT: ("rodium_timeout_seconds", 90.0),
    FEATURE_UNDERSTAND_MESSAGE: ("rodium_fast_timeout_seconds", 25.0),
    FEATURE_EXTRACT_SALE: ("rodium_fast_timeout_seconds", 25.0),
    FEATURE_TRANSCRIBE_AUDIO: ("transcription_timeout_seconds", 60.0),
}


def feature_timeout(feature: str, fallback: float | None = None) -> float:
    """Délai applicable à une fonctionnalité, avec plancher d'une seconde.

    Les réglages sont lus avec ``getattr`` : une configuration partielle ne
    fait jamais échouer la passerelle. ``fallback`` n'est utilisé que si ni le
    réglage de la fonctionnalité ni sa valeur par défaut ne sont disponibles.
    """
    setting_name, default = _TIMEOUT_SETTINGS.get((feature or "").strip(), ("", 1.0))
    settings = get_settings()
    value = getattr(settings, setting_name, None) if setting_name else None
    if value is None:
        value = fallback if fallback is not None else default
    if value is None:
        value = 1.0
    try:
        return max(1.0, float(value))
    except (TypeError, ValueError):
        return 1.0


class _NoOpUsageService:
    """Comportement sûr quand aucune session DB n'est liée ou service absent."""

    @staticmethod
    def reserve_quota(db: object, *, merchant_id: str | None, feature: str, amount: int = 1) -> object | None:
        return None

    @staticmethod
    def release_quota(db: object, quota: object, amount: int = 1) -> None:
        return None

    @staticmethod
    def estimate_cost(
        db: object,
        *,
        provider: str,
        model: str,
        input_tokens: int | None,
        output_tokens: int | None,
        cached_tokens: int | None = None,
    ) -> tuple[None, None]:
        return None, None

    @staticmethod
    def record_usage(db: object, **kwargs: Any) -> object | None:
        return None


_NOOP_USAGE_SERVICE = _NoOpUsageService()


def _usage_service(db: object | None) -> object:
    if db is None:
        return _NOOP_USAGE_SERVICE
    try:
        from app.services import ai_usage_service

        return ai_usage_service
    except ImportError:  # service livré par une autre mission
        return _NOOP_USAGE_SERVICE


def _call_usage(db: object | None, name: str, *args: Any, **kwargs: Any) -> Any:
    service = _usage_service(db)
    function = getattr(service, name, None)
    if function is None:
        function = getattr(_NOOP_USAGE_SERVICE, name)
    return function(*args, **kwargs)


@contextmanager
def _accounting_scope(db: object | None) -> Iterator[Session | None]:
    """Session courte et indépendante pour les quotas et l'usage.

    La comptabilité IA ne doit dépendre ni du succès ni du rollback de la
    transaction métier : un appel fournisseur déjà payé ne peut pas disparaître
    parce qu'une écriture commerciale échoue ensuite. Les réservations sont donc
    commitées avant l'appel réseau, ce qui libère aussi le verrou de ligne
    pendant l'attente HTTP.

    ``db=None`` (tests, appels système) conserve le comportement sans base.
    """
    if db is None:
        yield None
        return

    bind = db.get_bind()
    engine = getattr(bind, "engine", bind)
    session = Session(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _commit(session: Session | None) -> None:
    if session is not None:
        session.commit()


# Proxies stables : les tests et les autres services peuvent les remplacer sans
# dépendre du module ai_usage_service (encore en cours d'implémentation).
def reserve_quota(db: object | None, *, merchant_id: str | None, feature: str, amount: int = 1) -> object | None:
    return _call_usage(
        db, "reserve_quota", db, merchant_id=merchant_id, feature=feature, amount=amount
    )


def release_quota(db: object | None, quota: object | None, amount: int = 1) -> None:
    if quota is None:
        return
    _call_usage(db, "release_quota", db, quota, amount=amount)


def estimate_cost(
    db: object | None,
    *,
    provider: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    cached_tokens: int | None = None,
) -> tuple[Any, Any]:
    return _call_usage(
        db,
        "estimate_cost",
        db,
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
    )


def record_usage(db: object | None, **kwargs: Any) -> object | None:
    return _call_usage(db, "record_usage", db, **kwargs)


def _input_size_chars(json_payload: Any, data: Any, files: Any) -> int:
    total = 0
    if json_payload is not None:
        try:
            total += len(json.dumps(json_payload, ensure_ascii=False, default=str))
        except (TypeError, ValueError):
            total += len(str(json_payload))
    if data:
        for value in data.values():
            if isinstance(value, bytes):
                total += len(value)
            else:
                total += len(str(value))
    # Les fichiers sont des octets audio : ils ne sont pas comptés en caractères.
    return total


def _enforce_input_limit(json_payload: Any, data: Any, files: Any) -> None:
    settings = get_settings()
    limit = int(getattr(settings, "ai_gateway_max_input_chars", 0) or 0)
    if limit <= 0:
        return
    if _input_size_chars(json_payload, data, files) > limit:
        raise AIRequestRejected(f"AI input exceeds the configured limit ({limit} chars)")


def _latency_ms(started: float) -> int:
    return max(0, int((perf_counter() - started) * 1000))


def _is_quota_exceeded(exc: BaseException) -> bool:
    """Reconnaît l'erreur canonique et l'alias de la passerelle."""
    return isinstance(exc, AIQuotaExceeded) or getattr(exc, "code", None) == "quota_exceeded"


def _token_measurement(usage: UsageMetadata) -> str:
    if usage.tokens_are_estimated:
        return "estimated"
    if has_reported_tokens(usage):
        return "reported"
    return "unavailable"


def _cost_kind(estimated_cost: Any, actual_cost: Any = None) -> str:
    """``actual`` uniquement si le fournisseur déclare lui-même le montant."""
    if actual_cost is not None:
        return "actual"
    return "estimated" if estimated_cost is not None else "unavailable"


def _record(
    *,
    db: object | None,
    ctx: AIContext,
    feature: str,
    call_type: str,
    provider: str,
    model: str,
    status: str,
    latency_ms: int,
    usage: UsageMetadata,
    request_id: str | None,
    estimated_cost: Any,
    currency: Any,
    actual_cost: Any = None,
    actual_currency: Any = None,
) -> None:
    """Écrit l'usage dans une transaction courte, indépendante du métier.

    Une erreur de persistance est journalisée sans invalider la réponse déjà
    payée : rejouer l'appel coûterait deux fois. Aucun contenu n'est journalisé.
    """
    token_measurement = _token_measurement(usage)
    cost_kind = _cost_kind(estimated_cost, actual_cost)
    record_currency = actual_currency if actual_cost is not None else currency
    try:
        with _accounting_scope(db) as accounting:
            record_usage(
                accounting,
                provider=provider,
                access_provider=provider,
                model=model,
                model_provider=model_publisher(model),
                merchant_id=ctx.merchant_id,
                user_id=ctx.user_id,
                feature=feature,
                call_type=call_type,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                total_tokens=usage.total_tokens,
                cached_tokens=usage.cached_tokens,
                estimated_cost=estimated_cost,
                currency=record_currency,
                latency_ms=latency_ms,
                status=status,
                measurement=cost_kind,  # miroir de cost_kind
                token_measurement=token_measurement,
                cost_kind=cost_kind,
                actual_cost=actual_cost,
                billing_reference=request_id if actual_cost is not None else None,
                provider_request_id=request_id,
                correlation_id=ctx.correlation_id,
            )
            _commit(accounting)
    except Exception:  # pragma: no cover - panne DB rare, jamais de retry
        logger.exception(
            "ai_gateway.usage_persist_failed",
            extra={"feature": feature, "provider": provider, "model": model},
        )
    logger.debug(
        "ai_gateway.call",
        extra={
            "provider": provider,
            "model": model,
            "feature": feature,
            "call_type": call_type,
            "status": status,
            "latency_ms": latency_ms,
            "provider_request_id": request_id,
            "token_measurement": token_measurement,
            "cost_kind": cost_kind,
        },
    )


def _estimate(
    db: object | None, *, provider: str, model: str, usage: UsageMetadata
) -> tuple[Any, Any]:
    if (
        usage.input_tokens is None
        and usage.output_tokens is None
        and usage.total_tokens is None
    ):
        return None, None
    with _accounting_scope(db) as accounting:
        return estimate_cost(
            accounting,
            provider=provider,
            model=model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_tokens=usage.cached_tokens,
        )


async def execute_http_call(
    *,
    method: str,
    url: str,
    headers: dict,
    json_payload: Any = None,
    data: Any = None,
    files: Any = None,
    timeout_seconds: float | None = None,
    transport: Any = None,
    provider: str,
    model: str,
    feature: str | None = None,
    call_type: str | None = None,
    context: AIContext | None = None,
    extract_usage: bool = True,
) -> httpx.Response:
    """Effectue un unique appel fournisseur, sous quotas et sous politique.

    Deux réservations sont effectuées dans une transaction comptable courte
    puis commitées avant l'appel réseau : le quota (marchand, fonctionnalité)
    et le quota global ``AIQuota(merchant_id="", feature="__all__")``. Le
    verrou de ligne n'est donc pas conservé pendant l'attente HTTP, et un
    rollback métier ultérieur n'efface ni la réservation ni l'usage.

    Toute réservation incomplète est libérée, y compris sur une erreur non
    liée au quota. En cas de timeout, le résultat est incertain : l'usage est
    enregistré avec le statut ``unknown_after_call`` et les deux réservations
    sont conservées (aucun retry). Pour une erreur réseau avant réponse, le
    statut est ``failed`` et les deux réservations sont libérées.
    """
    ctx = context if context is not None else get_ai_context()
    db = get_ai_db()
    effective_feature = (feature or ctx.feature or "unknown").strip()
    effective_call_type = (call_type or ctx.call_type or "llm").strip()
    timeout = (
        timeout_seconds if timeout_seconds is not None else feature_timeout(effective_feature)
    )

    if not model_is_allowed(provider, model):
        # Aucun appel réseau, aucune réservation : refus de politique locale.
        raise AIRequestRejected("AI model is not allowed by the gateway configuration")
    _enforce_input_limit(json_payload, data, files)

    with _accounting_scope(db) as reservation_db:
        quota = reserve_quota(
            reservation_db, merchant_id=ctx.merchant_id, feature=effective_feature, amount=1
        )
        try:
            global_quota = reserve_quota(
                reservation_db, merchant_id=None, feature=GLOBAL_QUOTA_FEATURE, amount=1
            )
        except Exception:
            # Toute réservation incomplète est rendue, quelle que soit la
            # cause (plafond, erreur DB, conflit de verrou).
            try:
                release_quota(reservation_db, quota, amount=1)
                _commit(reservation_db)
            except Exception:  # pragma: no cover - libération best effort
                logger.exception("ai_gateway.quota_release_failed")
            raise
        _commit(reservation_db)
    reserved = (quota, global_quota)

    empty_usage = UsageMetadata()
    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            response = await client.request(
                method,
                url,
                headers=headers,
                json=json_payload,
                data=data,
                files=files,
            )
    except httpx.TimeoutException:
        # Le fournisseur a pu traiter la requête : on conserve les deux quotas.
        _record(
            db=db,
            ctx=ctx,
            feature=effective_feature,
            call_type=effective_call_type,
            provider=provider,
            model=model,
            status="unknown_after_call",
            latency_ms=_latency_ms(started),
            usage=empty_usage,
            request_id=None,
            estimated_cost=None,
            currency=None,
        )
        raise
    except Exception as exc:
        # ConnectError, ReadError, etc. : aucun résultat exploitable, on libère.
        if isinstance(exc, httpx.HTTPError) or isinstance(exc, OSError):
            latency_ms = _latency_ms(started)
            try:
                with _accounting_scope(db) as accounting:
                    for reserved_quota in reserved:
                        release_quota(accounting, reserved_quota, amount=1)
                    _commit(accounting)
            except Exception:  # pragma: no cover - libération best effort
                logger.exception("ai_gateway.quota_release_failed")
            _record(
                db=db,
                ctx=ctx,
                feature=effective_feature,
                call_type=effective_call_type,
                provider=provider,
                model=model,
                status="failed",
                latency_ms=latency_ms,
                usage=empty_usage,
                request_id=None,
                estimated_cost=None,
                currency=None,
            )
        raise

    latency_ms = _latency_ms(started)
    usage = complete_usage_metadata(
        response, json_payload=json_payload, data=data, extract_usage=extract_usage
    )
    request_id = extract_request_id(response)
    estimated_cost, currency = _estimate(
        db, provider=provider, model=model, usage=usage
    )
    actual_cost = usage.reported_cost
    actual_currency = usage.reported_cost_currency
    status = "success" if 200 <= response.status_code < 300 else "failed"
    _record(
        db=db,
        ctx=ctx,
        feature=effective_feature,
        call_type=effective_call_type,
        provider=provider,
        model=model,
        status=status,
        latency_ms=latency_ms,
        usage=usage,
        request_id=request_id,
        estimated_cost=estimated_cost,
        currency=currency,
        actual_cost=actual_cost,
        actual_currency=actual_currency,
    )
    return response
