from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedSaleLine(StrictSchema):
    """One product line as understood by the AI layer. No amount is final here."""

    product_text: str = Field(..., min_length=1, max_length=200)
    quantity: Decimal | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, max_length=32)
    unit_price: int | None = Field(default=None, ge=0)
    # Un prix explicitement annoncé comme total de la ligne (« pour 8 000 »).
    line_total: int | None = Field(default=None, ge=0)
    # « deux paquets à 8 000 » ne dit pas si 8 000 est l'unité ou le total.
    price_ambiguous: bool = False
    raw_excerpt: str | None = Field(default=None, max_length=500)

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value <= 0:
            raise ValueError("quantity must be positive")
        return value


class SaleExtractionDraft(StrictSchema):
    """Structured, validated output of the AI/comprehension layer.

    The AI never computes a definitive total and never writes to the database.
    """

    is_sale: bool = False
    intent: str | None = Field(default=None, max_length=32)
    lines: list[ExtractedSaleLine] = Field(default_factory=list)
    amount_paid: int | None = Field(default=None, ge=0)
    # Alias explicite du montant encaissé (miroir de amount_paid, jamais inventé).
    payment_received: int | None = Field(default=None, ge=0)
    paid_in_full: bool = False
    payment_method: Literal["cash", "mobile_money", "unknown"] = "unknown"
    discount_total: int = Field(default=0, ge=0)
    customer_name: str | None = Field(default=None, max_length=160)
    currency: str | None = Field(default=None, max_length=8)
    transaction_date: date | None = None
    due_date: date | None = None
    missing_fields: list[str] = Field(default_factory=list)
    ambiguity: list[str] = Field(default_factory=list)
    requires_confirmation: bool = True
    notes: str | None = Field(default=None, max_length=500)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        # Seule la devise du système est acceptée ; toute autre valeur du
        # modèle est rejetée en null plutôt qu'inventée.
        if value is None:
            return None
        cleaned = value.strip().upper()
        return "XOF" if cleaned in {"XOF", "FCFA"} else None

    @model_validator(mode="after")
    def validate_consistency(self) -> "SaleExtractionDraft":
        if self.is_sale and not self.lines:
            raise ValueError("a sale draft must contain at least one line")
        if self.amount_paid is not None:
            self.payment_received = self.amount_paid
        elif self.payment_received is not None:
            self.amount_paid = self.payment_received
        if self.is_sale:
            self.requires_confirmation = True
            if self.intent is None:
                self.intent = "sale"
        if not self.is_sale and (self.lines or self.amount_paid is not None):
            # A non-sale payload must not smuggle financial facts.
            self.lines = []
            self.amount_paid = None
            self.payment_received = None
            self.paid_in_full = False
            self.customer_name = None
        return self


class SaleDraftLine(StrictSchema):
    description: str = Field(..., min_length=1, max_length=255)
    product_id: str | None = None
    # matched = rattachée au catalogue ; free = produit libre ; ambiguous = à
    # désambiguïser. Une ligne libre reste vendable, sans mise à jour du stock.
    catalog_status: Literal["matched", "free", "ambiguous"] = "free"
    stock_tracked: bool = False
    quantity: Decimal | None = Field(default=None, gt=0)
    unit: str = Field(default="pièce", max_length=32)
    unit_price: int | None = Field(default=None, ge=0)
    # Prix total explicitement dicté, en attente de la quantité pour calculer
    # le prix unitaire. Aucun total n'est présenté tant qu'il n'est pas résolu.
    line_total_hint: int | None = Field(default=None, ge=0)
    price_ambiguous: bool = False
    catalog_price: int | None = Field(default=None, ge=0)
    price_source: Literal["merchant", "catalog", "proposed"] = "proposed"


class SaleQuestion(StrictSchema):
    kind: Literal[
        "product",
        "quantity",
        "price",
        "price_basis",
        "payment_method",
        "customer",
        "customer_choice",
        "partial_payment",
    ]
    line_index: int | None = None
    text: str
    options: list[str] = Field(default_factory=list)


class SaleDraftPayload(StrictSchema):
    version: int = 1
    source_message_id: str | None = None
    source_text: str = ""
    sale_date: datetime | None = None
    due_date: datetime | None = None
    lines: list[SaleDraftLine] = Field(default_factory=list)
    customer_id: str | None = None
    customer_name: str | None = None
    amount_paid: int = Field(default=0, ge=0)
    paid_in_full: bool = False
    payment_method: Literal["cash", "mobile_money"] | None = None
    discount_total: int = Field(default=0, ge=0)
    notes: str | None = None
    questions: list[SaleQuestion] = Field(default_factory=list)
    confirmed_sale_id: str | None = None
