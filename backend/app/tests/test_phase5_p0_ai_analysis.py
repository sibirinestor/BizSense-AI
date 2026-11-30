from __future__ import annotations

import json
import threading
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import pytest

from app.db.session import SessionLocal
from app.models.accounting import DailyAccountClose
from app.models.ai_analysis import AIFinancialAnalysis
from app.models.audit import AuditLog
from app.models.enums import PaymentMethod, TransactionStatus, TransactionType
from app.models.finance import Transaction
from app.models.merchant import FinancialAccount
from app.services.financial_analysis_provider import (
    FinancialAnalysisAuthenticationError,
    FinancialAnalysisDisabled,
    FinancialAnalysisPaymentRequired,
    FinancialAnalysisRateLimited,
    FinancialAnalysisResult,
    FinancialAnalysisTimeout,
    FinancialAnalysisUnavailable,
)
from app.services.financial_analysis_service import (
    STATUS_COMPLETED,
    STATUS_INSUFFICIENT_DATA,
    explain_reconciliation,
)
from app.tests.conftest import register_user


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _account(
    db,
    *,
    business_id: str,
    name: str = "Caisse cash",
    opening_balance: int = 0,
    account_type: str = "cash",
) -> FinancialAccount:
    account = FinancialAccount(
        business_id=business_id,
        name=name,
        account_type=account_type,
        currency="XOF",
        opening_balance=opening_balance,
        current_balance=opening_balance,
        created_at=_now() - timedelta(days=30),
        updated_at=_now(),
    )
    db.add(account)
    db.flush()
    return account


def _tx(db, *, business_id: str, account_id: str, tx_type: TransactionType, amount: int, occurred_at: datetime):
    tx = Transaction(
        business_id=business_id,
        account_id=account_id,
        type=tx_type,
        status=TransactionStatus.CONFIRMED,
        amount=amount,
        currency="XOF",
        payment_method=PaymentMethod.CASH,
        category="test",
        description="vente test",
        occurred_at=occurred_at,
    )
    db.add(tx)
    db.flush()
    return tx


def _close(db, *, business_id: str, account_id: str, close_date: date, theoretical: int, declared: int) -> DailyAccountClose:
    close = DailyAccountClose(
        business_id=business_id,
        account_id=account_id,
        close_date=close_date,
        theoretical_balance=theoretical,
        declared_balance=declared,
        difference=declared - theoretical,
        currency="XOF",
        status="closed",
        idempotency_key=f"test-close-{uuid4().hex}",
        closed_at=_now(),
    )
    db.add(close)
    db.flush()
    return close


def _seed_balanced(db, *, business_id: str, close_date: date | None = None):
    close_date = close_date or date.today()
    account = _account(db, business_id=business_id, opening_balance=5000)
    _tx(
        db,
        business_id=business_id,
        account_id=account.id,
        tx_type=TransactionType.CASH_SALE,
        amount=2000,
        occurred_at=datetime.combine(close_date, time(9, 0), tzinfo=timezone.utc),
    )
    close = _close(db, business_id=business_id, account_id=account.id, close_date=close_date, theoretical=7000, declared=7000)
    db.commit()
    return account, close


def _seed_positive_gap(db, *, business_id: str):
    close_date = date.today()
    account = _account(db, business_id=business_id, opening_balance=5000)
    _tx(db, business_id=business_id, account_id=account.id, tx_type=TransactionType.CASH_SALE, amount=2000, occurred_at=datetime.combine(close_date, time(9, 0), tzinfo=timezone.utc))
    close = _close(db, business_id=business_id, account_id=account.id, close_date=close_date, theoretical=7000, declared=7500)
    db.commit()
    return close


def _seed_negative_gap(db, *, business_id: str):
    close_date = date.today()
    account = _account(db, business_id=business_id, opening_balance=5000)
    _tx(db, business_id=business_id, account_id=account.id, tx_type=TransactionType.CASH_SALE, amount=2000, occurred_at=datetime.combine(close_date, time(9, 0), tzinfo=timezone.utc))
    close = _close(db, business_id=business_id, account_id=account.id, close_date=close_date, theoretical=7000, declared=6500)
    db.commit()
    return close


