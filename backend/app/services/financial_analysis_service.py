"""Orchestration B3 des analyses financières IA.

Le backend reste l'autorité financière : snapshot B1 déterministe, provider B2
abstrait, validation métier stricte, confiance calculée backend, persistance et
idempotence atomique. Ce module n'importe jamais de provider concret.
"""

from __future__ import annotations

import inspect
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from time import perf_counter
from typing import Any, Literal

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ai_analysis import AIFinancialAnalysis
from app.models.merchant import User
from app.schemas.financial_analysis import (
    AIAnalysisRead,
    AnalysisConfidence,
    AnalysisFact,
    AnalysisHypothesis,
    AnalysisMissingData,
    AnalysisRecommendation,
    FinancialAnalysisResultPayload,
    FinancialSnapshot,
    MerchantAIAnalysisRead,
    MerchantAnalysisFact,
    MerchantAnalysisHypothesis,
    MerchantAnalysisResult,
    MerchantMissingData,
    MerchantRecommendation,
)
from app.services.ai_gateway.context import (
    AIContext,
    bind_ai_db,
    reset_ai_context,
    reset_ai_db,
    set_ai_context,
)
from app.services.audit_service import record_audit
from app.services.financial_analysis_provider import (
    FinancialAnalysisAuthenticationError,
    FinancialAnalysisConfigurationError,
    FinancialAnalysisDisabled,
    FinancialAnalysisInvalidResponse,
    FinancialAnalysisPaymentRequired,
    FinancialAnalysisRateLimited,
    FinancialAnalysisTimeout,
    FinancialAnalysisUnavailable,
)
from app.services.financial_analysis_provider_factory import (
    build_financial_analysis_provider,
)
from app.services.financial_snapshot_service import (
    FinancialSnapshotError,
    build_reconciliation_snapshot,
    canonical_snapshot_json,
    compute_snapshot_hash,
)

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
):
    """Contexte IA d'un appel provider, restauré même en cas d'erreur."""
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
            )
        )
        yield
    finally:
        if context_token is not None:
            reset_ai_context(context_token)
        reset_ai_db(db_token)


ANALYSIS_TYPE_RECONCILIATION = "reconciliation_explanation"
STATUS_PROCESSING = "processing"
STATUS_COMPLETED = "completed"
STATUS_INSUFFICIENT_DATA = "insufficient_data"
STATUS_FAILED = "failed"

AUDIT_REQUESTED = "ai.analysis.requested"
AUDIT_COMPLETED = "ai.analysis.completed"
AUDIT_INSUFFICIENT = "ai.analysis.insufficient_data"
AUDIT_FAILED = "ai.analysis.failed"

# Erreurs certaines avant tout appel externe: reprise sûre avec la même clé.
PRE_CALL_SAFE_ERROR_CODES = {
    "provider_disabled",
    "configuration_error",
}
# Après un appel externe, toute erreur autre que les codes "pré-appel" est
# traitée comme une issue incertaine: on ne relance jamais automatiquement
# avec la même clé (un appel payant a peut-être abouti).
STALE_PROCESSING_AFTER_SECONDS = 10 * 60

# Validation ciblée du texte libre : interdit les montants financiers inventés
# (séquences numériques de 2+ chiffres, éventuellement formatées), tout en
# autorisant les dates ISO, les références connues et les petits entiers
# (compteurs <= 99) déjà présents dans le texte. Les montants chiffrés doivent
# passer par facts.amount + reference vérifiée.
_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_REFERENCE_RE = re.compile(r"\b(?:close|period|receivables|accounts)\.[a-z0-9_.-]+\b")
_FORMATTED_NUMBER_RE = re.compile(r"\b\d[\d\s\u00a0,._]{1,}\d\b")
_PLAIN_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.-])\d+(?![A-Za-z0-9_.-])")


class AIAnalysisServiceError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_code: str = "ai_analysis_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


@dataclass(frozen=True)
class AIAnalysisExecution:
    analysis: AIFinancialAnalysis
    created: bool
    replayed: bool


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _snapshot_json(snapshot: FinancialSnapshot) -> str:
    return canonical_snapshot_json(snapshot)


def _result_json(payload: FinancialAnalysisResultPayload) -> str:
    return json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)


def _load_result(analysis: AIFinancialAnalysis) -> FinancialAnalysisResultPayload | None:
    if not analysis.result_json:
        return None
    try:
        raw = json.loads(analysis.result_json)
    except (TypeError, ValueError) as exc:
        raise AIAnalysisServiceError(
            "Analyse enregistrée invalide.", status_code=500, error_code="stored_result_invalid"
        ) from exc
    try:
        return FinancialAnalysisResultPayload.model_validate(raw)
    except Exception as exc:
        raise AIAnalysisServiceError(
            "Analyse enregistrée invalide.", status_code=500, error_code="stored_result_invalid"
        ) from exc


