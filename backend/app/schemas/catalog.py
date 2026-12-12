from datetime import datetime
from decimal import Decimal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _normalize_name(value: str) -> str:
    return " ".join(value.strip().split()).lower()


def _clean_image_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return cleaned
    raise ValueError("image_url must be an http(s) URL or a local path")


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
    image_url: str | None = Field(default=None, max_length=1024)
    track_stock: bool = False
    initial_quantity: Decimal | None = Field(default=None, ge=0)
    purchase_unit: str | None = Field(default=None, max_length=32)
    sale_unit: str | None = Field(default=None, max_length=32)
    units_per_package: Decimal | None = Field(default=None, gt=0)

    @field_validator("purchase_unit", "sale_unit")
    @classmethod
    def validate_packaging_units(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None

    @model_validator(mode="after")
    def validate_packaging_trio(self):
        # Conversion explicite seulement : un facteur sans les deux unités
        # nommant l'achat et la vente serait une devinette (§5).
        if self.units_per_package is not None and not (self.purchase_unit and self.sale_unit):
            raise ValueError(
                "units_per_package requires both purchase_unit and sale_unit"
            )
        return self

    @field_validator("name", "unit")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("value is required")
        return cleaned

    @field_validator("image_url")
    @classmethod
    def validate_image_url(cls, value: str | None) -> str | None:
        return _clean_image_url(value)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category_id: str | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    purchase_price: int | None = Field(default=None, ge=0)
    sale_price: int | None = Field(default=None, ge=0)
    image_url: str | None = Field(default=None, max_length=1024)
    track_stock: bool | None = None
    quantity: Decimal | None = Field(default=None, ge=0)
    is_active: bool | None = None
    purchase_unit: str | None = Field(default=None, max_length=32)
    sale_unit: str | None = Field(default=None, max_length=32)
    units_per_package: Decimal | None = Field(default=None, gt=0)

    @field_validator("purchase_unit", "sale_unit")
    @classmethod
    def validate_packaging_units(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned or None

    @field_validator("name", "unit")
    @classmethod
    def validate_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("value is required")
        return cleaned

    @field_validator("image_url")
    @classmethod
    def validate_image_url(cls, value: str | None) -> str | None:
        return _clean_image_url(value)


class ProductRead(BaseModel):
    id: str
    business_id: str
    category_id: str | None = None
    name: str
    normalized_name: str
    unit: str
    purchase_price: int | None = None
    sale_price: int | None = None
    image_url: str | None = None
    track_stock: bool = False
    quantity: Decimal = Decimal("0")
    purchase_unit: str | None = None
    sale_unit: str | None = None
    units_per_package: Decimal | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
