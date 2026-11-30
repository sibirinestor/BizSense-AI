from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.amounts import MAX_MONEY_AMOUNT, MAX_QUANTITY


class StockMovementCreate(BaseModel):
    """Entrée ou sortie de stock saisie par le commerçant.

    Une entrée augmente le stock (achat, retour), une sortie le diminue (perte,
    casse, usage interne). Une vente produit sa propre sortie : elle ne passe
    pas par cette route.
    """

    model_config = ConfigDict(extra="forbid")

    movement_type: Literal["in", "out"]
    quantity: Decimal = Field(..., gt=0, le=MAX_QUANTITY)
    unit_cost: int | None = Field(default=None, ge=0, le=MAX_MONEY_AMOUNT)
    reason: str | None = Field(default=None, max_length=255)
    occurred_at: datetime | None = None


class StockMovementRead(BaseModel):
    id: str
    business_id: str
    product_id: str
    movement_type: str
    quantity: Decimal
    unit_cost: int | None = None
    reason: str | None = None
    reference_type: str | None = None
    reference_id: str | None = None
    occurred_at: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductStockRead(BaseModel):
    product_id: str
    name: str
    unit: str
    track_stock: bool
    quantity: Decimal
    low_stock_threshold: Decimal | None = None
    is_low_stock: bool = False
