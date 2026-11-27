from app.schemas.amounts import MAX_MONEY_AMOUNT
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FinancialAccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_type: Literal["cash", "mobile_money"]
    name: str | None = Field(default=None, max_length=120)
    provider: str | None = Field(default=None, max_length=64)
    opening_balance: int = Field(default=0, ge=0, le=MAX_MONEY_AMOUNT)
    # Date d'effet du solde initial. Omise : NULL, comportement historique
    # (solde initial valable sur tout l'historique).
    opening_balance_effective_at: datetime | None = None
    currency: str = Field(default="XOF", min_length=3, max_length=8)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.upper()
        if value != "XOF":
            raise ValueError("Only XOF currency is supported in MVP")
        return value


class FinancialAccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    provider: str | None = Field(default=None, max_length=64)


class FinancialAccountRead(BaseModel):
    id: str
    business_id: str
    name: str
    account_type: str
    provider: str | None = None
    currency: str
    opening_balance: int
    opening_balance_effective_at: datetime | None = None
    current_balance: int
    theoretical_balance: int
    difference: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BalanceDeclarationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    declared_balance: int = Field(..., ge=0, le=MAX_MONEY_AMOUNT)
    declared_at: datetime | None = None
    note: str | None = Field(default=None, max_length=1000)
    source: Literal["api", "assistant"] = "api"

    @model_validator(mode="after")
    def validate_note(self) -> "BalanceDeclarationCreate":
        if self.note is not None:
            self.note = self.note.strip() or None
        return self


class BalanceDeclarationRead(BaseModel):
    id: str
    business_id: str
    account_id: str
    declared_balance: int
    theoretical_balance: int
    difference: int
    currency: str
    declared_at: datetime
    source: str
    note: str | None = None
    idempotency_key: str
    created_by_user_id: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


def account_read(account, balances: dict[str, int]):
    theoretical = balances.get(account.id, account.opening_balance)
    return FinancialAccountRead(
        id=account.id,
        business_id=account.business_id,
        name=account.name,
        account_type=account.account_type,
        provider=account.provider,
        currency=account.currency,
        opening_balance=account.opening_balance,
        opening_balance_effective_at=account.opening_balance_effective_at,
        current_balance=account.current_balance,
        theoretical_balance=theoretical,
        difference=account.current_balance - theoretical,
        created_at=account.created_at,
        updated_at=account.updated_at,
    )
