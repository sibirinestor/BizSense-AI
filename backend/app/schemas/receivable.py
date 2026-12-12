from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.amounts import MAX_MONEY_AMOUNT
from app.schemas.transaction import TransactionRead
from app.services.receivable_rules import assess_receivable_state


class CustomerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=160)
    phone_number: str | None = Field(default=None, max_length=32)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = " ".join(value.strip().split())
        if not value:
            raise ValueError("name is required")
        return value


class CustomerRead(BaseModel):
    id: str
    business_id: str
    name: str
    phone_number: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReceivableRead(BaseModel):
    id: str
    business_id: str
    customer_id: str
    customer_name: str
    phone_number: str | None = None
    sale_id: str | None = None
    original_amount: int
    outstanding_amount: int
    currency: str
    due_date: datetime | None = None
    status: str
    is_overdue: bool
    # Détermination backend (D3/G2) : le frontend consomme ces champs sans
    # réimplémenter la règle d’ouverture des créances.
    is_open: bool = False
    is_inconsistent: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def _classify_receivable(self) -> "ReceivableRead":
        assessment = assess_receivable_state(self.status, self.outstanding_amount)
        self.is_open = assessment.is_open
        self.is_inconsistent = assessment.is_inconsistent
        return self


class RepaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: int = Field(..., gt=0, le=MAX_MONEY_AMOUNT)
    payment_method: Literal["cash", "mobile_money"]
    occurred_at: datetime | None = None
    note: str | None = Field(default=None, max_length=1000)


class ReceivableRepaymentRead(BaseModel):
    transaction: TransactionRead
    receivable: ReceivableRead
    idempotent_replay: bool = False