CONFIDENCE_LABELS = {"low": "faible", "medium": "moyenne", "high": "élevée"}


def _confidence_label(level: str | None) -> str | None:
    if not level:
        return None
    return CONFIDENCE_LABELS.get(level, "à confirmer")


def to_read_model(analysis: AIFinancialAnalysis) -> AIAnalysisRead:
    return AIAnalysisRead(
        id=analysis.id,
        business_id=analysis.business_id,
        analysis_type=analysis.analysis_type,
        close_id=analysis.close_id,
        account_id=analysis.account_id,
        period_start=analysis.period_start,
        period_end=analysis.period_end,
        status=analysis.status,
        provider=analysis.provider,
        model=analysis.model,
        snapshot_hash=analysis.snapshot_hash,
        result=_load_result(analysis),
        confidence=analysis.confidence,
        error_code=analysis.error_code,
        created_by_user_id=analysis.created_by_user_id,
        created_at=analysis.created_at,
        completed_at=analysis.completed_at,
    )


def to_merchant_read_model(analysis: AIFinancialAnalysis) -> MerchantAIAnalysisRead:
    """Projection sans détail technique pour l'espace commerçant."""
    result = _load_result(analysis)
    merchant_result = None
    if result is not None:
        merchant_result = MerchantAnalysisResult(
            summary=result.summary,
            facts=[
                MerchantAnalysisFact(statement=fact.statement, amount=fact.amount)
                for fact in result.facts
            ],
            hypotheses=[
                MerchantAnalysisHypothesis(statement=h.statement, reason=h.reason)
                for h in result.hypotheses
            ],
            missing_data=[
                MerchantMissingData(label=item.label) for item in result.missing_data
            ],
            recommendations=[
                MerchantRecommendation(action=item.action) for item in result.recommendations
            ],
            confidence_label=_confidence_label(result.confidence.level) or "à confirmer",
        )
    return MerchantAIAnalysisRead(
        id=analysis.id,
        business_id=analysis.business_id,
        analysis_type=analysis.analysis_type,
        close_id=analysis.close_id,
        account_id=analysis.account_id,
        period_start=analysis.period_start,
        period_end=analysis.period_end,
        status=analysis.status,
        result=merchant_result,
        confidence_label=_confidence_label(analysis.confidence),
        created_at=analysis.created_at,
        completed_at=analysis.completed_at,
    )


def _allowed_text_numbers(snapshot: FinancialSnapshot) -> set[int]:
    """Nombres autorisés dans les textes non factuels.

    On autorise les petits compteurs (0..99) et les composantes de dates ISO de
    la période/clôture, car ils peuvent apparaître légitimement dans un texte.
    Tout montant financier significatif doit être porté par un fait vérifié.
    """
    allowed = set(range(0, 100))
    for d in (snapshot.period.start_date, snapshot.period.end_date, snapshot.close.close_date):
        allowed.update({d.year, d.month, d.day})
    for day in snapshot.activity.daily:
        allowed.update({day.date.year, day.date.month, day.date.day})
    return allowed


def _extract_suspicious_amounts(text: str, *, allowed: set[int]) -> list[int]:
    # On retire dates et références avant d'inspecter les nombres, pour ne pas
    # rejeter aveuglément des identifiants légitimes ou des dates.
    scrubbed = _DATE_RE.sub(" ", text)
    scrubbed = _REFERENCE_RE.sub(" ", scrubbed)
    suspects: list[int] = []
    for match in _FORMATTED_NUMBER_RE.finditer(scrubbed):
        raw = re.sub(r"[^\d]", "", match.group(0))
        if not raw:
            continue
        value = int(raw)
        if value not in allowed:
            suspects.append(value)
    scrubbed = _FORMATTED_NUMBER_RE.sub(" ", scrubbed)
    for match in _PLAIN_NUMBER_RE.finditer(scrubbed):
        value = int(match.group(0))
        if value >= 100 and value not in allowed:
            suspects.append(value)
    return suspects


def _validate_text_amounts(payload: FinancialAnalysisResultPayload, snapshot: FinancialSnapshot) -> None:
    allowed = _allowed_text_numbers(snapshot)
    fields: list[tuple[str, str]] = [("summary", payload.summary)]
    for i, fact in enumerate(payload.facts):
        fields.append((f"facts[{i}].statement", fact.statement))
    for i, hyp in enumerate(payload.hypotheses):
        fields.append((f"hypotheses[{i}].statement", hyp.statement))
        fields.append((f"hypotheses[{i}].reason", hyp.reason))
    for i, item in enumerate(payload.missing_data):
        fields.append((f"missing_data[{i}].label", item.label))
    for i, rec in enumerate(payload.recommendations):
        fields.append((f"recommendations[{i}].action", rec.action))

    for name, text in fields:
        suspects = _extract_suspicious_amounts(text, allowed=allowed)
        if suspects:
            raise AIAnalysisServiceError(
                f"Montant non vérifié dans {name}.",
                status_code=502,
                error_code="unverified_amount_in_text",
            )


