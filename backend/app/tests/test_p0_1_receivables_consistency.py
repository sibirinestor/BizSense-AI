"""P0-1 / D3 — cohérence des créances restantes.

Le reste à recouvrer vient uniquement de `CustomerReceivable.outstanding_amount`
filtré par le helper central `receivable_rules`. `Sale.amount_due` est un
montant d'émission figé et ne doit jamais servir de reste après remboursement.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import select

from app.models.finance import CustomerReceivable
from app.models.sales import Sale
from app.services.business_advisor import open_receivables
from app.services.business_intelligence_service import (
    _receivables_summary,
    build_daily_report,
)
from app.services.confirmation_service import get_open_receivable
from app.services.receivable_rules import (
    assess_receivable,
    has_inconsistent_receivable_state,
    is_open_receivable,
    receivable_remaining,
    sum_open_receivables,
)
from app.services.weekly_summary_service import build_weekly_summary

CANONICAL_STATUSES = {"open", "partially_paid", "settled"}


# ---------------------------------------------------------------------------
# Helper pur (sans base de données)
# ---------------------------------------------------------------------------


def _row(status, outstanding_amount):
    return SimpleNamespace(status=status, outstanding_amount=outstanding_amount)


def test_helper_canonical_and_legacy_open_statuses():
    assert is_open_receivable(_row("open", 10000))
    assert receivable_remaining(_row("open", 10000)) == 10000
    assert is_open_receivable(_row("partially_paid", 4000))
    assert receivable_remaining(_row("partially_paid", 4000)) == 4000

    legacy = assess_receivable(_row("partial", 2500))
    assert legacy.is_open is True
    assert legacy.reason == "open_legacy_alias"
    assert legacy.canonical_remaining_amount == 2500
    assert legacy.is_inconsistent is False


def test_helper_closed_zero_and_inconsistent_states():
    settled = assess_receivable(_row("settled", 0))
    assert settled.is_open is False and settled.is_settled is True
    assert settled.is_inconsistent is False

    settled_positive = assess_receivable(_row("settled", 3000))
    assert settled_positive.is_open is False
    assert settled_positive.is_inconsistent is True
    assert settled_positive.canonical_remaining_amount == 0
    assert settled_positive.source_outstanding_amount == 3000

    unknown = assess_receivable(_row("en_attente", 2000))
    assert unknown.is_open is False and unknown.is_inconsistent is True
    assert unknown.reason == "unknown_status"

    zero_open = assess_receivable(_row("open", 0))
    assert zero_open.is_open is False and zero_open.is_inconsistent is True

    negative = assess_receivable(_row("open", -100))
    assert negative.is_open is False and negative.is_inconsistent is True
    assert negative.canonical_remaining_amount == 0
    assert negative.source_outstanding_amount == -100


def test_helper_missing_or_invalid_amount_is_not_invented():
    missing = assess_receivable(SimpleNamespace(status="open"))
    assert missing.source_outstanding_amount is None
    assert missing.is_open is False
    assert missing.is_inconsistent is True
    assert missing.reason == "missing_or_invalid_outstanding_amount"

    invalid = assess_receivable(_row("partially_paid", "abc"))
    assert invalid.source_outstanding_amount is None
    assert invalid.is_open is False

    none_amount = assess_receivable(_row("open", None))
    assert none_amount.source_outstanding_amount is None
    assert none_amount.canonical_remaining_amount == 0


def test_helper_sum_never_counts_twice_or_negatively():
    rows = [
        _row("open", 10000),
        _row("partially_paid", 4000),
        _row("settled", 6000),
        _row("open", -500),
        _row("inconnu", 2000),
    ]
    assert sum_open_receivables(rows) == 14000
    assert sum(
        1 for row in rows if has_inconsistent_receivable_state(row)
    ) == 3


# ---------------------------------------------------------------------------
# Intégration API + parité BI / Advisor / Weekly
# ---------------------------------------------------------------------------


def _api_customer(client, name="Ama"):
    response = client.post("/api/customers", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def _confirmed_credit(client, customer_id, *, total=10000, paid=0, due_date=None):
    sale = client.post(
        "/api/sales",
        json={
            "customer_id": customer_id,
            "lines": [{"description": "Marchandise", "quantity": 1, "unit_price": total}],
            "amount_paid": paid,
            "payment_method": "cash" if paid else None,
            "due_date": due_date,
        },
    )
    assert sale.status_code == 201, sale.text
    confirmed = client.post(f"/api/sales/{sale.json()['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _repay(client, receivable_id, amount, key):
    response = client.post(
        f"/api/receivables/{receivable_id}/repayments",
        json={"amount": amount, "payment_method": "cash"},
        headers={"Idempotency-Key": key},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def _receivable_for_sale(db_session, sale_id):
    return db_session.execute(
        select(CustomerReceivable).where(CustomerReceivable.sale_id == sale_id)
    ).scalar_one()


def _all_receivables(db_session, business_id):
    db_session.expire_all()
    return list(
        db_session.execute(
            select(CustomerReceivable).where(CustomerReceivable.business_id == business_id)
        ).scalars().all()
    )


def _encours(db_session, business_id):
    db_session.expire_all()
    bi = build_daily_report(db_session, business_id=business_id)
    advisor_total, _rows = open_receivables(db_session, business_id=business_id, limit=100)
    weekly = build_weekly_summary(db_session, business_id=business_id)
    return {
        "bi": bi.receivables.outstanding,
        "advisor": advisor_total,
        "weekly": weekly.receivables.total_outstanding,
        "bi_report": bi,
        "weekly_summary": weekly,
    }


def _assert_parity(db_session, business_id, expected):
    values = _encours(db_session, business_id)
    assert values["bi"] == expected
    assert values["advisor"] == expected
    assert values["weekly"] == expected
    return values


def _assert_no_partial_written(db_session, business_id):
    statuses = {row.status for row in _all_receivables(db_session, business_id)}
    assert statuses <= CANONICAL_STATUSES


def test_full_credit_sale_counts_once_everywhere(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    customer = _api_customer(client)
    sale = _confirmed_credit(client, customer["id"], total=10000, paid=0)

    receivable = _receivable_for_sale(db_session, sale["id"])
    assert receivable.status == "open"
    assert receivable.outstanding_amount == 10000
    assert db_session.get(Sale, sale["id"]).amount_due == 10000

    _assert_parity(db_session, business_id, 10000)
    _assert_no_partial_written(db_session, business_id)


def test_partially_paid_sale_counts_remainder(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    customer = _api_customer(client)
    sale = _confirmed_credit(client, customer["id"], total=10000, paid=4000)

    receivable = _receivable_for_sale(db_session, sale["id"])
    assert receivable.status == "open"
    assert receivable.outstanding_amount == 6000

    _assert_parity(db_session, business_id, 6000)
    _assert_no_partial_written(db_session, business_id)


def test_partial_repayments_then_full_settlement(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    customer = _api_customer(client)
    sale = _confirmed_credit(client, customer["id"], total=10000, paid=0)
    receivable = _receivable_for_sale(db_session, sale["id"])

    _repay(client, receivable.id, 2000, "p01-first-repay")
    db_session.expire_all()
    receivable = db_session.get(CustomerReceivable, receivable.id)
    assert receivable.status == "partially_paid"
    assert receivable.outstanding_amount == 8000
    _assert_parity(db_session, business_id, 8000)

    _repay(client, receivable.id, 3000, "p01-second-repay")
    db_session.expire_all()
    receivable = db_session.get(CustomerReceivable, receivable.id)
    assert receivable.status == "partially_paid"
    assert receivable.outstanding_amount == 5000
    _assert_parity(db_session, business_id, 5000)

    _repay(client, receivable.id, 5000, "p01-final-repay")
    db_session.expire_all()
    receivable = db_session.get(CustomerReceivable, receivable.id)
    assert receivable.status == "settled"
    assert receivable.outstanding_amount == 0

    # Le champ documentaire reste figé à l'émission ; il ne sert jamais de reste.
    assert db_session.get(Sale, sale["id"]).amount_due == 10000
    _assert_parity(db_session, business_id, 0)
    _assert_no_partial_written(db_session, business_id)


def test_partially_paid_overdue_is_counted_once(client, db_session, auth_context):
    business_id = auth_context["business_id"]
    customer = _api_customer(client)
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    sale = _confirmed_credit(
        client, customer["id"], total=10000, paid=0, due_date=yesterday
    )
    receivable = _receivable_for_sale(db_session, sale["id"])
    _repay(client, receivable.id, 4000, "p01-overdue-partial")
    db_session.expire_all()

    # SQLite rend `due_date` naive : on appelle le résumé BI avec un `now`
    # naive aligné pour isoler D3 (l'inclusion du partially_paid) sans
    # toucher à la sémantique temporelle D5 du code.
    naive_now = datetime.now(timezone.utc).replace(tzinfo=None)
    overdue_count, overdue_amount, _dtc, _dta, outstanding = _receivables_summary(
        db_session, business_id, naive_now
    )
    assert outstanding == 6000
    assert overdue_count == 1
    assert overdue_amount == 6000

    advisor_total, _rows = open_receivables(
        db_session, business_id=business_id, limit=100
    )
    assert advisor_total == 6000
    weekly = build_weekly_summary(db_session, business_id=business_id)
    assert weekly.receivables.total_outstanding == 6000
    assert weekly.receivables.overdue_count == 1


def test_reference_dataset_bi_before_and_canonical_after(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    customer = _api_customer(client, name="Jeu Reference")
    rows_spec = [
        ("open", 10000, 10000),
        ("partially_paid", 4000, 6000),
        ("settled", 0, 6000),
        ("partial", 2500, 5000),
        ("settled", 3000, 3000),
        ("en_attente", 2000, 2000),
    ]
    for status, outstanding, original in rows_spec:
        db_session.add(
            CustomerReceivable(
                business_id=business_id,
                customer_id=customer["id"],
                original_amount=original,
                outstanding_amount=outstanding,
                currency="XOF",
                status=status,
            )
        )
    db_session.commit()

    rows = _all_receivables(db_session, business_id)
    legacy_bi_before = sum(
        int(r.outstanding_amount)
        for r in rows
        if r.status in ("open", "partial")
    )
    # Avant : la BI exclut R2 (partially_paid, 4 000). Après : elle est incluse.
    assert legacy_bi_before == 12500

    _assert_parity(db_session, business_id, 16500)

    by_status = {(r.status, r.outstanding_amount): r for r in rows}
    assert has_inconsistent_receivable_state(by_status[("settled", 3000)])
    assert has_inconsistent_receivable_state(by_status[("en_attente", 2000)])
    assert not has_inconsistent_receivable_state(by_status[("partial", 2500)])


def test_api_exposes_backend_open_and_inconsistent_flags(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    customer = _api_customer(client, name="Flags API")
    db_session.add_all(
        [
            CustomerReceivable(
                business_id=business_id,
                customer_id=customer["id"],
                original_amount=10000,
                outstanding_amount=4000,
                currency="XOF",
                status="partially_paid",
            ),
            CustomerReceivable(
                business_id=business_id,
                customer_id=customer["id"],
                original_amount=3000,
                outstanding_amount=3000,
                currency="XOF",
                status="settled",
            ),
        ]
    )
    db_session.commit()

    response = client.get("/api/receivables")
    assert response.status_code == 200, response.text
    by_outstanding = {row["outstanding_amount"]: row for row in response.json()}
    assert by_outstanding[4000]["is_open"] is True
    assert by_outstanding[4000]["is_inconsistent"] is False
    assert by_outstanding[3000]["is_open"] is False
    assert by_outstanding[3000]["is_inconsistent"] is True


def test_multiple_receivables_same_customer_counted_once(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    customer = _api_customer(client, name="Multi Creances")
    now = datetime.now(timezone.utc)
    oldest = CustomerReceivable(
        business_id=business_id,
        customer_id=customer["id"],
        original_amount=6000,
        outstanding_amount=6000,
        currency="XOF",
        status="open",
        created_at=now - timedelta(days=2),
        updated_at=now - timedelta(days=2),
    )
    newest = CustomerReceivable(
        business_id=business_id,
        customer_id=customer["id"],
        original_amount=4000,
        outstanding_amount=4000,
        currency="XOF",
        status="partially_paid",
        created_at=now - timedelta(days=1),
        updated_at=now - timedelta(days=1),
    )
    db_session.add_all([oldest, newest])
    db_session.commit()

    _assert_parity(db_session, business_id, 10000)

    selected = get_open_receivable(
        db_session, business_id=business_id, customer_id=customer["id"]
    )
    assert selected.id == oldest.id

    _repay(client, oldest.id, 1000, "p01-oldest-repay")
    _assert_parity(db_session, business_id, 9000)
    _assert_no_partial_written(db_session, business_id)


def test_reporting_reads_do_not_write_receivables(
    client, db_session, auth_context
):
    business_id = auth_context["business_id"]
    customer = _api_customer(client, name="Lecture Seule")
    db_session.add(
        CustomerReceivable(
            business_id=business_id,
            customer_id=customer["id"],
            original_amount=5000,
            outstanding_amount=2500,
            currency="XOF",
            status="partial",
        )
    )
    db_session.commit()

    before = {
        row.id: (row.status, row.outstanding_amount)
        for row in _all_receivables(db_session, business_id)
    }
    _assert_parity(db_session, business_id, 2500)
    _encours(db_session, business_id)

    after = {
        row.id: (row.status, row.outstanding_amount)
        for row in _all_receivables(db_session, business_id)
    }
    assert after == before


def test_get_receivable_customer_name_survives_expunge(client, db_session, auth_context):
    # Sans eager-load, l'accès paresseux à `customer` après expunge lève
    # DetachedInstanceError ; le nom doit rester lisible hors session.
    from app.services.receivable_service import get_receivable

    customer = _api_customer(client, name="Expunge Test")
    sale = _confirmed_credit(client, customer["id"], total=10000, paid=0)
    receivable = _receivable_for_sale(db_session, sale["id"])

    loaded = get_receivable(
        db_session,
        business_id=auth_context["business_id"],
        receivable_id=receivable.id,
    )
    db_session.expunge_all()

    assert loaded.customer_name == "Expunge Test"
