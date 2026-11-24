from __future__ import annotations

from datetime import datetime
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
    lines: list[ExtractedSaleLine] = Field(default_factory=list)
    amount_paid: int | None = Field(default=None, ge=0)
    paid_in_full: bool = False
    payment_method: Literal["cash", "mobile_money", "unknown"] = "unknown"
    discount_total: int = Field(default=0, ge=0)
    customer_name: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=500)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_consistency(self) -> "SaleExtractionDraft":
        if self.is_sale and not self.lines:
            raise ValueError("a sale draft must contain at least one line")
        if not self.is_sale and (self.lines or self.amount_paid is not None):
            # A non-sale payload must not smuggle financial facts.
            self.lines = []
            self.amount_paid = None
            self.paid_in_full = False
            self.customer_name = None
        return self


class SaleDraftLine(StrictSchema):
    description: str = Field(..., min_length=1, max_length=255)
    product_id: str | None = None
    quantity: Decimal | None = Field(default=None, gt=0)
    unit: str = Field(default="pièce", max_length=32)
    unit_price: int | None = Field(default=None, ge=0)
    catalog_price: int | None = Field(default=None, ge=0)
    price_source: Literal["merchant", "catalog", "proposed"] = "proposed"


class SaleQuestion(StrictSchema):
    kind: Literal["product", "quantity", "price", "payment_method", "customer", "customer_choice"]
    line_index: int | None = None
    text: str
    options: list[str] = Field(default_factory=list)


class SaleDraftPayload(StrictSchema):
    version: int = 1
    source_message_id: str | None = None
    source_text: str = ""
    sale_date: datetime | None = None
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