def _compute_confidence(
    snapshot: FinancialSnapshot,
    *,
    facts: list[AnalysisFact],
    hypotheses: list[AnalysisHypothesis],
    missing_data: list[AnalysisMissingData],
    provider_invalid_signal: bool = False,
) -> AnalysisConfidence:
    """Confiance déterministe calculée par le backend.

    Ce score n'est pas une probabilité statistique de vérité. Il mesure la
    qualité des entrées disponibles et la vérifiabilité des faits produits.
    """
    score = 100
    reasons: list[str] = []

    quality = snapshot.quality
    if not quality.sufficient_for_analysis:
        score -= 60
        reasons.append("insufficient_data")
    score -= min(len(quality.warnings) * 6, 30)
    if quality.warnings:
        reasons.append("snapshot_warnings")
    score -= min(quality.unassigned_transaction_count, 10) * 2
    if quality.unassigned_transaction_count:
        reasons.append("unassigned_transactions")
    score -= min(quality.uncategorized_transaction_count, 10)
    if quality.uncategorized_transaction_count:
        reasons.append("uncategorized_transactions")
    if quality.close_theoretical_mismatch:
        score -= 15
        reasons.append("close_theoretical_mismatch")
    if quality.receivable_history_inconsistent:
        score -= 10
        reasons.append("receivable_history_inconsistent")
    if missing_data:
        score -= min(len(missing_data) * 5, 20)
        reasons.append("missing_data_reported")
    if hypotheses and not facts:
        score -= 15
        reasons.append("hypotheses_without_verified_facts")
    if provider_invalid_signal:
        score -= 20
        reasons.append("provider_output_corrected")

    has_confirmed_activity = snapshot.activity.transaction_count > 0
    if has_confirmed_activity:
        reasons.append("confirmed_transactions_present")
    else:
        score -= 10
        reasons.append("no_confirmed_transactions")

    score = max(0, min(100, score))
    if score >= 75:
        level: Literal["low", "medium", "high"] = "high"
    elif score >= 45:
        level = "medium"
    else:
        level = "low"
    # Raisons stables, uniques, limitées.
    deduped: list[str] = []
    for reason in reasons:
        if reason not in deduped:
            deduped.append(reason)
        if len(deduped) >= 8:
            break
    return AnalysisConfidence(level=level, score=score, reasons=deduped)


