"""Suivi de stock des produits.

Règles :

* le stock est **opt-in** : un produit avec ``track_stock=False`` reste vendable
  sans inventaire ;
* dès que le suivi est actif, aucune quantité ne peut devenir négative : une
  vente qui dépasserait le stock disponible est refusée avant écriture ;
* tout changement de quantité crée un mouvement tracé (entrée, sortie, ou sortie
  générée par une vente confirmée).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.merchant import User
from app.models.sales import Sale
from app.models.stock import STOCK_MOVEMENT_IN, STOCK_MOVEMENT_OUT, StockMovement
from app.schemas.stock import StockMovementCreate
from app.services.audit_service import record_audit
from app.services.db_locking import lock_instance
from app.services.stock_conversion import convert_to_stock_unit


class StockServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_decimal(value) -> Decimal:
    return Decimal(str(value or 0))


def is_low_stock(product: Product) -> bool:
    if not product.track_stock or product.low_stock_threshold is None:
        return False
    return _as_decimal(product.quantity) <= _as_decimal(product.low_stock_threshold)


def create_movement(
    db: Session,
    *,
    product: Product,
    payload: StockMovementCreate,
    actor: User,
    request=None,
) -> StockMovement:
    quantity = _as_decimal(payload.quantity)
    if quantity <= 0:
        raise StockServiceError("La quantité doit être supérieure à zéro.", status_code=422)

    if not product.track_stock:
        raise StockServiceError(
            "Activez le suivi de stock de ce produit avant d'enregistrer un mouvement.",
            status_code=409,
        )

    if payload.movement_type == STOCK_MOVEMENT_OUT:
        if _as_decimal(product.quantity) < quantity:
            raise StockServiceError(
                f"Stock insuffisant pour {product.name} : "
                f"{_as_decimal(product.quantity)} {product.unit} disponible(s).",
                status_code=422,
            )
        product.quantity = _as_decimal(product.quantity) - quantity
    else:
        product.quantity = _as_decimal(product.quantity) + quantity

    movement = StockMovement(
        business_id=product.business_id,
        product_id=product.id,
        movement_type=payload.movement_type,
        quantity=quantity,
        unit_cost=payload.unit_cost,
        reason=(payload.reason or "").strip() or None,
        reference_type="manual",
        occurred_at=payload.occurred_at or utcnow(),
    )
    db.add(movement)
    db.flush()
    record_audit(
        db,
        action="stock.movement",
        resource_type="product",
        resource_id=product.id,
        business_id=product.business_id,
        actor=actor,
        request=request,
        metadata={
            "movement_type": movement.movement_type,
            "quantity": str(quantity),
            "quantity_after": str(product.quantity),
        },
    )
    return movement


def create_traced_movement(
    db: Session,
    *,
    product: Product,
    actor: User,
    request=None,
    movement_type: str | None = None,
    quantity: Decimal | None = None,
    set_quantity_to: Decimal | None = None,
    reason: str | None = None,
    unit_cost: int | None = None,
    occurred_at: datetime | None = None,
    reference_id: str | None = None,
    reference_type: str | None = None,
) -> StockMovement:
    """Mouvement tracé verrouillé (ajustement humain du stock).

    Deux modes exclusifs, jamais les deux :
    * delta explicite : ``movement_type`` (``in``/``out``, convention
      existante) + ``quantity`` positive (le signe est porté par le type,
      la colonne ``quantity`` a une contrainte ``> 0``) ;
    * comptage d'inventaire : ``set_quantity_to`` — le delta est calculé
      sous verrou produit et converti en ``in``/``out``.

    Le verrou de ligne produit (``lock_instance``, comme
    ``deduct_sale_stock``) est pris avant lecture de la quantité courante,
    calcul du delta et écriture : quantité et mouvement sont appliqués
    dans la transaction de l'appelant. L'acteur n'a pas de colonne sur
    ``StockMovement`` : il est tracé par la ligne ``AuditLog`` créée ici
    (même convention que ``create_movement``).
    """
    lock_instance(db, product)

    reason_clean = (reason or "").strip() or None
    if reason_clean is None:
        raise StockServiceError("Le motif du mouvement est requis.", status_code=422)
    if len(reason_clean) > 255:
        raise StockServiceError("Le motif du mouvement est trop long.", status_code=422)

    if not product.is_active:
        raise StockServiceError("Produit inactif : mouvement de stock refusé.", status_code=409)
    if not product.track_stock:
        raise StockServiceError(
            "Activez le suivi de stock de ce produit avant d'enregistrer un mouvement.",
            status_code=409,
        )

    if set_quantity_to is not None:
        if movement_type is not None or quantity is not None:
            raise StockServiceError(
                "Indiquez soit un delta (type + quantité), soit une quantité cible, pas les deux.",
                status_code=422,
            )
        target = _as_decimal(set_quantity_to)
        if target < 0:
            raise StockServiceError("La quantité cible ne peut pas être négative.", status_code=422)
        delta = target - _as_decimal(product.quantity)
        if delta == 0:
            raise StockServiceError(
                "La quantité comptée est identique au stock actuel : aucun mouvement à enregistrer.",
                status_code=422,
            )
        resolved_type = STOCK_MOVEMENT_IN if delta > 0 else STOCK_MOVEMENT_OUT
        resolved_quantity = abs(delta)
        mode = "set_quantity_to"
    else:
        if movement_type not in (STOCK_MOVEMENT_IN, STOCK_MOVEMENT_OUT):
            raise StockServiceError("Type de mouvement invalide : 'in' ou 'out' attendu.", status_code=422)
        resolved_type = movement_type
        resolved_quantity = _as_decimal(quantity)
        if resolved_quantity <= 0:
            raise StockServiceError("La quantité doit être supérieure à zéro.", status_code=422)
        mode = "delta"

    ref_type = (reference_type or "").strip() or "stock_adjustment"
    if len(ref_type) > 32:
        raise StockServiceError("Le type de référence est trop long.", status_code=422)
    ref_id = (reference_id or "").strip() or str(uuid4())
    if len(ref_id) > 36:
        raise StockServiceError("La référence du mouvement est trop longue.", status_code=422)

    if resolved_type == STOCK_MOVEMENT_OUT:
        if _as_decimal(product.quantity) < resolved_quantity:
            raise StockServiceError(
                f"Stock insuffisant pour {product.name} : "
                f"{_as_decimal(product.quantity)} {product.unit} disponible(s).",
                status_code=422,
            )
        product.quantity = _as_decimal(product.quantity) - resolved_quantity
    else:
        product.quantity = _as_decimal(product.quantity) + resolved_quantity

    movement = StockMovement(
        business_id=product.business_id,
        product_id=product.id,
        movement_type=resolved_type,
        quantity=resolved_quantity,
        unit_cost=unit_cost,
        reason=reason_clean,
        reference_type=ref_type,
        reference_id=ref_id,
        occurred_at=occurred_at or utcnow(),
    )
    db.add(movement)
    db.flush()
    record_audit(
        db,
        action="stock.movement",
        resource_type="product",
        resource_id=product.id,
        business_id=product.business_id,
        actor=actor,
        request=request,
        metadata={
            "movement_type": movement.movement_type,
            "quantity": str(resolved_quantity),
            "quantity_after": str(product.quantity),
            "reference_type": ref_type,
            "reference_id": ref_id,
            "mode": mode,
            **({"set_quantity_to": str(_as_decimal(set_quantity_to))} if set_quantity_to is not None else {}),
        },
    )
    return movement


def set_initial_quantity(
    db: Session, *, product: Product, quantity: Decimal, unit_cost: int | None = None
) -> StockMovement | None:
    """Enregistre le stock initial d'un produit qui vient d'être créé."""
    quantity = _as_decimal(quantity)
    if quantity <= 0:
        return None
    product.quantity = quantity
    movement = StockMovement(
        business_id=product.business_id,
        product_id=product.id,
        movement_type=STOCK_MOVEMENT_IN,
        quantity=quantity,
        unit_cost=unit_cost,
        reason="Stock initial",
        reference_type="initial",
    )
    db.add(movement)
    db.flush()
    return movement


def _sale_unit_conversion_message(product: Product, line_unit: object) -> str:
    unit_label = str(line_unit).strip() if line_unit is not None else ""
    return (
        f"Unité de vente non définie pour ce conditionnement : impossible de "
        f"convertir « {unit_label} » en « {product.unit} » pour {product.name}. "
        f"Définissez l'unité de vente du produit ou corrigez l'unité de la ligne."
    )


def _aggregate_line_quantities(db: Session, sale: Sale) -> dict[str, Decimal]:
    """Quantité totale (en unité de stock) par produit pour la vente.

    Lignes répétées fusionnées. Pour un produit dont le conditionnement
    est défini (``units_per_package`` non nul), chaque ligne est convertie
    en unité de stock AVANT sommation via ``convert_to_stock_unit`` ; une
    unité de ligne non convertible lève ``StockServiceError`` (422).
    Pour un produit sans conditionnement, le comportement historique est
    inchangé : les quantités brutes sont sommées, l'unité de la ligne est
    ignorée.
    """
    quantities: dict[str, Decimal] = {}
    products: dict[str, Product | None] = {}
    for line in sale.lines:
        if not line.product_id:
            continue
        if line.product_id not in products:
            products[line.product_id] = db.get(Product, line.product_id)
        product = products[line.product_id]
        raw_quantity = _as_decimal(line.quantity)
        # Conversion seulement si le stock va réellement bouger : un produit
        # non suivi ne déduit ni ne valide de stock, son unité de ligne ne
        # doit donc pas faire échouer la vente (revue maître, lot conversion).
        if (
            product is not None
            and product.business_id == sale.business_id
            and product.track_stock
            and product.units_per_package is not None
        ):
            converted = convert_to_stock_unit(
                raw_quantity,
                line.unit,
                stock_unit=product.unit,
                purchase_unit=product.purchase_unit,
                sale_unit=product.sale_unit,
                units_per_package=product.units_per_package,
            )
            if converted is None:
                raise StockServiceError(
                    _sale_unit_conversion_message(product, line.unit),
                    status_code=422,
                )
            quantity = _as_decimal(converted)
        else:
            quantity = raw_quantity
        quantities[line.product_id] = quantities.get(line.product_id, Decimal("0")) + quantity
    return quantities


def validate_sale_stock(db: Session, *, sale: Sale) -> str | None:
    """Retourne un message d'erreur si la vente dépasse le stock suivi.

    Les quantités sont agrégées par produit AVANT le contrôle : deux
    lignes de 6 contre un stock de 10 sont refusées (12 demandés).
    Pour un produit avec conditionnement défini, chaque ligne est d'abord
    convertie en unité de stock ; une unité de vente non convertible est
    refusée ici (message retourné, aucune écriture).
    """
    try:
        aggregated = _aggregate_line_quantities(db, sale)
    except StockServiceError as exc:
        return exc.message
    for product_id, needed in aggregated.items():
        product = db.get(Product, product_id)
        if product is None or product.business_id != sale.business_id:
            return "Produit introuvable pour une ligne de la vente."
        if not product.track_stock:
            continue
        available = _as_decimal(product.quantity)
        if available < needed:
            return (
                f"Stock insuffisant pour {product.name} : "
                f"{available} {product.unit} disponible(s), {needed} demandé(s)."
            )
    return None


def deduct_sale_stock(db: Session, *, sale: Sale) -> list[StockMovement]:
    """Sort le stock vendu, une seule fois par vente et par produit.

    Quantités agrégées par produit, verrou de ligne produit pris par id
    croissant (ordre déterministe, anti-deadlock), disponibilité revérifiée
    sous verrou, puis UN mouvement par produit avec la quantité totale.
    Idempotence : si un mouvement de sortie existe déjà pour cette vente
    et ce produit, le produit est sauté (rejeu sans second effet).
    Pour un produit avec conditionnement défini, les quantités sont
    converties en unité de stock ligne par ligne avant sommation ; une
    unité de vente non convertible lève ``StockServiceError`` (422) avant
    toute écriture.
    """
    quantities = _aggregate_line_quantities(db, sale)
    # Coût unitaire de référence par produit : celui de sa première ligne.
    first_cost: dict[str, object] = {}
    for line in sale.lines:
        if line.product_id and line.product_id not in first_cost:
            first_cost[line.product_id] = line.cost_price_snapshot

    products: dict[str, Product] = {}
    for product_id in sorted(quantities):
        product = db.get(Product, product_id)
        if product is None or not product.track_stock:
            continue
        products[product_id] = lock_instance(db, product)

    movements: list[StockMovement] = []
    for product_id in sorted(products):
        product = products[product_id]
        quantity = quantities[product_id]
        already = db.execute(
            select(StockMovement).where(
                StockMovement.reference_type == "sale",
                StockMovement.reference_id == sale.id,
                StockMovement.product_id == product.id,
                StockMovement.movement_type == STOCK_MOVEMENT_OUT,
                StockMovement.business_id == sale.business_id,
            )
        ).scalars().first()
        if already is not None:
            movements.append(already)
            continue
        if _as_decimal(product.quantity) < quantity:
            raise StockServiceError(
                f"Stock insuffisant pour {product.name} ({product.quantity} restant).",
                status_code=422,
            )
        product.quantity = _as_decimal(product.quantity) - quantity
        movement = StockMovement(
            business_id=sale.business_id,
            product_id=product.id,
            movement_type=STOCK_MOVEMENT_OUT,
            quantity=quantity,
            unit_cost=first_cost.get(product_id),
            reason=f"Vente {sale.sale_number or sale.id}",
            reference_type="sale",
            reference_id=sale.id,
            occurred_at=sale.sale_date,
        )
        db.add(movement)
        movements.append(movement)
    if movements:
        db.flush()
    return movements


def list_movements(
    db: Session, *, product_id: str, limit: int = 50
) -> list[StockMovement]:
    return list(
        db.execute(
            select(StockMovement)
            .where(StockMovement.product_id == product_id)
            .order_by(StockMovement.occurred_at.desc(), StockMovement.created_at.desc())
            .limit(max(1, min(limit, 200)))
        ).scalars().all()
    )


def low_stock_products(db: Session, *, business_id: str) -> list[Product]:
    products = db.execute(
        select(Product).where(
            Product.business_id == business_id,
            Product.is_active.is_(True),
            Product.track_stock.is_(True),
            Product.low_stock_threshold.is_not(None),
        )
    ).scalars().all()
    return [product for product in products if is_low_stock(product)]