class FakeProvider:
    name = "fake"

    def __init__(self, payload: dict | None = None, exc: Exception | None = None):
        self.payload = payload
        self.exc = exc
        self.calls = 0
        self.snapshots = []

    async def analyze(self, snapshot):
        self.calls += 1
        self.snapshots.append(snapshot)
        if self.exc is not None:
            raise self.exc
        return FinancialAnalysisResult(provider="fake", model="fake-model", payload=self.payload)


def _valid_payload(snapshot_like=None):
    # Montants doivent correspondre aux références du snapshot; on utilise les références classiques du seed.
    return {
        "summary": "Écart analysé sur la base des données disponibles.",
        "facts": [
            {"statement": "Solde théorique calculé par le backend.", "reference": "close.theoretical_balance", "amount": 7000},
            {"statement": "Solde déclaré par le commerçant.", "reference": "close.declared_balance", "amount": 7000},
        ],
        "hypotheses": [
            {"statement": "Aucune anomalie évidente.", "reason": "Les soldes concordent.", "confidence": "low"}
        ],
        "missing_data": [],
        "recommendations": [
            {"action": "Continuer les clôtures quotidiennes.", "priority": "low"}
        ],
        "confidence": {"level": "high", "score": 90, "reasons": ["backend"]},
    }


def _payload_for_close(close: DailyAccountClose):
    return {
        "summary": "Analyse de la clôture.",
        "facts": [
            {"statement": "Solde théorique.", "reference": "close.theoretical_balance", "amount": close.theoretical_balance},
            {"statement": "Solde déclaré.", "reference": "close.declared_balance", "amount": close.declared_balance},
            {"statement": "Écart.", "reference": "close.difference", "amount": close.difference},
        ],
        "hypotheses": [],
        "missing_data": [],
        "recommendations": [],
        "confidence": {"level": "medium", "score": 50, "reasons": ["model"]},
    }


def _auth_header(client, email="merchant@example.com"):
    return register_user(client, email=email)["headers"]


# 1. Analyse réussie avec provider simulé injecté
def test_successful_analysis_with_injected_provider(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))

    from app.services import financial_analysis_service as svc

    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda settings=None, **kw: provider
    try:
        resp = client.post(
            "/api/ai/explain-reconciliation",
            json={"close_id": close.id},
            headers={"Idempotency-Key": "idem-success-001"},
        )
    finally:
        svc.build_financial_analysis_provider = old

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == STATUS_COMPLETED
    assert body["close_id"] == close.id
    assert body["provider"] == "fake"
    assert body["snapshot_hash"]
    assert body["result"]["summary"]
    assert body["result"]["confidence"]["level"] in {"low", "medium", "high"}
    assert "snapshot_json" not in body
    assert provider.calls == 1


# 2. Snapshot insuffisant sans appel provider
def test_insufficient_snapshot_does_not_call_provider(client, db_session, auth_context):
    close_date = date.today()
    account = _account(db_session, business_id=auth_context["business_id"], opening_balance=0)
    close = _close(db_session, business_id=auth_context["business_id"], account_id=account.id, close_date=close_date, theoretical=0, declared=0)
    db_session.commit()
    provider = FakeProvider(payload=_valid_payload())

    from app.services import financial_analysis_service as svc

    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda settings=None, **kw: provider
    try:
        resp = client.post(
            "/api/ai/explain-reconciliation",
            json={"close_id": close.id},
            headers={"Idempotency-Key": "idem-insufficient-001"},
        )
    finally:
        svc.build_financial_analysis_provider = old

    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == STATUS_INSUFFICIENT_DATA
    assert provider.calls == 0
    assert body["result"]["missing_data"]
    assert body["result"]["confidence"]["level"] in {"low", "medium", "high"}


