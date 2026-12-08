"""Tests mémoire métier Phase 2 : faits scopés, cycle de vie, dérivations.

La mémoire ne doit jamais écrire dans les tables financières : les seuls
effets attendus sont sur `business_memory_facts` (et, en lecture, les
dérivations calculées depuis l'historique confirmé existant).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models.business_memory import BusinessMemoryFact
from app.models.catalog import Product
from app.models.enums import PaymentMethod, SaleStatus, TransactionStatus, TransactionType
from app.models.finance import Customer, CustomerReceivable, Transaction
from app.models.sales import Sale, SaleLine
from app.models.suppliers import Supplier
from app.services.business_memory_service import (
    capture_stated_facts,
    confirm_fact,
    customer_payment_habits,
    expire_due_facts,
    forget_fact,
    format_memory_block,
    get_fact,
    list_active_facts,
    record_fact,
    retrieve_memory_context,
    usual_sale_price,
)

OTHER_BUSINESS = str(uuid4())


def _product(db_session, business_id: str, name: str = "Riz 25 kg", **kwargs) -> Product:
    product = Product(
        business_id=business_id,
        name=name,
        normalized_name=name.lower(),
        purchase_price=kwargs.get("purchase_price", 9000),
        sale_price=kwargs.get("sale_price", 11000),
    )
    db_session.add(product)
    db_session.commit()
    return product


def _confirmed_sale(db_session, business_id: str, product: Product, unit_price: int, when):
    sale = Sale(
        business_id=business_id,
        status=SaleStatus.CONFIRMED,
        sale_date=when,
        subtotal=unit_price,
        total_amount=unit_price,
        amount_paid=unit_price,
        amount_due=0,
    )
    db_session.add(sale)
    db_session.flush()
    db_session.add(
        SaleLine(
            business_id=business_id,
            sale_id=sale.id,
            product_id=product.id,
            description=product.name,
            quantity=Decimal("1"),
            unit="sac",
            unit_price=unit_price,
            line_total=unit_price,
            cost_price_snapshot=product.purchase_price,
        )
    )
    db_session.commit()
    return sale


def test_record_is_provisional_with_expiry_then_confirm(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    now = datetime.now(timezone.utc)

    fact = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.usual_purchase_price",
        value={"price_fcfa": 9500},
        product_id=product.id,
        now=now,
    )
    db_session.commit()
    assert fact.status == "provisional"
    assert fact.expires_at is not None
    expires = fact.expires_at
    if expires.tzinfo is None:  # SQLite rend des datetimes naïfs.
        expires = expires.replace(tzinfo=timezone.utc)
    assert (expires - now).days == 90
    assert fact.value_text == "9 500 FCFA"

    confirmed = confirm_fact(db_session, business_id=business_id, fact_id=fact.id, now=now)
    db_session.commit()
    assert confirmed.status == "confirmed"
    assert confirmed.last_verified_at is not None


def test_correction_supersedes_previous_fact(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)

    first = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.usual_sale_price",
        value={"price_fcfa": 11000},
        product_id=product.id,
    )
    db_session.commit()
    second = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.usual_sale_price",
        value={"price_fcfa": 12000},
        product_id=product.id,
    )
    db_session.commit()

    db_session.refresh(first)
    assert first.status == "superseded"
    assert first.active_key is None
    assert second.supersedes_id == first.id
    active = list_active_facts(db_session, business_id=business_id)
    assert [fact.id for fact in active] == [second.id]


def test_expired_fact_is_not_retrieved_as_current(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    long_ago = datetime.now(timezone.utc) - timedelta(days=100)
    fact = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.usual_sale_price",
        value={"price_fcfa": 11000},
        product_id=product.id,
        now=long_ago,
    )
    db_session.commit()

    retrieved = retrieve_memory_context(
        db_session, business_id=business_id, product_ids=(product.id,)
    )
    db_session.commit()
    assert retrieved == []
    db_session.refresh(fact)
    assert fact.status == "expired"


def test_forget_is_scoped_and_authorized(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    fact = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.note",
        value={"text": "Stocker au sec, loin de l'humidité."},
        product_id=product.id,
    )
    db_session.commit()

    # Autre commerce : invisible et rien à supprimer.
    assert get_fact(db_session, business_id=OTHER_BUSINESS, fact_id=fact.id) is None
    assert forget_fact(db_session, business_id=OTHER_BUSINESS, fact_id=fact.id) is False
    db_session.commit()
    assert get_fact(db_session, business_id=business_id, fact_id=fact.id) is not None

    assert forget_fact(db_session, business_id=business_id, fact_id=fact.id) is True
    db_session.commit()
    assert get_fact(db_session, business_id=business_id, fact_id=fact.id) is None


def test_record_rejects_unknown_key_sensitive_and_foreign_subject(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)

    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="product.unknown_key",
            value={"price_fcfa": 1000},
            product_id=product.id,
        )
    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="product.note",
            value={"text": "mon password est 1234"},
            product_id=product.id,
        )
    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="product.usual_sale_price",
            value={"price_fcfa": -5},
            product_id=product.id,
        )
    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="product.usual_sale_price",
            value={"price_fcfa": 1000},
            product_id=str(uuid4()),
        )
    db_session.rollback()


def test_idempotency_replay_returns_same_fact(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    kwargs = dict(
        business_id=business_id,
        fact_key="product.usual_purchase_price",
        value={"price_fcfa": 9000},
        product_id=product.id,
        idempotency_key="capture-test-1",
    )
    first = record_fact(db_session, **kwargs)
    db_session.commit()
    replay = record_fact(db_session, **kwargs)
    db_session.commit()
    assert replay.id == first.id
    assert len(list_active_facts(db_session, business_id=business_id)) == 1


def test_usual_sale_price_derived_from_confirmed_sales(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    now = datetime.now(timezone.utc)
    _confirmed_sale(db_session, business_id, product, 5000, now - timedelta(days=20))
    _confirmed_sale(db_session, business_id, product, 5000, now - timedelta(days=10))
    _confirmed_sale(db_session, business_id, product, 6000, now - timedelta(days=1))

    derived = usual_sale_price(db_session, business_id=business_id, product_id=product.id)
    assert derived is not None
    assert derived["price_fcfa"] == 5000
    assert derived["sample_count"] == 2
    assert derived["source"] == "derived_from_confirmed_sales"


def test_customer_payment_habits_derived_on_read(db_session, auth_context):
    business_id = auth_context["business_id"]
    customer = Customer(
        business_id=business_id, name="Kossi", normalized_name="kossi"
    )
    db_session.add(customer)
    db_session.flush()
    created = datetime.now(timezone.utc) - timedelta(days=10)
    receivable = CustomerReceivable(
        business_id=business_id,
        customer_id=customer.id,
        original_amount=10000,
        outstanding_amount=0,
        status="settled",
        created_at=created,
        updated_at=created + timedelta(days=5),
    )
    db_session.add(receivable)
    db_session.flush()
    db_session.add(
        Transaction(
            business_id=business_id,
            customer_id=customer.id,
            related_receivable_id=receivable.id,
            type=TransactionType.CUSTOMER_REPAYMENT,
            status=TransactionStatus.CONFIRMED,
            amount=10000,
            payment_method=PaymentMethod.CASH,
            category="remboursement",
            occurred_at=created + timedelta(days=5),
        )
    )
    db_session.commit()

    habits = customer_payment_habits(
        db_session, business_id=business_id, customer_id=customer.id
    )
    assert habits["settled_count"] == 1
    assert habits["avg_settle_days"] == 5.0
    assert habits["preferred_method"] == "cash"


def test_capture_stated_facts_and_supersession(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id, name="Riz 25 kg")
    supplier_a = Supplier(
        business_id=business_id, name="Grossiste A", normalized_name="grossiste a"
    )
    db_session.add(supplier_a)
    db_session.commit()

    created = capture_stated_facts(
        db_session,
        business_id=business_id,
        text="Mon fournisseur habituel pour le riz 25 kg c'est Grossiste A",
    )
    db_session.commit()
    assert len(created) == 1
    assert created[0].status == "provisional"
    assert created[0].fact_key == "product.preferred_supplier"

    created2 = capture_stated_facts(
        db_session,
        business_id=business_id,
        text="En fait mon fournisseur habituel pour le riz 25 kg c'est Grossiste B",
    )
    db_session.commit()
    assert len(created2) == 1
    db_session.refresh(created[0])
    assert created[0].status == "superseded"
    assert created2[0].supersedes_id == created[0].id

    prices = capture_stated_facts(
        db_session,
        business_id=business_id,
        text="Mon prix d'achat habituel pour le riz 25 kg est 9 500 FCFA",
    )
    db_session.commit()
    assert len(prices) == 1
    assert prices[0].fact_key == "product.usual_purchase_price"
    assert prices[0].value_text == "9 500 FCFA"


def test_format_block_distinguishes_provisional_and_confirmed(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    fact = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.usual_sale_price",
        value={"price_fcfa": 11000},
        product_id=product.id,
    )
    db_session.commit()

    block = format_memory_block([fact], max_chars=1200)
    assert "déclaré, non confirmé" in block

    confirm_fact(db_session, business_id=business_id, fact_id=fact.id)
    db_session.commit()
    block = format_memory_block([fact], max_chars=1200)
    assert "[confirmé]" in block
    assert "non confirmé" not in block


def _sim(client, number, text):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def test_memory_capture_never_writes_financial_rows(client, db_session):
    number = "+22881000910"
    _sim(client, number, "Bonjour")
    before = db_session.execute(select(func.count(Transaction.id))).scalar_one()

    response = _sim(
        client,
        number,
        "Mon fournisseur habituel pour le riz c'est Grossiste A",
    )
    assert response.status_code == 200, response.text

    after = db_session.execute(select(func.count(Transaction.id))).scalar_one()
    assert after == before
    assert client.get("/api/transactions").json() == []


def test_subject_exclusivity_and_label_cannot_bypass_owner_check(db_session, auth_context):
    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)

    # Un fait sans sujet ne prend aucun produit/client/fournisseur.
    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="business.goals",
            value={"text": "Vendre plus"},
            product_id=product.id,
        )
    # Un fait produit ne prend pas de client en plus.
    customer = Customer(business_id=business_id, name="Kossi", normalized_name="kossi")
    db_session.add(customer)
    db_session.commit()
    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="product.usual_sale_price",
            value={"price_fcfa": 11000},
            product_id=product.id,
            customer_id=customer.id,
        )
    # Fournir soi-même un libellé ne contourne jamais le contrôle d'appartenance.
    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="product.usual_sale_price",
            value={"price_fcfa": 11000},
            product_id=str(uuid4()),
            subject_label="Produit inventé",
        )
    db_session.rollback()


def test_sensitive_content_rejected_even_nested(db_session, auth_context):
    business_id = auth_context["business_id"]
    customer = Customer(business_id=business_id, name="Awa", normalized_name="awa")
    db_session.add(customer)
    db_session.commit()
    with pytest.raises(ValueError):
        record_fact(
            db_session,
            business_id=business_id,
            fact_key="customer.payment_terms",
            value={"terms_days": 30, "note": "code token 123456"},
            customer_id=customer.id,
        )
    db_session.rollback()


def test_expired_fact_cannot_be_confirmed(db_session, auth_context):
    from datetime import timedelta as _td

    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    fact = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.usual_sale_price",
        value={"price_fcfa": 11000},
        product_id=product.id,
        now=datetime.now(timezone.utc) - _td(days=100),
    )
    db_session.commit()
    assert retrieve_memory_context(db_session, business_id=business_id, product_ids=(product.id,)) == []
    db_session.commit()
    db_session.refresh(fact)
    assert fact.status == "expired"
    with pytest.raises(ValueError):
        confirm_fact(db_session, business_id=business_id, fact_id=fact.id)
    db_session.rollback()


def test_db_partial_unique_blocks_two_active_facts(db_session, auth_context):
    from sqlalchemy.exc import IntegrityError

    from app.models.business_memory import BusinessMemoryFact

    business_id = auth_context["business_id"]
    product = _product(db_session, business_id)
    first = record_fact(
        db_session,
        business_id=business_id,
        fact_key="product.usual_sale_price",
        value={"price_fcfa": 11000},
        product_id=product.id,
    )
    db_session.commit()

    duplicate = BusinessMemoryFact(
        business_id=business_id,
        category="product",
        fact_key="product.usual_sale_price",
        product_id=product.id,
        value_json='{"price_fcfa": 12000}',
        value_text="12 000 FCFA",
        source_type="merchant_statement",
        confidence_level="medium",
        status="provisional",
        valid_from=datetime.now(timezone.utc),
        active_key=first.active_key,
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_ambiguous_statement_creates_no_fact(db_session, auth_context):
    business_id = auth_context["business_id"]
    _product(db_session, business_id, name="Riz 25 kg")
    created = capture_stated_facts(
        db_session,
        business_id=business_id,
        text="Le riz se vend bien en ce moment, je vends habituellement à 11000",
    )
    db_session.commit()
    assert created == []
    assert list_active_facts(db_session, business_id=business_id) == []
