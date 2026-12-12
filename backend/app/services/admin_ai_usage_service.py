"""Synthèses administratives des appels IA, quotas et coûts observés.

Toutes les valeurs proviennent des tables ``ai_usage_records``, ``ai_quotas`` et
``ai_prices``. Aucun tarif n'est inventé : un coût n'est affiché que lorsqu'une
ligne d'usage porte explicitement un montant et une devise calculés par la
passerelle. Aucun contenu de requête, jeton d'accès ni secret n'est exposé.

Les zones de mesure (``token_measurement``, ``cost_kind``) et les périodes de
quota sont fournies par le service de quotas ; les timeouts par fonctionnalité
par la passerelle. L'accès en est défensif afin qu'une base encore sur l'ancien
schéma continue à produire une réponse lisible.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, literal, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.ai_usage import AIQuota, AIUsageRecord
from app.services import ai_usage_service as usage_service

try:  # La passerelle fournit ``feature_timeout`` ; absent = aucun timeout affiché.
    from app.services.ai_gateway import gateway as ai_gateway
except Exception:  # pragma: no cover - dépend du déploiement
    ai_gateway = None  # type: ignore[assignment]

_SUCCESS_STATUSES = frozenset({"success", "completed", "ok"})
_UNCERTAIN_STATUSES = frozenset({"unknown_after_call", "uncertain", "unknown"})
_TOKEN_MEASUREMENTS = ("reported", "estimated", "unavailable")
_COST_KINDS = ("estimated", "actual", "unavailable")
_TIMEOUT_FEATURES = (
    "analyze_financial_snapshot",
    "understand_message",
    "extract_sale",
    "transcribe_audio",
)


def _period_start(days: int) -> date:
    return datetime.now(timezone.utc).date() - timedelta(days=max(1, days) - 1)


def _as_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def _money(value: Decimal) -> float:
    """Sérialise un montant décimal sans perdre sa précision financière."""
    return float(round(value, 8))


def _column(model: Any, name: str):
    """Colonne du modèle courant, ou colonne neutre si le schéma est ancien."""
    column = getattr(model, name, None)
    return column if column is not None else literal(None).label(name)


def _as_utc(value: Any) -> datetime | None:
    """Normalise une date SQLite naïve en datetime UTC conscient."""
    if isinstance(value, datetime):
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )
    if isinstance(value, str):
        try:
            return _as_utc(datetime.fromisoformat(value))
        except ValueError:
            return None
    return None


def _iso(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (datetime, date)):
        moment = _as_utc(value)
        return moment.isoformat() if moment is not None else value.isoformat()
    return str(value)


def _global_feature() -> str:
    return str(getattr(usage_service, "GLOBAL_QUOTA_FEATURE", "__all__") or "__all__")


def _scope(merchant_id: str | None, feature: str | None) -> str:
    """Un quota sans commerçant ou sur ``__all__`` est un plafond global."""
    return "global" if not merchant_id or feature == _global_feature() else "merchant"


def _current_period() -> tuple[str | None, str | None, str]:
    """Période calendaire courante, calculée comme le service de quotas."""
    quota_period = getattr(usage_service, "quota_period", None)
    if callable(quota_period):
        try:
            start, end, tz_name = quota_period()
            return _iso(start), _iso(end), str(tz_name or "UTC")
        except Exception:  # pragma: no cover - repli sur UTC
            pass
    now = datetime.now(timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=32)).replace(day=1)
    return start.isoformat(), end.isoformat(), "UTC"


def _quota_period(quota: AIQuota) -> tuple[str | None, str | None, str]:
    start = _iso(getattr(quota, "period_start", None))
    end = _iso(getattr(quota, "period_end", None))
    tz_name = str(getattr(quota, "period_timezone", None) or "UTC")
    if start is None:
        current_start, current_end, current_tz = _current_period()
        return current_start, current_end, current_tz
    return start, end, tz_name


def _timeouts() -> dict[str, float]:
    """Timeouts réellement appliqués par la passerelle, par fonctionnalité."""
    feature_timeout = getattr(ai_gateway, "feature_timeout", None) if ai_gateway else None
    if not callable(feature_timeout):
        return {}
    values: dict[str, float] = {}
    for feature in _TIMEOUT_FEATURES:
        try:
            values[feature] = float(feature_timeout(feature))
        except Exception:  # pragma: no cover - configuration invalide
            continue
    return values


def _normalize(value: Any, allowed: tuple[str, ...], default: str) -> str:
    text = str(value or "").strip().lower()
    return text if text in allowed else default


class _Bucket:
    """Agrégat réel d'un ensemble de lignes d'usage."""

    def __init__(self) -> None:
        self.calls = 0
        self.success = 0
        self.failed = 0
        self.uncertain = 0
        self.by_status: dict[str, int] = {}
        self.token_measurements = {key: 0 for key in _TOKEN_MEASUREMENTS}
        self.cost_measurements = {key: 0 for key in _COST_KINDS}
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0
        self.cached_tokens = 0
        self.latency_sum = 0
        self.latency_samples = 0
        self.priced_calls = 0
        self.costs: dict[str, Decimal] = {}
        self.actual_costs: dict[str, Decimal] = {}

    def add(self, record: Any) -> None:
        self.calls += 1
        status = str(record["status"] or "unknown")
        if status in _SUCCESS_STATUSES:
            self.success += 1
        else:
            self.failed += 1
        if status in _UNCERTAIN_STATUSES:
            self.uncertain += 1
        self.by_status[status] = self.by_status.get(status, 0) + 1

        tokens_kind = _normalize(
            record["token_measurement"], _TOKEN_MEASUREMENTS, "unavailable"
        )
        self.token_measurements[tokens_kind] += 1

        estimated_cost = record["estimated_cost"]
        actual_cost = record["actual_cost"]
        cost_kind = _normalize(record["cost_kind"], _COST_KINDS, "")
        if not cost_kind or cost_kind == "unavailable":
            # Les lignes créées avant l'ajout de ``cost_kind`` restent
            # interprétables : un montant enregistré est un montant mesuré.
            if actual_cost is not None:
                cost_kind = "actual"
            elif estimated_cost is not None:
                cost_kind = "estimated"
            else:
                cost_kind = "unavailable"
        self.cost_measurements[cost_kind] += 1

        self.input_tokens += int(record["input_tokens"] or 0)
        self.output_tokens += int(record["output_tokens"] or 0)
        self.total_tokens += int(record["total_tokens"] or 0)
        self.cached_tokens += int(record["cached_tokens"] or 0)
        if record["latency_ms"] is not None:
            self.latency_sum += int(record["latency_ms"])
            self.latency_samples += 1
        currency = str(record["currency"] or "").upper() or None
        if estimated_cost is not None and currency:
            self.costs[currency] = self.costs.get(currency, Decimal("0")) + _as_decimal(
                estimated_cost
            )
            self.priced_calls += 1
        if actual_cost is not None:
            bucket_currency = (
                str(record.get("actual_currency") or "").upper() or currency or "UNKNOWN"
            )
            self.actual_costs[bucket_currency] = (
                self.actual_costs.get(bucket_currency, Decimal("0"))
                + _as_decimal(actual_cost)
            )

    def cost(self) -> dict[str, Any]:
        # Plusieurs devises ne peuvent pas être additionnées : on ne renvoie un
        # coût agrégé que lorsqu'une seule devise est observée.
        estimated_currency = next(iter(self.costs)) if len(self.costs) == 1 else None
        actual_currency = next(iter(self.actual_costs)) if len(self.actual_costs) == 1 else None
        return {
            "estimated": (
                _money(self.costs[estimated_currency]) if estimated_currency else None
            ),
            "actual": (
                _money(self.actual_costs[actual_currency]) if actual_currency else None
            ),
            "currency": estimated_currency or actual_currency,
            "by_currency": {
                currency: _money(value) for currency, value in sorted(self.costs.items())
            },
            "actual_by_currency": {
                currency: _money(value)
                for currency, value in sorted(self.actual_costs.items())
            },
            "priced_calls": self.priced_calls,
            "unpriced_calls": self.calls - self.priced_calls,
        }

    def status_counts(self) -> dict[str, int]:
        counts = {"success": 0, "failed": 0, "unknown_after_call": 0}
        counts.update(self.by_status)
        return counts

    def as_dict(self) -> dict[str, Any]:
        cost = self.cost()
        return {
            "calls": self.calls,
            "success": self.success,
            "failed": self.failed,
            "uncertain": self.uncertain,
            "by_status": self.status_counts(),
            "measurements": {
                "tokens": dict(self.token_measurements),
                "cost": dict(self.cost_measurements),
            },
            "tokens": {
                "input": self.input_tokens,
                "output": self.output_tokens,
                "total": self.total_tokens,
                "cached": self.cached_tokens,
            },
            "cost": cost,
            "latency_ms": {
                "average": (
                    round(self.latency_sum / self.latency_samples, 1)
                    if self.latency_samples
                    else None
                ),
                "samples": self.latency_samples,
            },
        }


def _usage_rows(db: Session, start: date):
    """Parcourt les usages de la période sans charger de contenu sensible."""
    return (
        db.execute(
            select(
                AIUsageRecord.created_at,
                AIUsageRecord.merchant_id,
                AIUsageRecord.feature,
                AIUsageRecord.provider,
                AIUsageRecord.model,
                AIUsageRecord.status,
                AIUsageRecord.input_tokens,
                AIUsageRecord.output_tokens,
                AIUsageRecord.total_tokens,
                AIUsageRecord.cached_tokens,
                AIUsageRecord.estimated_cost,
                AIUsageRecord.currency,
                AIUsageRecord.latency_ms,
                _column(AIUsageRecord, "token_measurement"),
                _column(AIUsageRecord, "cost_kind"),
                _column(AIUsageRecord, "actual_cost"),
                _column(AIUsageRecord, "actual_currency"),
            )
            .where(func.date(AIUsageRecord.created_at) >= start)
            .order_by(AIUsageRecord.created_at.desc())
        )
        .mappings()
        .yield_per(500)
    )


def _quota_alert(quota: AIQuota) -> dict[str, Any] | None:
    merchant_id = quota.merchant_id or None
    feature = str(quota.feature or "unknown")
    limit = None if quota.limit is None else int(quota.limit)
    if limit is None or int(quota.used) < limit:
        return None
    period_start, period_end, period_timezone = _quota_period(quota)
    return {
        "type": "quota_exceeded",
        "scope": _scope(merchant_id, feature),
        "merchant_id": merchant_id,
        "feature": feature,
        "used": int(quota.used),
        "limit": limit,
        "period_start": period_start,
        "period_end": period_end,
        "period_timezone": period_timezone,
    }


def _unlimited_global_alert(quota: AIQuota) -> dict[str, Any] | None:
    """Alerte quand le plafond application ``__all__`` est illimité.

    Un quota marchand illimité est un choix de configuration visible dans la
    liste ; un plafond global illimité signifie qu'aucun frein ne borne la
    dépense totale de la plateforme sur la période.
    """
    if str(quota.feature or "") != _global_feature() or quota.limit is not None:
        return None
    period_start, period_end, period_timezone = _quota_period(quota)
    return {
        "type": "unlimited_global_quota",
        "scope": "global",
        "merchant_id": None,
        "feature": str(quota.feature),
        "used": int(quota.used),
        "limit": None,
        "period_start": period_start,
        "period_end": period_end,
        "period_timezone": period_timezone,
    }


def _current_quotas(db: Session) -> list[AIQuota]:
    """Quotas de la période calendaire courante uniquement.

    Les lignes des mois précédents sont conservées en base pour l'historique,
    mais ne sont pas présentées comme des réglages actifs.
    """
    rows = list(db.execute(select(AIQuota).order_by(AIQuota.used.desc())).scalars())
    current_start, _, _ = _current_period()
    dated = [row for row in rows if getattr(row, "period_start", None) is not None]
    if dated:
        expected = _as_utc(current_start)
        return [
            row
            for row in dated
            if _as_utc(getattr(row, "period_start", None)) == expected
        ]
    return rows


def get_ai_usage_summary(db: Session, days: int = 30) -> dict[str, Any]:
    """Consommation IA réelle sur la période, ventilée par dimension."""
    start = _period_start(days)
    total = _Bucket()
    daily: dict[str, _Bucket] = {}
    monthly: dict[str, _Bucket] = {}
    by_merchant: dict[str, _Bucket] = {}
    by_feature: dict[str, _Bucket] = {}
    by_provider_model: dict[tuple[str, str], _Bucket] = {}

    for row in _usage_rows(db, start):
        day = str(row["created_at"])[:10]
        month = day[:7]
        merchant_key = row["merchant_id"] or "system"
        feature_key = row["feature"] or "unknown"
        model_key = (row["provider"] or "unknown", row["model"] or "unknown")

        for bucket in (
            total,
            daily.setdefault(day, _Bucket()),
            monthly.setdefault(month, _Bucket()),
            by_merchant.setdefault(merchant_key, _Bucket()),
            by_feature.setdefault(feature_key, _Bucket()),
            by_provider_model.setdefault(model_key, _Bucket()),
        ):
            bucket.add(row)

    summary = total.as_dict()
    alerts = []
    for quota in _current_quotas(db):
        alert = _quota_alert(quota)
        if alert is not None:
            alerts.append(alert)
        global_alert = _unlimited_global_alert(quota)
        if global_alert is not None:
            alerts.append(global_alert)

    return {
        "period_days": max(1, days),
        "period_start": start.isoformat(),
        "counts": {
            "total": total.calls,
            "success": total.success,
            "failed": total.failed,
            "uncertain": total.uncertain,
        },
        "by_status": summary["by_status"],
        "measurements": summary["measurements"],
        "tokens": summary["tokens"],
        "cost": summary["cost"],
        "latency_ms": summary["latency_ms"],
        "daily": [
            {"date": day, **daily[day].as_dict()} for day in sorted(daily)
        ],
        "monthly": [
            {"month": month, **monthly[month].as_dict()} for month in sorted(monthly)
        ],
        "by_merchant": [
            {"merchant_id": key, **by_merchant[key].as_dict()}
            for key in sorted(by_merchant, key=lambda k: (-by_merchant[k].calls, k))
        ],
        "by_feature": [
            {"feature": key, **by_feature[key].as_dict()}
            for key in sorted(by_feature, key=lambda k: (-by_feature[k].calls, k))
        ],
        "by_provider_model": [
            {"provider": provider, "model": model, **by_provider_model[(provider, model)].as_dict()}
            for provider, model in sorted(
                by_provider_model,
                key=lambda k: (-by_provider_model[k].calls, k[0], k[1]),
            )
        ],
        "alerts": alerts,
        "note": (
            "Appels réellement tracés. Les coûts estimés proviennent d'un tarif actif, "
            "les coûts réels d'un montant facturé transmis par la passerelle ; aucun tarif "
            "n'est inventé. Les appels incertains (issue inconnue après dépassement du "
            "délai) sont comptés séparément. Aucun contenu de requête ni secret n'est exposé."
        ),
    }


def get_ai_quotas(db: Session, days: int = 30) -> dict[str, Any]:
    """État des quotas actifs et alertes de dépassement observées."""
    quotas: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    for quota in _current_quotas(db):
        limit = None if quota.limit is None else int(quota.limit)
        used = int(quota.used)
        unlimited = limit is None
        exceeded = not unlimited and used >= limit
        merchant_id = quota.merchant_id or None
        feature = str(quota.feature or "unknown")
        period_start, period_end, period_timezone = _quota_period(quota)
        quotas.append(
            {
                "merchant_id": merchant_id,
                "feature": feature,
                "scope": _scope(merchant_id, feature),
                "limit": limit,
                "used": used,
                "remaining": None if unlimited else max(0, limit - used),
                "status": "unlimited" if unlimited else "exceeded" if exceeded else "ok",
                "period_start": period_start,
                "period_end": period_end,
                "period_timezone": period_timezone,
            }
        )
        alert = _quota_alert(quota)
        if alert is not None:
            alerts.append(alert)
        global_alert = _unlimited_global_alert(quota)
        if global_alert is not None:
            alerts.append(global_alert)

    return {
        "period_days": max(1, days),
        "quotas": quotas,
        "alerts": alerts,
        "timeouts": _timeouts(),
        "note": (
            "Limites actives de la période calendaire courante ; une limite absente "
            "signifie un quota illimité. Les timeouts sont ceux appliqués par la passerelle."
        ),
    }


def get_ai_readiness(db: Session) -> dict[str, Any]:
    """Diagnostic de configuration IA, sans appel réseau ni secret.

    Vérifie uniquement ce qui est connaissable localement : liste blanche
    configurée, tarifs actifs publiés, plafond global borné, réservations en
    attente, timeouts effectifs et rétention. Les formats réellement renvoyés
    par les fournisseurs ne peuvent être confirmés que par des fixtures
    contractuelles (couvertes par les tests) ou un appel réel autorisé.
    """
    try:
        from app.services.ai_gateway import registry as ai_registry

        allowlist = ai_registry.get_allowlist()
    except Exception:  # pragma: no cover - registre indisponible
        allowlist = ()

    try:
        active_prices = usage_service.list_prices(db, active_only=True, limit=500)
    except Exception:  # pragma: no cover - schéma dégradé
        active_prices = []
    pricing_units = sorted(
        {str(getattr(row, "pricing_unit", "") or "per_million_tokens") for row in active_prices}
    )

    global_quota = None
    for quota in _current_quotas(db):
        if str(quota.feature or "") == _global_feature() and not (quota.merchant_id or ""):
            global_quota = quota
            break
    global_limited = global_quota is not None and global_quota.limit is not None

    try:
        stale_minutes = int(getattr(get_settings(), "ai_reservation_stale_minutes", 15) or 15)
    except (TypeError, ValueError):
        stale_minutes = 15
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=max(0, stale_minutes))
    reserved_rows = db.execute(
        select(AIUsageRecord).where(AIUsageRecord.status == "reserved")
    ).scalars().all()
    stale_reserved = sum(
        1 for row in reserved_rows if _as_utc(getattr(row, "created_at", None)) is not None and _as_utc(row.created_at) <= cutoff  # type: ignore[arg-type]
    )

    connect_timeout = None
    connect_fn = getattr(ai_gateway, "connect_timeout_seconds", None) if ai_gateway else None
    if callable(connect_fn):
        try:
            connect_timeout = float(connect_fn())
        except Exception:  # pragma: no cover - configuration invalide
            connect_timeout = None

    report_fn = getattr(usage_service, "quota_retention_report", None)
    retention = report_fn(db) if callable(report_fn) else {}

    checks = [
        {
            "key": "allowlist",
            "status": "ok" if allowlist else "missing",
            "detail": (
                f"{len(allowlist)} paire(s) fournisseur/modèle autorisée(s)"
                if allowlist
                else "Liste blanche vide : aucun routage automatique, seuls les identifiants explicitement configurés sont appelés."
            ),
        },
        {
            "key": "global_quota",
            "status": "ok" if global_limited else "warning",
            "detail": (
                f"Plafond global : {global_quota.limit} appels ({global_quota.used} utilisés)."
                if global_limited
                else "Plafond global illimité ou absent sur la période courante."
            ),
        },
        {
            "key": "active_prices",
            "status": "ok" if active_prices else "missing",
            "detail": (
                f"{len(active_prices)} tarif(s) actif(s) : {', '.join(pricing_units) or 'per_million_tokens'}."
                if active_prices
                else "Aucun tarif actif : les coûts restent indisponibles, jamais inventés."
            ),
        },
        {
            "key": "stale_reservations",
            "status": "ok" if stale_reserved == 0 else "warning",
            "detail": (
                "Aucune réservation orpheline."
                if stale_reserved == 0
                else f"{stale_reserved} réservation(s) sans issue depuis plus de {stale_minutes} minutes : lancer la réconciliation."
            ),
        },
    ]

    return {
        "allowlist_configured": bool(allowlist),
        "allowed_models_count": len(allowlist),
        "active_prices_count": len(active_prices),
        "pricing_units": pricing_units,
        "global_quota": {
            "configured": global_quota is not None,
            "limited": global_limited,
            "limit": None if global_quota is None else global_quota.limit,
            "used": 0 if global_quota is None else int(global_quota.used),
        },
        "stale_reservations": stale_reserved,
        "reserved_total": len(reserved_rows),
        "timeouts": _timeouts(),
        "connect_timeout_seconds": connect_timeout,
        "retention": retention,
        "checks": checks,
        "note": (
            "Diagnostic local sans appel réseau : aucun format fournisseur n'est confirmé "
            "en production par ce contrôle. Aucun secret n'est exposé."
        ),
    }


__all__ = ["get_ai_quotas", "get_ai_readiness", "get_ai_usage_summary"]
