from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from app.models.enums import PaymentMethod, TransactionType
from app.schemas.amounts import MAX_MONEY_AMOUNT
from app.schemas.transaction import StrictSchema, TransactionOperationDraft


class FieldOrigin(str, Enum):
    EXPLICIT = "explicit"
    NORMALIZED = "normalized"
    CALCULATED = "calculated"
    DEFAULTED = "defaulted"
    INFERRED = "inferred"
    USER_CORRECTED = "user_corrected"


class FieldTrace(StrictSchema):
    origin: FieldOrigin
    confidence: float = Field(..., ge=0.0, le=1.0)
    raw_excerpt: str | None = Field(default=None, max_length=500)


class DraftStatus(str, Enum):
    DRAFT = "draft"
    NEEDS_CLARIFICATION = "needs_clarification"
    READY_FOR_CONFIRMATION = "ready_for_confirmation"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    CONFIRMED = "confirmed"


class TargetForm(str, Enum):
    TRANSACTION_MODAL = "transaction_modal"
    SALE_REVIEW = "sale_review"
    REPAYMENT_MODAL = "repayment_modal"
    STOCK_MOVEMENT_FORM = "stock_movement_form"
    PRODUCT_RETURN_FORM = "product_return_form"
    MOBILE_MONEY_FORM = "mobile_money_form"
    NONE = "none"


class ExtractionIntent(str, Enum):
    RECORD_SALE = "record_sale"
    RECORD_CREDIT_SALE = "record_credit_sale"
    RECORD_EXPENSE = "record_expense"
    RECORD_CUSTOMER_REPAYMENT = "record_customer_repayment"
    RECORD_SUPPLIER_PURCHASE = "record_supplier_purchase"
    RECORD_SUPPLIER_PAYMENT = "record_supplier_payment"
    RECORD_STOCK_MOVEMENT = "record_stock_movement"
    RECORD_PRODUCT_RETURN = "record_product_return"
    RECORD_MOBILE_MONEY_DEPOSIT = "record_mobile_money_deposit"
    RECORD_MOBILE_MONEY_WITHDRAWAL = "record_mobile_money_withdrawal"
    RECORD_MOBILE_MONEY_TRANSFER = "record_mobile_money_transfer"
    RECORD_MOBILE_MONEY_FEE = "record_mobile_money_fee"
    RECORD_INTERNAL_TRANSFER = "record_internal_transfer"
    RECORD_CASH_MOVEMENT = "record_cash_movement"
    RECORD_OWNER_CONTRIBUTION = "record_owner_contribution"
    RECORD_OWNER_WITHDRAWAL = "record_owner_withdrawal"
    RECORD_TRANSACTION = "record_transaction"
    MIXED_OPERATIONS = "mixed_operations"
    QUERY = "query"
    CLARIFICATION = "clarification"
    CONFIRMATION = "confirmation"
    CANCELLATION = "cancellation"
    UNKNOWN = "unknown"


class OperationDraftBase(StrictSchema):
    operation_id: str | None = None
    operation_index: int = Field(..., ge=1)
    operation_kind: str
    description: str | None = Field(default=None, max_length=500)
    occurred_at: datetime | None = None
    due_at: datetime | None = None
    currency: str = Field(default="XOF", min_length=3, max_length=8)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=500)
    raw_excerpt: str | None = Field(default=None, max_length=500)
    missing_fields: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    calculated_values: dict[str, Any] = Field(default_factory=dict)
    field_traces: dict[str, FieldTrace] = Field(default_factory=dict)


class TransactionDraft(OperationDraftBase):
    operation_kind: Literal["transaction"] = "transaction"
    transaction_type: TransactionType
    amount: int | None = Field(default=None, gt=0, le=MAX_MONEY_AMOUNT)
    category: str | None = Field(default=None, max_length=120)
    payment_method: PaymentMethod = Field(default=PaymentMethod.UNKNOWN)
    customer_name: str | None = Field(default=None, max_length=160)
    supplier_name: str | None = Field(default=None, max_length=160)
    counterparty_name: str | None = Field(default=None, max_length=160)
    account_name: str | None = Field(default=None, max_length=120)
    source_account: str | None = Field(default=None, max_length=120)
    destination_account: str | None = Field(default=None, max_length=120)
    related_note: str | None = Field(default=None, max_length=500)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()


class SaleDraftLine(StrictSchema):
    line_id: str | None = None
    line_index: int = Field(..., ge=1)
    description: str = Field(..., min_length=1, max_length=255)
    product_id: str | None = None
    catalog_status: Literal["matched", "free", "ambiguous"] = "free"
    stock_tracked: bool = False
    quantity: Decimal | None = Field(default=None, gt=0)
    unit: str = Field(default="pièce", max_length=32)
    unit_price: int | None = Field(default=None, ge=0)
    line_total_hint: int | None = Field(default=None, ge=0)
    price_ambiguous: bool = False
    price_source: Literal["merchant", "catalog", "proposed"] = "proposed"
    field_traces: dict[str, FieldTrace] = Field(default_factory=dict)


