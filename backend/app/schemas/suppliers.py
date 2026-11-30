from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.amounts import MAX_MONEY_AMOUNT


def _clean(value: str) -> str:
    return " ".join(value.strip().split())


class SupplierCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=160)
    phone_number: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = _clean(value)
        if not cleaned:
            raise ValueError("name is required")
        return cleaned


class SupplierUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=160)
    phone_number: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = _clean(value)
        if not cleaned:
            raise ValueError("name is required")
        return cleaned


class SupplierRead(BaseModel):
    id: str
    business_id: str
    name: str
    phone_number: str | None = None
    notes: str | None = None
    is_active: bool
    outstanding_total: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SupplierDebtCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: str
    original_amount: int = Field(..., gt=0, le=MAX_MONEY_AMOUNT)
    description: str | None = Field(default=None, max_length=255)
    due_date: datetime | None = None


class SupplierDebtPaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: int = Field(..., gt=0, le=MAX_MONEY_AMOUNT)
    payment_method: Literal["cash", "mobile_money"]
    occurred_at: datetime | None = None
    note: str | None = Field(default=None, max_length=500)


class SupplierDebtPaymentRead(BaseModel):
    id: str
    supplier_debt_id: str
    transaction_id: str | None = None
    amount: int
    payment_method: str
    occurred_at: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SupplierDebtRead(BaseModel):
    id: str
    business_id: str
    supplier_id: str
    supplier_name: str
    description: str | None = None
    original_amount: int
    outstanding_amount: int
    currency: str
    due_date: datetime | None = None
    status: str
    is_overdue: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SupplierDebtPaymentResult(BaseModel):
    payment: SupplierDebtPaymentRead
    debt: SupplierDebtRead
    idempotent_replay: bool = False
