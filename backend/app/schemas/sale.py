from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import SaleStatus
from app.schemas.amounts import MAX_LIST_ITEMS, MAX_MONEY_AMOUNT, MAX_QUANTITY


class SaleLineCreate(BaseModel):
    product_id: str | None = None
    description: str | None = Field(default=None, max_length=255)
    quantity: Decimal = Field(..., gt=0, le=MAX_QUANTITY)
    unit: str | None = Field(default=None, max_length=32)
    unit_price: int | None = Field(default=None, ge=0, le=MAX_MONEY_AMOUNT)

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, value: Decimal) -> Decimal:
        if value <= 0:
            raise ValueError("quantity must be positive")
        return value


class SaleLineRead(BaseModel):
    id: str
    business_id: str
    sale_id: str
    product_id: str | None = None
    description: str
    quantity: Decimal
    unit: str
    unit_price: int
    line_total: int
    cost_price_snapshot: int | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SaleCreate(BaseModel):
    customer_id: str | None = None
    sale_date: datetime | None = None
    due_date: datetime | None = None
    lines: list[SaleLineCreate] = Field(..., min_length=1, max_length=MAX_LIST_ITEMS)
    discount_total: int = Field(default=0, ge=0, le=MAX_MONEY_AMOUNT)
    amount_paid: int = Field(default=0, ge=0, le=MAX_MONEY_AMOUNT)
    payment_method: Literal["cash", "mobile_money"] | None = None
    currency: str = Field(default="XOF", min_length=3, max_length=8)
    notes: str | None = Field(default=None, max_length=1000)
    source_channel: str = Field(default="api", max_length=32)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()


class SaleUpdate(BaseModel):
    customer_id: str | None = None
    sale_date: datetime | None = None
    due_date: datetime | None = None
    lines: list[SaleLineCreate] | None = Field(default=None, max_length=MAX_LIST_ITEMS)
    discount_total: int | None = Field(default=None, ge=0, le=MAX_MONEY_AMOUNT)
    amount_paid: int | None = Field(default=None, ge=0, le=MAX_MONEY_AMOUNT)
    payment_method: Literal["cash", "mobile_money"] | None = None
    notes: str | None = Field(default=None, max_length=1000)


class SaleRead(BaseModel):
    id: str
    business_id: str
    customer_id: str | None = None
    sale_number: str | None = None
    status: SaleStatus
    sale_date: datetime
    due_date: datetime | None = None
    subtotal: int
    discount_total: int
    total_amount: int
    amount_paid: int
    amount_due: int
    currency: str
    payment_method: str | None = None
    notes: str | None = None
    source_channel: str
    source_message_id: str | None = None
    created_at: datetime
    updated_at: datetime
    lines: list[SaleLineRead] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class SaleConfirm(BaseModel):
    payment_method: Literal["cash", "mobile_money"] | None = None
