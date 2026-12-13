"""RC1 §5 — conversion du conditionnement dans la déduction de stock de vente.

``stock_service`` convertit chaque ligne en unité de stock AVANT sommation
(``app.services.stock_conversion.convert_to_stock_unit``) dès que le produit
définit son conditionnement (``units_per_package`` non nul). Sans
conditionnement, le comportement historique est inchangé : quantités brutes
sommées, unité de la ligne ignorée.

Matrice :
* stock en cartons, vente en bouteilles (3 bouteilles / 12) -> 0,25 carton ;
* stock en bouteilles, vente en cartons (2 × 12) -> 24 bouteilles ;
* conditionnement défini + unité inconnue (« kilogramme ») -> refus
  validation + ``StockServiceError`` 422, stock inchangé ;
* sans conditionnement + unité différente -> déduction brute (héritage).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.models.catalog import Product
from app.models.sales import Sale, SaleLine
from app.models.stock import STOCK_MOVEMENT_OUT, StockMovement
from app.services.stock_service import (
    StockServiceError,
    deduct_sale_stock,
    validate_sale_stock,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


def _seed_product(
    db_session,
    auth_context,
    *,
    name,
    unit,
    quantity,
    purchase_unit=None,
    sale_unit=None,
    units_per_package=None,
    track_stock=True,
):
    product = Product(
        business_id=auth_context["business_id"],
        name=name,
        normalized_name=name.lower(),
        unit=unit,
        track_stock=track_stock,
        quantity=Decimal(str(quantity)),
        purchase_unit=purchase_unit,
        sale_unit=sale_unit,
        units_per_package=(
            Decimal(str(units_per_package)) if units_per_package is not None else None
        ),
    )
    db_session.add(product)
    db_session.commit()
    return product


def _seed_sale(db_session, auth_context, product, lines):
    """lines : liste de (quantité, unité de ligne)."""
    sale = Sale(
        business_id=auth_context["business_id"],
        status="confirmed",
        sale_date=NOW,
        subtotal=0,
        total_amount=0,
        amount_paid=0,
        amount_due=0,
        currency="XOF",
        source_channel="api",
    )
    db_session.add(sale)
    db_session.flush()
    for quantity, unit in lines:
        db_session.add(
            SaleLine(
                business_id=sale.business_id,
                sale_id=sale.id,
                product_id=product.id,
                description=product.name,
                quantity=Decimal(str(quantity)),
                unit=unit,
                unit_price=1000,
                line_total=int(1000 * float(quantity)),
                cost_price_snapshot=700,
            )
        )
    db_session.commit()
    return sale


def _stock(db_session, product):
    db_session.expire_all()
    return Decimal(str(db_session.get(Product, product.id).quantity))


def _out_movements(db_session, product):
    db_session.expire_all()
    return (
        db_session.query(StockMovement)
        .filter(
            StockMovement.product_id == product.id,
            StockMovement.movement_type == STOCK_MOVEMENT_OUT,
        )
        .all()
    )


def test_bottles_sold_against_carton_stock_deducts_fraction(db_session, auth_context):
    product = _seed_product(
        db_session,
        auth_context,
        name="Jus carton RC1",
        unit="carton",
        quantity=2,
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package=12,
    )
    sale = _seed_sale(db_session, auth_context, product, [(3, "bouteille")])

    assert validate_sale_stock(db_session, sale=sale) is None
    movements = deduct_sale_stock(db_session, sale=sale)

    # 3 bouteilles = 3/12 = 0,25 carton : 2 -> 1,75, un seul mouvement OUT.
    assert len(movements) == 1
    assert Decimal(str(movements[0].quantity)) == Decimal("0.25")
    assert _stock(db_session, product) == Decimal("1.75")


def test_cartons_sold_against_bottle_stock_deducts_full_packages(
    db_session, auth_context
):
    product = _seed_product(
        db_session,
        auth_context,
        name="Jus bouteille RC1",
        unit="bouteille",
        quantity=100,
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package=12,
    )
    sale = _seed_sale(db_session, auth_context, product, [(2, "carton")])

    assert validate_sale_stock(db_session, sale=sale) is None
    movements = deduct_sale_stock(db_session, sale=sale)

    # 2 cartons = 24 bouteilles : 100 -> 76.
    assert len(movements) == 1
    assert Decimal(str(movements[0].quantity)) == Decimal("24")
    assert _stock(db_session, product) == Decimal("76")


def test_mixed_unit_lines_converted_per_line_then_aggregated(
    db_session, auth_context
):
    product = _seed_product(
        db_session,
        auth_context,
        name="Jus mixte RC1",
        unit="carton",
        quantity=2,
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package=12,
    )
    # 1 carton (1) + 3 bouteilles (0,25) = 1,25 carton, UN mouvement agrégé.
    sale = _seed_sale(
        db_session, auth_context, product, [(1, "carton"), (3, "bouteille")]
    )

    movements = deduct_sale_stock(db_session, sale=sale)

    assert len(movements) == 1
    assert Decimal(str(movements[0].quantity)) == Decimal("1.25")
    assert _stock(db_session, product) == Decimal("0.75")


def test_unknown_sale_unit_with_packaging_is_refused(db_session, auth_context):
    product = _seed_product(
        db_session,
        auth_context,
        name="Jus kilogramme RC1",
        unit="carton",
        quantity=2,
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package=12,
    )
    sale = _seed_sale(db_session, auth_context, product, [(1, "kilogramme")])

    message = validate_sale_stock(db_session, sale=sale)
    assert message is not None
    assert "non définie pour ce conditionnement" in message
    assert "kilogramme" in message

    with pytest.raises(StockServiceError) as excinfo:
        deduct_sale_stock(db_session, sale=sale)
    assert excinfo.value.status_code == 422
    assert "non définie pour ce conditionnement" in excinfo.value.message

    # Aucune écriture : stock inchangé, aucun mouvement de sortie.
    assert _stock(db_session, product) == Decimal("2")
    assert _out_movements(db_session, product) == []


def test_no_packaging_legacy_raw_deduction_despite_unit_mismatch(
    db_session, auth_context
):
    product = _seed_product(
        db_session,
        auth_context,
        name="Riz héritage RC1",
        unit="sac",
        quantity=10,
        # Aucun trio : units_per_package reste None.
    )
    sale = _seed_sale(db_session, auth_context, product, [(3, "kilogramme")])

    assert validate_sale_stock(db_session, sale=sale) is None
    movements = deduct_sale_stock(db_session, sale=sale)

    # Héritage exact : quantité brute déduite, unité de ligne ignorée.
    assert len(movements) == 1
    assert Decimal(str(movements[0].quantity)) == Decimal("3")
    assert _stock(db_session, product) == Decimal("7")


def test_untracked_product_with_packaging_unknown_unit_not_refused(
    db_session, auth_context
):
    """Revue maître : sans suivi de stock, aucun mouvement ne bougera —
    une unité de ligne hors conditionnement ne doit pas bloquer la vente."""
    product = _seed_product(
        db_session,
        auth_context,
        name="Jus non suivi RC1",
        unit="carton",
        quantity=2,
        purchase_unit="carton",
        sale_unit="bouteille",
        units_per_package=12,
        track_stock=False,
    )
    sale = _seed_sale(db_session, auth_context, product, [(1, "kilogramme")])

    assert validate_sale_stock(db_session, sale=sale) is None
    movements = deduct_sale_stock(db_session, sale=sale)
    assert movements == []
    assert _stock(db_session, product) == Decimal("2")
    assert _out_movements(db_session, product) == []