def _slug_missing_data_code(value: str, index: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    slug = slug[:48].strip("_") or f"missing_{index + 1}"
    return slug


def _normalize_provider_payload(
    raw_payload: dict[str, Any], *, snapshot: FinancialSnapshot
) -> dict[str, Any]:
    """Normalise les variantes de forme compatibles avec le contrat métier.

    Le backend reste strict sur les références/montants et recalcule la
    confiance. Cette normalisation tolère uniquement des écarts de forme
    observés côté fournisseur (champs manquants remplissables, renommages
    évidents, données manquantes sous forme de chaînes).
    """
    if not isinstance(raw_payload, dict):
        return raw_payload

    payload = dict(raw_payload)
    # Ne pas "réparer" un objet manifestement incomplet: un vrai résultat
    # d'analyse contient au minimum summary et une structure métier.
    expected_keys = {"facts", "hypotheses", "missing_data", "recommendations", "confidence"}
    if "summary" not in payload or not (expected_keys & set(payload.keys())):
        return payload

    references = snapshot.references

    facts_raw = payload.get("facts")
    if isinstance(facts_raw, list):
        normalized_facts: list[Any] = []
        for item in facts_raw:
            if not isinstance(item, dict):
                normalized_facts.append(item)
                continue
            fact = dict(item)
            reference = fact.get("reference")
            if "amount" not in fact and isinstance(reference, str) and reference in references:
                # Le montant factuel vient exclusivement du snapshot.
                fact["amount"] = references[reference]
            normalized_facts.append(fact)
        payload["facts"] = normalized_facts

    hypotheses_raw = payload.get("hypotheses")
    if isinstance(hypotheses_raw, list):
        normalized_hypotheses: list[Any] = []
        for item in hypotheses_raw:
            if not isinstance(item, dict):
                normalized_hypotheses.append(item)
                continue
            hyp = dict(item)
            if "reason" not in hyp and isinstance(hyp.get("justification"), str):
                hyp["reason"] = hyp["justification"]
            # Le schéma interdit les champs supplémentaires: on retire l'alias.
            hyp.pop("justification", None)
            if "confidence" not in hyp:
                hyp["confidence"] = "low"
            normalized_hypotheses.append(hyp)
        payload["hypotheses"] = normalized_hypotheses

    missing_raw = payload.get("missing_data")
    if isinstance(missing_raw, list):
        normalized_missing: list[Any] = []
        for idx, item in enumerate(missing_raw):
            if isinstance(item, str):
                label = item.strip()[:160] or f"Donnée manquante {idx + 1}"
                normalized_missing.append(
                    {"code": _slug_missing_data_code(label, idx), "label": label}
                )
            elif isinstance(item, dict):
                missing = dict(item)
                label = missing.get("label")
                code = missing.get("code")
                if not isinstance(label, str) or not label.strip():
                    label = str(code) if isinstance(code, str) and code.strip() else f"Donnée manquante {idx + 1}"
                if not isinstance(code, str) or not code.strip():
                    code = _slug_missing_data_code(label, idx)
                missing["label"] = label.strip()[:160]
                missing["code"] = _slug_missing_data_code(code, idx)
                normalized_missing.append(missing)
            else:
                normalized_missing.append(item)
        payload["missing_data"] = normalized_missing

    if "recommendations" not in payload or payload.get("recommendations") is None:
        payload["recommendations"] = []

    if "confidence" not in payload or not isinstance(payload.get("confidence"), dict):
        # Valeur provisoire : le backend recalcule la confiance finale.
        payload["confidence"] = {
            "level": "low",
            "score": 0,
            "reasons": ["provider_output_normalized"],
        }

    return payload


def _validate_and_normalize_result(
    raw_payload: dict[str, Any],
    *,
    snapshot: FinancialSnapshot,
) -> FinancialAnalysisResultPayload:
    normalized_payload = _normalize_provider_payload(raw_payload, snapshot=snapshot)
    try:
        candidate = FinancialAnalysisResultPayload.model_validate(normalized_payload)
    except Exception as exc:
        raise AIAnalysisServiceError(
            "Réponse d'analyse invalide.", status_code=502, error_code="invalid_provider_payload"
        ) from exc

    references = snapshot.references
    normalized_facts: list[AnalysisFact] = []
    seen_fact_keys: set[tuple[str, int]] = set()
    for fact in candidate.facts:
        if fact.reference not in references:
            raise AIAnalysisServiceError(
                "Réponse d'analyse invalide: référence inconnue.",
                status_code=502,
                error_code="unknown_reference",
            )
        expected_amount = references[fact.reference]
        if fact.amount != expected_amount:
            raise AIAnalysisServiceError(
                "Réponse d'analyse invalide: montant incohérent avec la référence.",
                status_code=502,
                error_code="amount_mismatch",
            )
        # Le backend impose le montant réel de la référence.
        normalized = fact.model_copy(update={"amount": expected_amount})
        key = (normalized.reference, normalized.amount)
        if key in seen_fact_keys:
            continue
        seen_fact_keys.add(key)
        normalized_facts.append(normalized)

    # Hypothèses/recommandations/données manquantes: pas de montants non vérifiés.
    normalized = candidate.model_copy(update={"facts": normalized_facts})
    _validate_text_amounts(normalized, snapshot)

    confidence = _compute_confidence(
        snapshot,
        facts=normalized_facts,
        hypotheses=normalized.hypotheses,
        missing_data=normalized.missing_data,
    )
    return normalized.model_copy(update={"confidence": confidence})


def _insufficient_data_payload(snapshot: FinancialSnapshot) -> FinancialAnalysisResultPayload:
    missing = [
        AnalysisMissingData(code=reason, label=reason.replace("_", " "))
        for reason in (snapshot.quality.insufficiency_reasons or ["insufficient_data"])
    ][:10]
    confidence = _compute_confidence(snapshot, facts=[], hypotheses=[], missing_data=missing)
    return FinancialAnalysisResultPayload(
        summary="Données insuffisantes pour produire une analyse fiable de la clôture.",
        facts=[],
        hypotheses=[],
        missing_data=missing,
        recommendations=[
            AnalysisRecommendation(
                action="Compléter les transactions, soldes ou créances avant de relancer l'analyse.",
                priority="high",
            )
        ],
        confidence=confidence,
    )


def _provider_error(exc: Exception) -> AIAnalysisServiceError:
    if isinstance(exc, FinancialAnalysisDisabled):
        return AIAnalysisServiceError(str(exc), status_code=503, error_code=exc.code)
    if isinstance(exc, FinancialAnalysisConfigurationError):
        return AIAnalysisServiceError(
            "Service d'analyse financière indisponible.", status_code=503, error_code=exc.code
        )
    if isinstance(exc, FinancialAnalysisAuthenticationError):
        return AIAnalysisServiceError(
            "Accès au fournisseur d'analyse refusé.", status_code=403, error_code=exc.code
        )
    if isinstance(exc, FinancialAnalysisPaymentRequired):
        return AIAnalysisServiceError(
            "Crédit fournisseur insuffisant.", status_code=402, error_code=exc.code
        )
    if isinstance(exc, FinancialAnalysisRateLimited):
        return AIAnalysisServiceError(
            "Limite du fournisseur d'analyse atteinte.", status_code=429, error_code=exc.code
        )
    if isinstance(exc, FinancialAnalysisTimeout):
        return AIAnalysisServiceError(
            "Service d'analyse financière indisponible.", status_code=503, error_code=exc.code
        )
    if isinstance(exc, FinancialAnalysisInvalidResponse):
        return AIAnalysisServiceError(
            "Réponse d'analyse invalide.", status_code=502, error_code=exc.code
        )
    if isinstance(exc, FinancialAnalysisUnavailable):
        return AIAnalysisServiceError(
            "Service d'analyse financière indisponible.", status_code=503, error_code=exc.code
        )
    return AIAnalysisServiceError(
        "Service d'analyse financière indisponible.", status_code=503, error_code="provider_error"
    )


def _find_existing(db: Session, *, business_id: str, idempotency_key: str) -> AIFinancialAnalysis | None:
    return db.execute(
        select(AIFinancialAnalysis).where(
            AIFinancialAnalysis.business_id == business_id,
            AIFinancialAnalysis.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()


def _is_stale_processing(analysis: AIFinancialAnalysis) -> bool:
    created = analysis.created_at
    if created is None:
        return True
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    age = (utcnow() - created).total_seconds()
    return age >= STALE_PROCESSING_AFTER_SECONDS


def _mark_stale_processing(
    db: Session,
    analysis: AIFinancialAnalysis,
    *,
    business_id: str,
    actor: User | None,
    request: Request | None,
) -> AIFinancialAnalysis:
    """Marque une analyse bloquée en processing comme échec à issue incertaine.

    On ne relance jamais automatiquement: un appel externe a peut-être abouti.
    """
    analysis.status = STATUS_FAILED
    analysis.error_code = "stale_processing_unknown"
    analysis.completed_at = utcnow()
    analysis.result_json = None
    analysis.confidence = None
    analysis.confidence_score = None
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    record_audit(
        db,
        action=AUDIT_FAILED,
        resource_type="ai_financial_analysis",
        resource_id=analysis.id,
        business_id=business_id,
        actor=actor,
        request=request,
        status="failure",
        metadata={
            "analysis_id": analysis.id,
            "close_id": analysis.close_id,
            "snapshot_hash": analysis.snapshot_hash,
            "error_code": analysis.error_code,
            "reason": "stale_processing",
        },
    )
    db.commit()
    return analysis


def _try_reclaim_pre_call_failure(
    db: Session,
    analysis: AIFinancialAnalysis,
    *,
    snapshot_hash: str,
    snapshot_json: str,
) -> bool:
    """Réutilise atomiquement une ligne échouée avant appel externe.

    Aucun appel provider n'a été effectué pour ces erreurs, la reprise avec la
    même clé est donc sûre. L'historique est conservé dans la même ligne avec
    audit de la relance.
    """
    if analysis.status != STATUS_FAILED or analysis.error_code not in PRE_CALL_SAFE_ERROR_CODES:
        return False
    updated = (
        db.query(AIFinancialAnalysis)
        .filter(
            AIFinancialAnalysis.id == analysis.id,
            AIFinancialAnalysis.status == STATUS_FAILED,
            AIFinancialAnalysis.error_code == analysis.error_code,
        )
        .update(
            {
                "status": STATUS_PROCESSING,
                "error_code": None,
                "result_json": None,
                "confidence": None,
                "confidence_score": None,
                "completed_at": None,
                "provider": None,
                "model": None,
                "snapshot_hash": snapshot_hash,
                "snapshot_json": snapshot_json,
                "created_at": utcnow(),
            },
            synchronize_session=False,
        )
    )
    if not updated:
        db.rollback()
        return False
    db.commit()
    db.refresh(analysis)
    return True


def _handle_existing(
    existing: AIFinancialAnalysis,
    *,
    close_id: str,
    db: Session | None = None,
    business_id: str | None = None,
    actor: User | None = None,
    request: Request | None = None,
) -> AIAnalysisExecution:
    if existing.close_id != close_id:
        raise AIAnalysisServiceError(
            "Cette clé d'idempotence a déjà été utilisée pour une autre clôture.",
            status_code=409,
            error_code="idempotency_key_conflict",
        )
    if existing.status == STATUS_PROCESSING:
        if db is not None and business_id is not None and _is_stale_processing(existing):
            stale = _mark_stale_processing(
                db, existing, business_id=business_id, actor=actor, request=request
            )
            return AIAnalysisExecution(analysis=stale, created=False, replayed=True)
        raise AIAnalysisServiceError(
            "Une analyse est déjà en cours pour cette demande.",
            status_code=409,
            error_code="analysis_in_progress",
        )
    return AIAnalysisExecution(analysis=existing, created=False, replayed=True)


def _reserve_analysis(
    db: Session,
    *,
    business_id: str,
    close_id: str,
    account_id: str | None,
    period_start: date,
    period_end: date,
    snapshot_hash: str,
    snapshot_json: str,
    idempotency_key: str,
    actor: User,
) -> tuple[AIFinancialAnalysis, bool]:
    """Réservation atomique avant appel provider.

    La contrainte unique (business_id, idempotency_key) est la barrière de
    concurrence: si deux requêtes concurrentes arrivent, une seule insère la
    ligne processing. L'autre reçoit IntegrityError et doit relire l'état.
    Retourne (analysis, reserved) où reserved=True uniquement pour l'insertion
    ayant effectivement acquis la réservation.
    """
    analysis = AIFinancialAnalysis(
        business_id=business_id,
        analysis_type=ANALYSIS_TYPE_RECONCILIATION,
        close_id=close_id,
        account_id=account_id,
        period_start=period_start,
        period_end=period_end,
        status=STATUS_PROCESSING,
        provider=None,
        model=None,
        snapshot_hash=snapshot_hash,
        snapshot_json=snapshot_json,
        result_json=None,
        confidence=None,
        confidence_score=None,
        error_code=None,
        idempotency_key=idempotency_key,
        created_by_user_id=actor.id,
        created_at=utcnow(),
        completed_at=None,
    )
    db.add(analysis)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _find_existing(db, business_id=business_id, idempotency_key=idempotency_key)
        if existing is None:
            raise
        return existing, False
    db.refresh(analysis)
    return analysis, True


def _finalize(
    db: Session,
    analysis: AIFinancialAnalysis,
    *,
    status: str,
    provider: str | None,
    model: str | None,
    payload: FinancialAnalysisResultPayload | None,
    error_code: str | None,
) -> None:
    analysis.status = status
    analysis.provider = provider
    analysis.model = model
    analysis.result_json = _result_json(payload) if payload is not None else None
    analysis.confidence = payload.confidence.level if payload is not None else None
    analysis.confidence_score = payload.confidence.score if payload is not None else None
    analysis.error_code = error_code
    analysis.completed_at = utcnow()
    db.add(analysis)
    db.commit()
    db.refresh(analysis)


def explain_reconciliation(
    db: Session,
    *,
    business_id: str,
    close_id: str,
    idempotency_key: str,
    actor: User,
    request: Request | None = None,
    provider=None,
) -> AIAnalysisExecution:
    started = perf_counter()
    try:
        snapshot = build_reconciliation_snapshot(db, business_id=business_id, close_id=close_id)
    except FinancialSnapshotError as exc:
        raise AIAnalysisServiceError(exc.message, status_code=exc.status_code, error_code="snapshot_error") from exc

    snapshot_hash = compute_snapshot_hash(snapshot)
    snapshot_json = _snapshot_json(snapshot)

    # Cas insuffisant: pas d'appel provider. On respecte quand même l'idempotence.
    if not snapshot.quality.sufficient_for_analysis:
        existing = _find_existing(db, business_id=business_id, idempotency_key=idempotency_key)
        if existing is not None:
            return _handle_existing(existing, close_id=close_id, db=db, business_id=business_id, actor=actor, request=request)
        payload = _insufficient_data_payload(snapshot)
        analysis = AIFinancialAnalysis(
            business_id=business_id,
            analysis_type=ANALYSIS_TYPE_RECONCILIATION,
            close_id=close_id,
            account_id=snapshot.close.account_id,
            period_start=snapshot.period.start_date,
            period_end=snapshot.period.end_date,
            status=STATUS_INSUFFICIENT_DATA,
            provider=None,
            model=None,
            snapshot_hash=snapshot_hash,
            snapshot_json=snapshot_json,
            result_json=_result_json(payload),
            confidence=payload.confidence.level,
            confidence_score=payload.confidence.score,
            error_code=None,
            idempotency_key=idempotency_key,
            created_by_user_id=actor.id,
            created_at=utcnow(),
            completed_at=utcnow(),
        )
        db.add(analysis)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = _find_existing(db, business_id=business_id, idempotency_key=idempotency_key)
            if existing is None:
                raise
            return _handle_existing(existing, close_id=close_id, db=db, business_id=business_id, actor=actor, request=request)
        db.refresh(analysis)
        record_audit(
            db,
            action=AUDIT_INSUFFICIENT,
            resource_type="ai_financial_analysis",
            resource_id=analysis.id,
            business_id=business_id,
            actor=actor,
            request=request,
            metadata={
                "analysis_id": analysis.id,
                "close_id": close_id,
                "snapshot_hash": snapshot_hash,
                "confidence": analysis.confidence,
                "latency_ms": int((perf_counter() - started) * 1000),
            },
        )
        db.commit()
        return AIAnalysisExecution(analysis=analysis, created=True, replayed=False)

    existing = _find_existing(db, business_id=business_id, idempotency_key=idempotency_key)
    reclaimed = False
    if existing is not None:
        if existing.close_id == close_id and existing.status == STATUS_FAILED and existing.error_code in PRE_CALL_SAFE_ERROR_CODES:
            reclaimed = _try_reclaim_pre_call_failure(
                db, existing, snapshot_hash=snapshot_hash, snapshot_json=snapshot_json
            )
            if reclaimed:
                analysis = existing
                reserved = True
            else:
                existing = _find_existing(db, business_id=business_id, idempotency_key=idempotency_key)
                return _handle_existing(existing, close_id=close_id, db=db, business_id=business_id, actor=actor, request=request)
        else:
            return _handle_existing(existing, close_id=close_id, db=db, business_id=business_id, actor=actor, request=request)

    # Réservation atomique AVANT appel provider.
    if not reclaimed:
        analysis, reserved = _reserve_analysis(
            db,
            business_id=business_id,
            close_id=close_id,
            account_id=snapshot.close.account_id,
            period_start=snapshot.period.start_date,
            period_end=snapshot.period.end_date,
            snapshot_hash=snapshot_hash,
            snapshot_json=snapshot_json,
            idempotency_key=idempotency_key,
            actor=actor,
        )
        if not reserved:
            return _handle_existing(analysis, close_id=close_id, db=db, business_id=business_id, actor=actor, request=request)

    record_audit(
        db,
        action=AUDIT_REQUESTED,
        resource_type="ai_financial_analysis",
        resource_id=analysis.id,
        business_id=business_id,
        actor=actor,
        request=request,
        metadata={
            "analysis_id": analysis.id,
            "close_id": close_id,
            "snapshot_hash": snapshot_hash,
        },
    )
    db.commit()

    provider_name = getattr(provider, "name", None) if provider is not None else None
    model_name = None
    provider_request_id = None
    usage = None
    routing = None
    fallback_used = False
    external_call_attempted = False
    try:
        resolved_provider = provider or build_financial_analysis_provider()
        provider_name = getattr(resolved_provider, "name", provider_name)
        # Le provider "none" ne fait aucun appel réseau : son erreur doit rester
        # une erreur pré-appel, reprenable avec la même clé après configuration.
        external_call_attempted = (provider_name or "none") != "none"
        with _bound_ai_call(
            db,
            feature="analyze_financial_snapshot",
            call_type="llm",
            merchant_id=business_id,
            user_id=actor.id if actor else None,
            channel="web",
            correlation_id=analysis.id,
        ):
            result = resolved_provider.analyze(snapshot)
            # analyze peut être async; la factory retourne un provider async.
            if hasattr(result, "__await__"):
                import asyncio

                try:
                    asyncio.get_running_loop()
                except RuntimeError:
                    result = asyncio.run(result)
                else:
                    raise AIAnalysisServiceError(
                        "Appel provider async non supporté dans ce contexte.",
                        status_code=500,
                        error_code="async_context_unsupported",
                    )
        provider_name = result.provider or provider_name
        model_name = result.model
        provider_request_id = getattr(result, "provider_request_id", None)
        usage = getattr(result, "usage", None)
        routing = getattr(result, "routing", None)
        fallback_used = bool(getattr(result, "fallback_used", False))
        payload = _validate_and_normalize_result(result.payload, snapshot=snapshot)
    except AIAnalysisServiceError as exc:
        effective_code = exc.error_code
        if external_call_attempted and effective_code in PRE_CALL_SAFE_ERROR_CODES:
            effective_code = "provider_error"
        _finalize(db, analysis, status=STATUS_FAILED, provider=provider_name, model=model_name, payload=None, error_code=effective_code)
        record_audit(
            db,
            action=AUDIT_FAILED,
            resource_type="ai_financial_analysis",
            resource_id=analysis.id,
            business_id=business_id,
            actor=actor,
            request=request,
            status="failure",
            metadata={
                "analysis_id": analysis.id,
                "close_id": close_id,
                "snapshot_hash": snapshot_hash,
                "provider": provider_name,
                "model": model_name,
                "latency_ms": int((perf_counter() - started) * 1000),
                "error_code": effective_code,
                "original_error_code": exc.error_code,
                "external_call_attempted": external_call_attempted,
            },
        )
        db.commit()
        raise
    except Exception as exc:
        mapped = _provider_error(exc)
        effective_code = mapped.error_code
        if external_call_attempted and effective_code in PRE_CALL_SAFE_ERROR_CODES:
            effective_code = "provider_error"
        _finalize(db, analysis, status=STATUS_FAILED, provider=provider_name, model=model_name, payload=None, error_code=effective_code)
        record_audit(
            db,
            action=AUDIT_FAILED,
            resource_type="ai_financial_analysis",
            resource_id=analysis.id,
            business_id=business_id,
            actor=actor,
            request=request,
            status="failure",
            metadata={
                "analysis_id": analysis.id,
                "close_id": close_id,
                "snapshot_hash": snapshot_hash,
                "provider": provider_name,
                "model": model_name,
                "latency_ms": int((perf_counter() - started) * 1000),
                "error_code": effective_code,
                "original_error_code": mapped.error_code,
                "external_call_attempted": external_call_attempted,
            },
        )
        db.commit()
        if effective_code != mapped.error_code:
            raise AIAnalysisServiceError(mapped.message, status_code=mapped.status_code, error_code=effective_code) from exc
        raise mapped from exc

    _finalize(
        db,
        analysis,
        status=STATUS_COMPLETED,
        provider=provider_name,
        model=model_name,
        payload=payload,
        error_code=None,
    )
    record_audit(
        db,
        action=AUDIT_COMPLETED,
        resource_type="ai_financial_analysis",
        resource_id=analysis.id,
        business_id=business_id,
        actor=actor,
        request=request,
        metadata={
            "analysis_id": analysis.id,
            "close_id": close_id,
            "snapshot_hash": snapshot_hash,
            "provider": provider_name,
            "model": model_name,
            "latency_ms": int((perf_counter() - started) * 1000),
            "confidence": payload.confidence.level,
            "provider_request_id": provider_request_id,
            "usage": usage,
            "routing": routing,
            "fallback_used": fallback_used,
        },
    )
    db.commit()
    return AIAnalysisExecution(analysis=analysis, created=True, replayed=False)


async def explain_snapshot_for_chat(
    db: Session,
    *,
    business_id: str,
    close_id: str,
    provider=None,
) -> FinancialAnalysisResultPayload:
    """Analyse une clôture pour une réponse conversationnelle, sans écriture.

    Cette fonction réutilise le snapshot, le provider et la validation métier du
    service d'analyse. Elle ne persiste volontairement pas d'analyse : le chat
    affiche une réponse explicative, tandis que l'historique Web reste réservé
    aux analyses explicitement lancées depuis l'écran Analyses.
    """
    try:
        snapshot = build_reconciliation_snapshot(
            db, business_id=business_id, close_id=close_id
        )
    except FinancialSnapshotError as exc:
        raise AIAnalysisServiceError(
            exc.message, status_code=exc.status_code, error_code="snapshot_error"
        ) from exc

    if not snapshot.quality.sufficient_for_analysis:
        return _insufficient_data_payload(snapshot)

    try:
        resolved_provider = provider or build_financial_analysis_provider()
        with _bound_ai_call(
            db,
            feature="analyze_financial_snapshot",
            call_type="llm",
            merchant_id=business_id,
            channel="chat",
            correlation_id=close_id,
        ):
            result = resolved_provider.analyze(snapshot)
            if inspect.isawaitable(result):
                result = await result
        return _validate_and_normalize_result(result.payload, snapshot=snapshot)
    except AIAnalysisServiceError:
        raise
    except Exception as exc:
        raise _provider_error(exc) from exc


def list_analyses(
    db: Session,
    *,
    business_id: str,
    limit: int = 20,
) -> list[AIFinancialAnalysis]:
    safe_limit = min(max(limit, 1), 50)
    return list(
        db.execute(
            select(AIFinancialAnalysis)
            .where(AIFinancialAnalysis.business_id == business_id)
            .order_by(AIFinancialAnalysis.created_at.desc(), AIFinancialAnalysis.id.desc())
            .limit(safe_limit)
        )
        .scalars()
        .all()
    )


def get_analysis(db: Session, *, business_id: str, analysis_id: str) -> AIFinancialAnalysis:
    analysis = db.execute(
        select(AIFinancialAnalysis).where(
            AIFinancialAnalysis.id == analysis_id,
            AIFinancialAnalysis.business_id == business_id,
        )
    ).scalar_one_or_none()
    if analysis is None:
        raise AIAnalysisServiceError("Analyse introuvable.", status_code=404, error_code="not_found")
    return analysis