class SaleDraft(OperationDraftBase):
    operation_kind: Literal["sale"] = "sale"
    lines: list[SaleDraftLine] = Field(default_factory=list)
    amount_paid: int | None = Field(default=None, ge=0)
    paid_in_full: bool = False
    payment_method: Literal["cash", "mobile_money", "unknown"] = "unknown"
    discount_total: int = Field(default=0, ge=0)
    customer_name: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=500)


class StockMovementDraft(OperationDraftBase):
    operation_kind: Literal["stock_movement"] = "stock_movement"
    product_name: str = Field(..., min_length=1, max_length=160)
    movement_type: Literal["in", "out", "loss", "adjustment"]
    quantity: Decimal = Field(..., gt=0)
    unit: str = Field(default="pièce", max_length=32)
    unit_cost: int | None = Field(default=None, ge=0)
    sale_price: int | None = Field(default=None, ge=0)
    supplier_name: str | None = Field(default=None, max_length=160)


class ProductReturnDraft(OperationDraftBase):
    operation_kind: Literal["product_return"] = "product_return"
    product_name: str = Field(..., min_length=1, max_length=160)
    quantity: Decimal = Field(..., gt=0)
    refunded_amount: int | None = Field(default=None, ge=0)
    refund_method: PaymentMethod = PaymentMethod.UNKNOWN
    reason: str | None = Field(default=None, max_length=255)
    customer_name: str | None = Field(default=None, max_length=160)


class MobileMoneyDraft(OperationDraftBase):
    operation_kind: Literal["mobile_money"] = "mobile_money"
    movement_type: Literal["deposit", "withdrawal", "transfer", "fee"]
    amount: int | None = Field(default=None, gt=0, le=MAX_MONEY_AMOUNT)
    fee_amount: int | None = Field(default=None, ge=0)
    provider_name: str | None = Field(default=None, max_length=60)
    source_account: str | None = Field(default=None, max_length=120)
    destination_account: str | None = Field(default=None, max_length=120)


ExtractionOperationDraft = TransactionDraft | SaleDraft | StockMovementDraft | ProductReturnDraft | MobileMoneyDraft


class ExtractionEnvelope(StrictSchema):
    extraction_id: str
    source_message_id: str | None = None
    source_text: str = ""
    channel: str
    intent: ExtractionIntent
    operations: list[ExtractionOperationDraft] = Field(default_factory=list)
    target_form: TargetForm = TargetForm.NONE
    missing_fields: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    calculated_values: dict[str, Any] = Field(default_factory=dict)
    field_traces: dict[str, FieldTrace] = Field(default_factory=dict)
    requires_clarification: bool = False
    clarification_question: str | None = None
    requires_confirmation: bool = True
    draft_status: DraftStatus = DraftStatus.DRAFT
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    created_at: datetime
    expires_at: datetime | None = None


class PendingDraftOperationPatch(StrictSchema):
    operation_index: int = Field(..., ge=1)
    operation_id: str | None = None
    transaction_type: TransactionType | None = None
    amount: int | None = Field(default=None, gt=0, le=MAX_MONEY_AMOUNT)
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    payment_method: PaymentMethod | None = None
    occurred_at: datetime | None = None
    due_at: datetime | None = None
    customer_name: str | None = Field(default=None, max_length=160)
    supplier_name: str | None = Field(default=None, max_length=160)
    source_account: str | None = Field(default=None, max_length=120)
    destination_account: str | None = Field(default=None, max_length=120)
    lines: list[dict[str, Any]] | None = None
    changed_fields: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_a_change(self) -> "PendingDraftOperationPatch":
        changed = {k for k in self.model_fields_set if k not in {"operation_index", "operation_id", "changed_fields"}}
        if not changed:
            raise ValueError("at least one field to patch is required")
        return self


class PendingDraftPatchRequest(StrictSchema):
    operations: list[PendingDraftOperationPatch] = Field(default_factory=list)
    expected_updated_at: datetime | None = None

    @model_validator(mode="after")
    def require_operations(self) -> "PendingDraftPatchRequest":
        if not self.operations:
            raise ValueError("operations is required")
        return self


class TextTurnRequest(StrictSchema):
    text: str = Field(..., min_length=1, max_length=4000)
    business_id: str | None = None
    source: Literal["web_text"] = "web_text"


class TextTurnResponse(StrictSchema):
    conversation_id: str
    reply: str
    state: str
    pending_confirmation_id: str | None = None
    pending_kind: str | None = None
    requires_confirmation: bool = False
    requires_clarification: bool = False
    extraction: dict[str, Any] | None = None
