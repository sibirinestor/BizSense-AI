"""Point de passage unique de tous les appels HTTP IA.

Une seule requête httpx est effectuée, sans retry. La passerelle réserve le
quota par fonctionnalité ET le quota global avant l'appel, borne l'entrée,
vérifie la liste blanche, mesure la latence, relève uniquement les compteurs
d'usage et ``x-request-id``, estime le coût puis enregistre l'usage. Jamais le
prompt, le corps ou un secret n'est journalisé.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from contextlib import contextmanager
from time import perf_counter
from typing import Any, Iterator

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.ai_gateway.context import AIContext, get_ai_context, get_ai_db
from app.services import ai_budget_service as _ai_budgets
from app.services.ai_gateway.contracts import (
    FEATURE_ANALYZE_FINANCIAL_SNAPSHOT,
    FEATURE_CONVERSATION_COMPOSE,
    FEATURE_CONVERSATION_PLAN,
    FEATURE_EXTRACT_SALE,
    FEATURE_TRANSCRIBE_AUDIO,
    FEATURE_UNDERSTAND_MESSAGE,
    UsageMetadata,
    complete_usage_metadata,
    extract_request_id,
    has_reported_tokens,
    estimate_input_tokens,
)
from app.services.ai_gateway.errors import (
    AIProviderUnavailable,  # noqa: F401 - API publique de la passerelle
    AIQuotaExceeded,  # noqa: F401 - réexporté pour les appelants
    AIRequestRejected,
)
from app.services.ai_gateway.registry import (
    model_allowed_for_feature,
    model_is_allowed,
    model_publisher,
)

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
    FEATURE_CONVERSATION_PLAN: ("conversation_planner_timeout_seconds", 20.0),
    FEATURE_CONVERSATION_COMPOSE: ("conversation_composer_timeout_seconds", 15.0),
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
        duration_seconds: Any = None,
    ) -> tuple[None, None]:
        return None, None

    @staticmethod
    def record_usage(db: object, **kwargs: Any) -> object | None:
        return None

    @staticmethod
    def update_usage_record(db: object, record_id: str, **kwargs: Any) -> object | None:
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
    duration_seconds: Any = None,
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
        duration_seconds=duration_seconds,
    )


def record_usage(db: object | None, **kwargs: Any) -> object | None:
    return _call_usage(db, "record_usage", db, **kwargs)


def update_usage_record(db: object | None, record_id: str | None, **kwargs: Any) -> object | None:
    if not record_id:
        return None
    return _call_usage(db, "update_usage_record", db, record_id, **kwargs)


def connect_timeout_seconds() -> float:
    """Délai de connexion passerelle (valeur initiale de développement D11)."""
    try:
        value = float(getattr(get_settings(), "ai_gateway_connect_timeout_seconds", 5.0) or 5.0)
    except (TypeError, ValueError):
        return 5.0
    return max(0.1, value)


def _http_timeout(total_seconds: float) -> httpx.Timeout:
    """Timeout httpx décomposé : connexion bornée, lecture par fonctionnalité.

    Le délai total d'une fonctionnalité borne la lecture/écriture ; la
    connexion (et l'attente de connexion du pool) est plafonnée au réglage
    ``ai_gateway_connect_timeout_seconds`` sans jamais dépasser le total.
    """
    total = max(0.1, float(total_seconds))
    connect = min(connect_timeout_seconds(), total)
    return httpx.Timeout(connect=connect, read=total, write=total, pool=connect)


def _text_value_chars(value: Any, *, key: str | None = None) -> int:
    """Compte les caractères textuels d'une valeur, jamais sa syntaxe JSON.

    Les métadonnées techniques (modèle, rôle, format, paramètres) ne sont pas
    du texte fourni au modèle et sont donc exclues. Les fichiers binaires, dont
    l'audio, ne sont jamais comptés : la STT est bornée par sa taille/durée.
    """
    _METADATA_KEYS = frozenset(
        {
            "model",
            "role",
            "type",
            "stream",
            "temperature",
            "top_p",
            "n",
            "max_tokens",
            "max_completion_tokens",
            "reasoning_effort",
            "response_format",
            "stop",
            "session_id",
            "language",
            "prompt_cache_key",
        }
    )
    if key is not None and key.strip().lower() in _METADATA_KEYS:
        return 0
    if isinstance(value, str):
        return len(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return 0
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, dict):
        return sum(
            _text_value_chars(item, key=str(item_key))
            for item_key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return sum(_text_value_chars(item) for item in value)
    return len(str(value))


def _input_size_chars(json_payload: Any, data: Any, files: Any) -> int:
    total = _text_value_chars(json_payload)
    if isinstance(data, dict):
        total += sum(
            _text_value_chars(value, key=str(key)) for key, value in data.items()
        )
    elif data:
        total += _text_value_chars(data)
    # Les fichiers sont des octets audio : ils ne sont pas comptés en caractères.
    return total


def _enforce_input_limit(json_payload: Any, data: Any, files: Any) -> None:
    settings = get_settings()
    try:
        limit = int(getattr(settings, "ai_gateway_max_input_chars", 0) or 0)
    except (TypeError, ValueError):
        # Une configuration illisible ne désactive jamais la protection.
        limit = 1
    if limit <= 0:
        return
    size = _input_size_chars(json_payload, data, files)
    if size > limit:
        error = AIRequestRejected(
            f"AI input exceeds the configured limit ({size} > {limit} chars)"
        )
        error.limit = limit
        error.actual = size
        raise error


def _max_output_tokens_for_feature(json_payload: Any, feature: str) -> int:
    """Plafond de sortie utilisé pour la réservation budgétaire."""
    if isinstance(json_payload, dict):
        for key in ("max_tokens", "max_completion_tokens", "max_output_tokens"):
            value = json_payload.get(key)
            if isinstance(value, int) and value > 0:
                return value
    if feature == FEATURE_ANALYZE_FINANCIAL_SNAPSHOT:
        return 6000
    if feature == FEATURE_CONVERSATION_PLAN:
        return 2000
    if feature == FEATURE_CONVERSATION_COMPOSE:
        return 1500
    return 4000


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
    usage_record_id: str | None = None,
) -> None:
    """Écrit l'usage dans une transaction courte, indépendante du métier.

    Quand une ligne ``reserved`` a été créée avant l'appel (cas général avec
    base liée), l'issue est écrite sur cette même ligne : un crash entre la
    réservation et l'appel laisse une trace réconciliable au lieu d'un trou.
    Sans ligne pré-créée (``db=None``, tests unitaires), l'insertion directe
    historique est conservée.

    Une erreur de persistance est journalisée sans invalider la réponse déjà
    payée : rejouer l'appel coûterait deux fois. Aucun contenu n'est journalisé.
    """
    token_measurement = _token_measurement(usage)
    cost_kind = _cost_kind(estimated_cost, actual_cost)
    fields = dict(
        access_provider=provider,
        model_provider=model_publisher(model),
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        total_tokens=usage.total_tokens,
        cached_tokens=usage.cached_tokens,
        estimated_cost=estimated_cost,
        # ``currency`` reste celle de l'estimation ; la devise du coût réel
        # transité par ``actual_currency`` ne l'écrase jamais.
        currency=currency,
        latency_ms=latency_ms,
        status=status,
        measurement=cost_kind,  # miroir de cost_kind
        token_measurement=token_measurement,
        cost_kind=cost_kind,
        actual_cost=actual_cost,
        actual_currency=actual_currency,
        audio_duration_seconds=usage.audio_duration_seconds,
        billing_reference=request_id if actual_cost is not None else None,
        provider_request_id=request_id,
        correlation_id=ctx.correlation_id,
    )
    try:
        with _accounting_scope(db) as accounting:
            updated = None
            if usage_record_id:
                updated = update_usage_record(accounting, usage_record_id, **fields)
            if updated is None:
                record_usage(
                    accounting,
                    provider=provider,
                    model=model,
                    merchant_id=ctx.merchant_id,
                    user_id=ctx.user_id,
                    feature=feature,
                    call_type=call_type,
                    **fields,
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


def _call_estimate_cost(
    db: object | None,
    *,
    provider: str,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    cached_tokens: int | None = None,
    duration_seconds: Any = None,
) -> tuple[Any, Any]:
    """Appelle le proxy ``estimate_cost`` (remplaçable par les tests).

    ``duration_seconds`` n'est transmis que lorsqu'une durée audio existe :
    les doubles historiques à l'ancienne signature restent valides pour les
    appels LLM, et le service réel traite l'absence comme ``None``.
    """
    kwargs: dict[str, Any] = {}
    if duration_seconds is not None:
        kwargs["duration_seconds"] = duration_seconds
    return estimate_cost(
        db,
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        **kwargs,
    )


def _estimate(
    db: object | None, *, provider: str, model: str, usage: UsageMetadata
) -> tuple[Any, Any]:
    if (
        usage.input_tokens is None
        and usage.output_tokens is None
        and usage.total_tokens is None
        and usage.audio_duration_seconds is None
    ):
        return None, None
    with _accounting_scope(db) as accounting:
        return _call_estimate_cost(
            accounting,
            provider=provider,
            model=model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_tokens=usage.cached_tokens,
            duration_seconds=usage.audio_duration_seconds,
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
    if not model_allowed_for_feature(model, effective_feature):
        # Contrôle par fonctionnalité fail-closed (REG-M32) : refus avant
        # toute réservation et tout appel réseau, y compris quand le
        # modèle ne déclare aucune fonctionnalité dans le registre.
        raise AIRequestRejected(
            "AI model is not allowed for the requested feature"
        )
    _enforce_input_limit(json_payload, data, files)

    estimated_max_cost = None
    cost_currency = None
    if db is not None:
        input_tokens_estimate = estimate_input_tokens(json_payload, data)
        max_output_tokens = _max_output_tokens_for_feature(json_payload, effective_feature)
        # STT : la durée réelle n'est connue qu'après l'appel ; la réservation
        # budgétaire prudente utilise la durée maximale admise par la config.
        budget_duration_seconds = None
        if effective_call_type == "stt":
            try:
                budget_duration_seconds = float(
                    getattr(get_settings(), "transcription_max_duration_seconds", 300) or 300
                )
            except (TypeError, ValueError):
                budget_duration_seconds = 300.0
        if input_tokens_estimate is not None or budget_duration_seconds is not None:
            try:
                estimated_max_cost, cost_currency = _call_estimate_cost(
                    db,
                    provider=provider,
                    model=model,
                    input_tokens=input_tokens_estimate,
                    output_tokens=max_output_tokens,
                    cached_tokens=0,
                    duration_seconds=budget_duration_seconds,
                )
            except Exception:
                estimated_max_cost = None
                cost_currency = None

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
        budget_rows: list[tuple[Any, Any, Any]] = []
        try:
            scopes = [("global", None, None)]
            if ctx.merchant_id:
                scopes.append(("merchant", ctx.merchant_id, None))
            scopes.append(("feature", None, effective_feature))
            for scope_type, mid, feat in scopes:
                row = _ai_budgets.reserve_budget(
                    reservation_db,
                    scope_type=scope_type,
                    merchant_id=mid,
                    feature=feat,
                    amount=estimated_max_cost,
                    currency=cost_currency or "USD",
                )
                if row is not None and getattr(row, "limit_amount", None) is not None:
                    budget_rows.append((row, estimated_max_cost or Decimal("0"), getattr(row, "reservation_id", None)))
        except Exception:
            for reserved_quota in (quota, global_quota):
                try:
                    release_quota(reservation_db, reserved_quota, amount=1)
                except Exception:  # pragma: no cover
                    logger.exception("ai_gateway.quota_release_failed")
            try:
                _commit(reservation_db)
            except Exception:  # pragma: no cover
                logger.exception("ai_gateway.quota_release_failed")
            raise
        # Ligne d'intention ``reserved``, commitée avec les réservations : si
        # le processus meurt pendant l'appel, elle reste comme trace à
        # réconcilier (``unknown_after_call``), au lieu d'un trou comptable.
        # Création via le service réel (pas le proxy record_usage des tests)
        # afin de ne pas fausser les sondes unitaires branchées sur le proxy.
        usage_record_id = None
        if reservation_db is not None:
            try:
                # Point de sauvegarde : un échec d'insertion de la trace ne doit
                # ni empoisonner la session ni annuler les quotas déjà réservés.
                with reservation_db.begin_nested():
                    created = _call_usage(
                        reservation_db,
                        "record_usage",
                        reservation_db,
                        provider=provider,
                        access_provider=provider,
                        model=model,
                        model_provider=model_publisher(model),
                        merchant_id=ctx.merchant_id,
                        user_id=ctx.user_id,
                        feature=effective_feature,
                        call_type=effective_call_type,
                        status="reserved",
                        measurement="unavailable",
                        token_measurement="unavailable",
                        cost_kind="unavailable",
                        correlation_id=ctx.correlation_id,
                    )
                usage_record_id = getattr(created, "id", None)
            except Exception:  # pragma: no cover - la réservation reste la barrière
                logger.exception("ai_gateway.reserve_usage_failed")
                usage_record_id = None
        _commit(reservation_db)
    reserved = (quota, global_quota, budget_rows)

    empty_usage = UsageMetadata()
    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=_http_timeout(timeout), transport=transport) as client:
            response = await client.request(
                method,
                url,
                headers=headers,
                json=json_payload,
                data=data,
                files=files,
            )
    except httpx.TimeoutException:
        # Le fournisseur a pu traiter la requête : on conserve les deux quotas
        # et les réservations budgétaires (régularisation prudente).
        budget_rows = reserved[2] if isinstance(reserved, (tuple, list)) and len(reserved) > 2 else []
        try:
            with _accounting_scope(db) as accounting:
                for budget, amount, reservation_id in (budget_rows or []):
                    _ai_budgets.regularize_budget(
                        accounting,
                        budget,
                        reserved_amount=amount,
                        consumed_amount=amount,
                        reservation_id=reservation_id,
                    )
                _commit(accounting)
        except Exception:  # pragma: no cover - best effort
            logger.exception("ai_gateway.budget_regularize_failed")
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
            usage_record_id=usage_record_id,
        )
        raise
    except Exception as exc:
        # ConnectError, ReadError, etc. : aucun résultat exploitable, on libère.
        if isinstance(exc, httpx.HTTPError) or isinstance(exc, OSError):
            latency_ms = _latency_ms(started)
            try:
                with _accounting_scope(db) as accounting:
                    for reserved_quota in reserved[:2]:
                        release_quota(accounting, reserved_quota, amount=1)
                    budget_rows = reserved[2] if isinstance(reserved, (tuple, list)) and len(reserved) > 2 else []
                    for budget, amount, reservation_id in (budget_rows or []):
                        _ai_budgets.release_budget(
                            accounting, budget, amount, reservation_id=reservation_id
                        )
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
                usage_record_id=usage_record_id,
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
        usage_record_id=usage_record_id,
    )
    budget_rows = reserved[2] if isinstance(reserved, (tuple, list)) and len(reserved) > 2 else []
    consumed_cost = estimated_cost if estimated_cost is not None else estimated_max_cost
    try:
        with _accounting_scope(db) as accounting:
            for budget, amount, reservation_id in (budget_rows or []):
                consumed = consumed_cost if consumed_cost is not None else amount
                _ai_budgets.regularize_budget(
                    accounting,
                    budget,
                    reserved_amount=amount,
                    consumed_amount=consumed,
                    reservation_id=reservation_id,
                )
            _commit(accounting)
    except Exception:  # pragma: no cover - best effort
        logger.exception("ai_gateway.budget_regularize_failed")
    return response
