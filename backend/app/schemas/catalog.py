from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _normalize_name(value: str) -> str:
    return " ".join(value.strip().split()).lower()


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("name is required")
        return cleaned


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("name is required")
        return cleaned


class CategoryRead(BaseModel):
    id: str
    business_id: str
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    category_id: str | None = None
    unit: str = Field(default="pièce", min_length=1, max_length=32)
    purchase_price: int | None = Field(default=None, ge=0)
    sale_price: int | None = Field(default=None, ge=0)
    track_stock: bool = False
    initial_quantity: Decimal | None = Field(default=None, ge=0)

    @field_validator("name", "unit")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("value is required")
        return cleaned


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category_id: str | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    purchase_price: int | None = Field(default=None, ge=0)
    sale_price: int | None = Field(default=None, ge=0)
    track_stock: bool | None = None
    quantity: Decimal | None = Field(default=None, ge=0)
    is_active: bool | None = None

    @field_validator("name", "unit")
    @classmethod
    def validate_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("value is required")
        return cleaned


class ProductRead(BaseModel):
    id: str
    business_id: str
    category_id: str | None = None
    name: str
    normalized_name: str
    unit: str
    purchase_price: int | None = None
    sale_price: int | None = None
    track_stock: bool = False
    quantity: Decimal = Decimal("0")
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