# 3. Écart positif
def test_positive_gap_analysis(client, db_session, auth_context):
    close = _seed_positive_gap(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-pos-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 201
    facts = resp.json()["result"]["facts"]
    assert any(f["reference"] == "close.difference" and f["amount"] == close.difference for f in facts)


# 4. Écart négatif
def test_negative_gap_analysis(client, db_session, auth_context):
    close = _seed_negative_gap(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-neg-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 201
    facts = resp.json()["result"]["facts"]
    assert any(f["reference"] == "close.difference" and f["amount"] == close.difference for f in facts)


# 5. Situation équilibrée avec activité
def test_balanced_with_activity(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-bal-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 201
    assert resp.json()["result"]["confidence"]["level"] in {"low", "medium", "high"}


# 6. Montant inventé rejeté
def test_invented_amount_rejected(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    payload = _payload_for_close(close)
    payload["hypotheses"] = [{"statement": "Il manque 99999 FCFA.", "reason": "Estimation.", "confidence": "low"}]
    provider = FakeProvider(payload=payload)
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-invented-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 502
    analysis = db_session.query(AIFinancialAnalysis).filter_by(close_id=close.id).first()
    assert analysis is not None
    assert analysis.status == "failed"


# 7. Référence inconnue rejetée
def test_unknown_reference_rejected(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    payload = _payload_for_close(close)
    payload["facts"].append({"statement": "Fake", "reference": "close.unknown_field", "amount": 1})
    provider = FakeProvider(payload=payload)
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-unknown-ref-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 502


# 8. Montant différent de la référence rejeté
def test_amount_mismatch_rejected(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    payload = _payload_for_close(close)
    payload["facts"][0]["amount"] = close.theoretical_balance + 1
    provider = FakeProvider(payload=payload)
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-mismatch-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 502


# 9. JSON métier invalide rejeté
def test_invalid_business_json_rejected(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload={"summary": "x"})  # manque champs requis
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-invalid-json-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 502


# 10. Provider désactivé
def test_provider_disabled(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(exc=FinancialAnalysisDisabled("disabled"))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-disabled-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 503


# 11. Provider indisponible
def test_provider_unavailable(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(exc=FinancialAnalysisUnavailable("down"))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-unavail-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 503


@pytest.mark.parametrize(
    "exc,expected_status,expected_code",
    [
        (FinancialAnalysisPaymentRequired("402"), 402, "payment_required"),
        (FinancialAnalysisAuthenticationError("403"), 403, "authentication_error"),
        (FinancialAnalysisRateLimited("429"), 429, "rate_limited"),
    ],
)
def test_provider_terminal_errors_keep_their_status(
    client, db_session, auth_context, exc, expected_status, expected_code
):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(exc=exc)
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post(
            "/api/ai/explain-reconciliation",
            json={"close_id": close.id},
            headers={"Idempotency-Key": f"idem-terminal-{expected_status:03d}"},
        )
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == expected_status
    assert resp.headers.get("X-Error-Code") == expected_code


# 12. Timeout
def test_provider_timeout(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(exc=FinancialAnalysisTimeout("timeout"))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-timeout-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 503
    analysis = db_session.query(AIFinancialAnalysis).filter_by(close_id=close.id).first()
    assert analysis.status == "failed"
    assert analysis.error_code == "timeout"


# 13. Isolation entre deux commerces
def test_business_isolation(client, db_session, auth_context, raw_client):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-iso-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 201
    analysis_id = resp.json()["id"]

    other = register_user(raw_client, email="other@example.com")
    # autre commerce ne peut pas lire
    r = raw_client.get(f"/api/ai/analyses/{analysis_id}", headers=other["headers"])
    assert r.status_code == 404
    # autre commerce ne peut pas demander analyse sur close étrangère
    r2 = raw_client.post(
        "/api/ai/explain-reconciliation",
        json={"close_id": close.id},
        headers={**other["headers"], "Idempotency-Key": "idem-iso-foreign-001"},
    )
    assert r2.status_code == 404


# 14. Permission refusée
def test_permission_denied(raw_client):
    user = register_user(raw_client, email="noperm@example.com")
    # retirer les permissions en testant avec un token invalide de role? plus simple: créer user sans permission via DB
    from app.db.session import SessionLocal
    from app.models.merchant import User
    db = SessionLocal()
    try:
        u = db.get(User, user["user"]["id"])
        u.role = "support"  # support n'a pas AI_ANALYSIS_*
        db.commit()
    finally:
        db.close()
    # Le token existant contient sub; get_current_user relit le user en DB, donc role effectif est support.
    resp = raw_client.get("/api/ai/analyses", headers=user["headers"])
    assert resp.status_code == 403


# 15. Historique sans recalcul
def test_history_does_not_recompute_snapshot(client, db_session, auth_context, monkeypatch):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        create = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-hist-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert create.status_code == 201
    analysis_id = create.json()["id"]

    def _boom(*args, **kwargs):
        raise AssertionError("snapshot recomputed")

    monkeypatch.setattr("app.services.financial_snapshot_service.build_reconciliation_snapshot", _boom)
    monkeypatch.setattr("app.services.financial_analysis_service.build_reconciliation_snapshot", _boom)

    r = client.get(f"/api/ai/analyses/{analysis_id}")
    assert r.status_code == 200
    assert r.json()["id"] == analysis_id
    listing = client.get("/api/ai/analyses")
    assert listing.status_code == 200
    assert any(item["id"] == analysis_id for item in listing.json())


# 16. Replay idempotent
def test_idempotent_replay(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        r1 = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-replay-001"})
        r2 = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-replay-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert r1.status_code == 201
    assert r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]
    assert provider.calls == 1


# 17. Même clé avec une autre clôture
def test_same_idempotency_key_different_close_conflicts(client, db_session, auth_context):
    close1 = _seed_positive_gap(db_session, business_id=auth_context["business_id"])
    # second close on another account/same business
    account2 = _account(
        db_session,
        business_id=auth_context["business_id"],
        name="Mobile Money",
        opening_balance=1000,
        account_type="mobile_money",
    )
    close_date = date.today()
    _tx(db_session, business_id=auth_context["business_id"], account_id=account2.id, tx_type=TransactionType.MOBILE_MONEY_SALE, amount=500, occurred_at=datetime.combine(close_date, time(10, 0), tzinfo=timezone.utc))
    close2 = _close(db_session, business_id=auth_context["business_id"], account_id=account2.id, close_date=close_date, theoretical=1500, declared=1500)
    db_session.commit()

    provider = FakeProvider(payload=_payload_for_close(close1))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        r1 = client.post("/api/ai/explain-reconciliation", json={"close_id": close1.id}, headers={"Idempotency-Key": "idem-conflict-001"})
        provider.payload = _payload_for_close(close2)
        r2 = client.post("/api/ai/explain-reconciliation", json={"close_id": close2.id}, headers={"Idempotency-Key": "idem-conflict-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert r1.status_code == 201
    assert r2.status_code == 409


# 18. Deux requêtes simultanées avec la même clé
def test_concurrent_same_idempotency_key_single_provider_call(db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    results = []
    errors = []

    def worker():
        db = SessionLocal()
        try:
            exec_result = explain_reconciliation(
                db,
                business_id=auth_context["business_id"],
                close_id=close.id,
                idempotency_key="idem-concurrent-001",
                actor=db.get(type(auth_context["user"] and __import__('app.models.merchant', fromlist=['User']).User), auth_context["user"]["id"]),
                provider=provider,
            )
            results.append(exec_result)
        except Exception as exc:
            errors.append(exc)
        finally:
            db.close()

    # Simplifier: récupérer l'utilisateur via une session
    db_user = SessionLocal()
    from app.models.merchant import User
    actor = db_user.get(User, auth_context["user"]["id"])
    db_user.close()

    barrier = threading.Barrier(2)

    def worker_with_barrier():
        db = SessionLocal()
        try:
            barrier.wait(timeout=5)
            exec_result = explain_reconciliation(
                db,
                business_id=auth_context["business_id"],
                close_id=close.id,
                idempotency_key="idem-concurrent-002",
                actor=actor,
                provider=provider,
            )
            results.append(("ok", exec_result.created, exec_result.replayed, exec_result.analysis.status))
        except Exception as exc:
            errors.append(exc)
        finally:
            db.close()

    t1 = threading.Thread(target=worker_with_barrier)
    t2 = threading.Thread(target=worker_with_barrier)
    t1.start(); t2.start()
    t1.join(timeout=30); t2.join(timeout=30)

    # Une doit réussir en création, l'autre soit replay soit 409 analysis_in_progress selon timing.
    assert provider.calls == 1
    statuses = [r for r in results]
    assert any(s[1] is True for s in statuses) or len(errors) == 1
    # Au moins un succès created; l'autre soit replay (200) soit erreur 409 in progress.
    from app.services.financial_analysis_service import AIAnalysisServiceError
    ok_created = [r for r in results if r[1] is True]
    ok_replayed = [r for r in results if r[2] is True]
    progress_errors = [e for e in errors if isinstance(e, AIAnalysisServiceError) and e.error_code == "analysis_in_progress"]
    assert len(ok_created) == 1
    assert len(ok_replayed) + len(progress_errors) == 1


# 19. Audit réussi
def test_audit_on_success(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-audit-ok-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 201
    actions = [a.action for a in db_session.query(AuditLog).filter(AuditLog.business_id == auth_context["business_id"]).all()]
    assert "ai.analysis.requested" in actions
    assert "ai.analysis.completed" in actions


# 20. Audit d'échec sans données sensibles
def test_audit_on_failure_has_no_sensitive_data(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    provider = FakeProvider(exc=FinancialAnalysisTimeout("timeout secret-sk-test"))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-audit-fail-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 503
    logs = db_session.query(AuditLog).filter(AuditLog.action == "ai.analysis.failed").all()
    assert logs
    raw = json.dumps([l.metadata_json for l in logs])
    assert "secret-sk-test" not in raw
    assert "Authorization" not in raw
    assert "Bearer" not in raw


# 21. Aucun effet de bord sur les données financières
def test_no_financial_side_effects(client, db_session, auth_context):
    _, close = _seed_balanced(db_session, business_id=auth_context["business_id"])
    from app.models.finance import CustomerReceivable

    before = {
        "tx": db_session.query(Transaction).count(),
        "accounts": [(a.id, a.current_balance, a.opening_balance) for a in db_session.query(FinancialAccount).all()],
        "closes": [(c.id, c.theoretical_balance, c.declared_balance, c.difference) for c in db_session.query(DailyAccountClose).all()],
        "receivables": [(r.id, r.outstanding_amount) for r in db_session.query(CustomerReceivable).all()],
    }
    provider = FakeProvider(payload=_payload_for_close(close))
    from app.services import financial_analysis_service as svc
    old = svc.build_financial_analysis_provider
    svc.build_financial_analysis_provider = lambda *a, **k: provider
    try:
        resp = client.post("/api/ai/explain-reconciliation", json={"close_id": close.id}, headers={"Idempotency-Key": "idem-no-sidefx-001"})
    finally:
        svc.build_financial_analysis_provider = old
    assert resp.status_code == 201
    after = {
        "tx": db_session.query(Transaction).count(),
        "accounts": [(a.id, a.current_balance, a.opening_balance) for a in db_session.query(FinancialAccount).all()],
        "closes": [(c.id, c.theoretical_balance, c.declared_balance, c.difference) for c in db_session.query(DailyAccountClose).all()],
        "receivables": [(r.id, r.outstanding_amount) for r in db_session.query(CustomerReceivable).all()],
    }
    assert before == after
