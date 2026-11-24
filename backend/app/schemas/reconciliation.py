from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DailyCloseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str = Field(..., min_length=1, max_length=36)
    close_date: date
    declared_balance: int = Field(..., ge=0)
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class DailyCloseRead(BaseModel):
    id: str
    business_id: str
    account_id: str
    account_name: str
    account_type: str
    declaration_id: str | None = None
    close_date: date
    theoretical_balance: int
    declared_balance: int
    difference: int
    currency: str
    status: str
    note: str | None = None
    closed_by_user_id: str | None = None
    closed_at: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DailyClosePreview(BaseModel):
    business_id: str
    account_id: str
    account_name: str
    account_type: str
    close_date: date
    theoretical_balance: int
    currency: str
    existing_close_id: str | None = None
