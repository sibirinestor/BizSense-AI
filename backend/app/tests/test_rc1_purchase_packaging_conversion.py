"""RC1 §5 — conversion d'emballage sur les achats de stock du bot.

Le parseur déterministe fournit quantité/prix/unité en unités d'ACHAT
(« 2 cartons à 6000 ») ; la cohérence montant reste vérifiée dans ces
unités. Après appariement du produit suivi, si le trio de conditionnement
est défini, la quantité portée au stock est convertie dans l'unité de
stock du produit (facteur = unités de vente par conditionnement d'achat).
Unité inconnue ou non convertible : argent seul, stock inchangé (aucune
quantité inventée). Sans trio : comportement hérité inchangé.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models.catalog import Product
from app.models.conversation import Conversation
from app.models.enums import PaymentMethod, TransactionType
from app.models.merchant import Business, FinancialAccount, User
from app.models.stock import STOCK_MOVEMENT_IN, StockMovement
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.confirmation_service import confirm_pending, create_pending_confirmation

TZ = timezone.utc
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=TZ)
OP_DATE = datetime(2026, 12, 1, 8, 30, tzinfo=TZ)


def _seed(db_session, *, phone, product_kwargs):
    user = User(phone_number=phone, display_name="RC1 §5")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name="Biz RC1 §5")
    db_session.add(business)
    db_session.flush()
    conv = Conversation(
        business_id=business.id, channel="whatsapp_simulated", channel_user_id=phone
    )
    db_session.add(conv)
    db_session.flush()
    product = Product(business_id=business.id, track_stock=True, **product_kwargs)
    db_session.add(product)
    db_session.commit()
    return user, business, conv, product


def _confirm_purchase(db_session, business, conv, *, description, amount):
    op = TransactionOperationDraft(
        operation_index=1,
        transaction_type=TransactionType.STOCK_PURCHASE,
        amount=amount,
        currency="XOF",
        category="stock",
        payment_method=PaymentMethod.CASH,
        description=description,
        occurred_at=OP_DATE,
    )
    payload = PendingConfirmationPayload(source_text="test", operations=[op])
    pending = create_pending_confirmation(
        db_session, business_id=business.id, conversation_id=conv.id, payload=payload, now=NOW
    )
    db_session.commit()
    result = confirm_pending(db_session, pending=pending, now=NOW + timedelta(minutes=1))
    db_session.commit()
    assert result.ok is True, result.message
    return result


def _cash_balance(db_session, business_id):
    account = (
        db_session.query(FinancialAccount)
        .filter_by(business_id=business_id, account_type="cash")
        .one()
    )
    return account.current_balance


def _bottle_product(**overrides):
    kwargs = dict(
        name="Boissons",
        normalized_name="boissons",
        unit="bouteille",
        quantity=Decimal(0),
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package=Decimal(12),
    )
    kwargs.update(overrides)
    return kwargs


def test_parser_extracts_carton_unit_from_digit_slice():
    """Sonde parseur : « 2 cartons de boissons à 6000 » donne bien
    quantity=2, unit='carton' (singulier), unit_price=6000, produit
    'boissons' — la conversion peut donc se déclencher sans repli."""
    from app.ai.sale_extraction import parse_product_phrase

    line = parse_product_phrase("2 cartons de boissons à 6000")
    assert line is not None
    assert line.quantity == Decimal(2)
    assert line.unit == "carton"
    assert line.unit_price == 6000
    assert line.product_text == "boissons"


def test_carton_purchase_converts_to_bottles_stock(db_session):
    """Stock en bouteilles, achat décrit en cartons : 2 × 12 = 24 en stock,
    mouvement de 24 référencé à la transaction d'achat (REG-H5)."""
    _, business, conv, product = _seed(
        db_session, phone="+22890001001", product_kwargs=_bottle_product()
    )

    result = _confirm_purchase(
        db_session,
        business,
        conv,
        description="acheté 2 cartons de boissons à 6000",
        amount=12000,
    )
    tx = result.transactions[0]

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(24)
    assert _cash_balance(db_session, business.id) == -12000

    movement = db_session.query(StockMovement).filter_by(product_id=product.id).one()
    assert movement.movement_type == STOCK_MOVEMENT_IN
    assert movement.quantity == Decimal(24)
    assert movement.reference_id == tx.id
    # Coût par unité de stock convertie : 12000 / 24 bouteilles = 500.
    assert movement.unit_cost == 500


def test_carton_stock_purchase_stays_one_carton(db_session):
    """Stock en cartons (unité d'achat), trio défini : identité, +1 carton."""
    _, business, conv, product = _seed(
        db_session,
        phone="+22890001002",
        product_kwargs=_bottle_product(unit="carton"),
    )

    result = _confirm_purchase(
        db_session,
        business,
        conv,
        description="acheté 1 carton de boissons à 6000",
        amount=6000,
    )
    tx = result.transactions[0]

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(1)
    movement = db_session.query(StockMovement).filter_by(product_id=product.id).one()
    assert movement.quantity == Decimal(1)
    assert movement.reference_id == tx.id


def test_unknown_unit_with_trio_is_money_only(db_session):
    """Trio défini mais unité décrite inconnue du trio (« 2 boissons »,
    parseur -> pièce) : argent enregistré, aucun mouvement, stock intact."""
    _, business, conv, product = _seed(
        db_session,
        phone="+22890001003",
        product_kwargs=_bottle_product(quantity=Decimal(3)),
    )

    _confirm_purchase(
        db_session,
        business,
        conv,
        description="acheté 2 boissons à 6000",
        amount=12000,
    )

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(3)
    assert db_session.query(StockMovement).filter_by(product_id=product.id).count() == 0
    assert _cash_balance(db_session, business.id) == -12000


def test_absent_parser_unit_falls_back_to_token_after_quantity(db_session, monkeypatch):
    """Repli étroit §5 : unité du parseur absente (None) -> le jeton juste
    après la quantité dans la description désigne l'unité du trio
    (« cartons » -> purchase_unit) et la conversion s'applique."""
    from app.ai import sale_extraction
    from app.schemas.sale_extraction import ExtractedSaleLine

    def fake_parse(candidate):
        return ExtractedSaleLine(
            product_text="boissons",
            quantity=Decimal(2),
            unit=None,
            unit_price=6000,
        )

    monkeypatch.setattr(sale_extraction, "parse_product_phrase", fake_parse)

    _, business, conv, product = _seed(
        db_session, phone="+22890001004", product_kwargs=_bottle_product()
    )

    _confirm_purchase(
        db_session,
        business,
        conv,
        description="acheté 2 cartons de boissons à 6000",
        amount=12000,
    )

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(24)
    movement = db_session.query(StockMovement).filter_by(product_id=product.id).one()
    assert movement.quantity == Decimal(24)


def test_no_trio_legacy_quantity_unchanged(db_session):
    """Sans trio de conditionnement : quantité héritée telle quelle."""
    _, business, conv, product = _seed(
        db_session,
        phone="+22890001005",
        product_kwargs=dict(
            name="Riz",
            normalized_name="riz",
            unit="sac",
            quantity=Decimal(5),
        ),
    )

    _confirm_purchase(
        db_session,
        business,
        conv,
        description="acheté 10 sacs de riz à 4000",
        amount=40000,
    )

    db_session.expire_all()
    assert db_session.get(Product, product.id).quantity == Decimal(15)
    movement = db_session.query(StockMovement).filter_by(product_id=product.id).one()
    assert movement.quantity == Decimal(10)
    assert movement.unit_cost == 4000
