from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.amounts import MAX_MONEY_AMOUNT
from app.models.enums import (
    ConversationState,
    PaymentMethod,
    PendingConfirmationStatus,
    TransactionStatus,
    TransactionType,
)


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TransactionOperationDraft(StrictSchema):
    """A single extracted financial operation. Only fields supported by evidence should be set."""

    operation_index: int = Field(..., ge=1)
    transaction_type: TransactionType
    amount: int | None = Field(default=None, gt=0, le=MAX_MONEY_AMOUNT, description="Amount in FCFA/XOF, integer")
    currency: str = Field(default="XOF", min_length=3, max_length=8)
    category: str | None = Field(default=None, max_length=120)
    payment_method: PaymentMethod = Field(default=PaymentMethod.UNKNOWN)
    description: str | None = Field(default=None, max_length=500)
    occurred_at: datetime
    customer_name: str | None = Field(default=None, max_length=160)
    supplier_name: str | None = Field(default=None, max_length=160)
    counterparty_name: str | None = Field(default=None, max_length=160)
    account_name: str | None = Field(default=None, max_length=120)
    source_account: str | None = Field(default=None, max_length=120)
    destination_account: str | None = Field(default=None, max_length=120)
    related_note: str | None = Field(default=None, max_length=500)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=500)
    raw_excerpt: str | None = Field(default=None, max_length=500)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def validate_semantics(self) -> "TransactionOperationDraft":
        if self.amount <= 0:
            raise ValueError("amount must be positive")
        if self.transaction_type == TransactionType.CREDIT_SALE and not self.customer_name:
            # Credit sale should identify who owes; extraction may flag clarification.
            pass
        if self.transaction_type == TransactionType.INTERNAL_TRANSFER:
            # Transfer details may be incomplete; extraction should flag clarification.
            pass
        return self


class ExtractionResult(StrictSchema):
    success: bool
    operations: list[TransactionOperationDraft] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None
    errors: list[str] = Field(default_factory=list)
    original_text: str = ""

    @model_validator(mode="after")
    def validate_consistency(self) -> "ExtractionResult":
        if self.success and not self.operations:
            raise ValueError("successful extraction must contain at least one operation")
        if self.needs_clarification and not self.clarification_question:
            # Allow operation-level clarification questions; service should aggregate.
            op_questions = [op.clarification_question for op in self.operations if op.clarification_question]
            if op_questions:
                self.clarification_question = op_questions[0]
        return self


class PendingConfirmationPayload(StrictSchema):
    version: int = 1
    source_message_id: str | None = None
    source_text: str = ""
    operations: list[TransactionOperationDraft] = Field(default_factory=list)
    created_from: Literal["extraction", "correction"] = "extraction"


MANUAL_TRANSACTION_TYPES = frozenset(
    {
        TransactionType.CASH_SALE,
        TransactionType.MOBILE_MONEY_SALE,
        TransactionType.EXPENSE,
        TransactionType.STOCK_PURCHASE,
        TransactionType.SUPPLIER_PAYMENT,
        TransactionType.PERSONAL_WITHDRAWAL,
        TransactionType.INTERNAL_TRANSFER,
        TransactionType.OWNER_CONTRIBUTION,
    }
)


class TransactionCreate(StrictSchema):
    """Création manuelle d'une opération financière simple.

    Les types gérés par un flux dédié (vente à crédit, remboursement de créance,
    déclaration de solde) sont refusés ici pour éviter les doubles écritures.

    ``supplier_name`` ne sert qu'aux achats de stock et aux paiements
    fournisseur (``stock_purchase`` / ``supplier_payment``) : il crée ou relie
    le fournisseur du commerce et le lie à l'opération créée. Pour les autres
    types, il est ignoré (aucun fournisseur créé ni lié).
    """

    transaction_type: TransactionType
    amount: int = Field(..., gt=0, le=MAX_MONEY_AMOUNT, description="Montant en FCFA/XOF, entier positif")
    currency: str = Field(default="XOF", min_length=3, max_length=8)
    payment_method: PaymentMethod = Field(default=PaymentMethod.UNKNOWN)
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    occurred_at: datetime | None = None
    source_account: str | None = Field(default=None, max_length=120)
    destination_account: str | None = Field(default=None, max_length=120)
    supplier_name: str | None = Field(
        default=None,
        max_length=160,
        description=(
            "Fournisseur pour un achat de stock ou un paiement fournisseur "
            "(stock_purchase / supplier_payment) uniquement : crée ou relie le "
            "fournisseur du commerce et le lie à l'opération. Ignoré pour les "
            "autres types."
        ),
    )

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("supplier_name")
    @classmethod
    def normalize_supplier_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("transaction_type")
    @classmethod
    def reject_dedicated_flows(cls, value: TransactionType) -> TransactionType:
        if value not in MANUAL_TRANSACTION_TYPES:
            raise ValueError(
                "Ce type d'opération dispose d'un flux dédié : utilisez "
                "POST /api/sales pour une vente à crédit, "
                "POST /api/receivables/{id}/repayments pour un remboursement, "
                "ou la déclaration de solde pour un compte financier."
            )
        return value

    @model_validator(mode="after")
    def validate_transfer_direction(self) -> "TransactionCreate":
        if self.transaction_type == TransactionType.INTERNAL_TRANSFER:
            if not (self.source_account or "").strip() or not (
                self.destination_account or ""
            ).strip():
                raise ValueError(
                    "Un transfert interne exige source_account et destination_account "
                    "(cash ou mobile_money)."
                )
        return self


class TransactionCorrection(StrictSchema):
    """Correction contrôlée d'une opération confirmée.

    Le type et le compte ne changent pas : seuls le montant, la catégorie et la
    description peuvent être corrigés. La raison est obligatoire et auditée.
    """

    amount: int | None = Field(default=None, gt=0, le=MAX_MONEY_AMOUNT)
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def require_a_change(self) -> "TransactionCorrection":
        if not ({"amount", "category", "description"} & set(self.model_fields_set)):
            raise ValueError("at least one of amount, category or description is required")
        return self


class TransactionCancellation(StrictSchema):
    """Annulation traçable d'une opération confirmée isolée.

    La raison est obligatoire. L'écriture d'origine reste confirmée et une
    écriture de reversal liée inverse exactement ses effets sur les comptes.
    """

    reason: str = Field(..., min_length=3, max_length=500)


class TransactionRead(StrictSchema):
    id: str
    business_id: str
    account_id: str | None = None
    counter_account_id: str | None = None
    customer_id: str | None = None
    # Lot 4b : fournisseur lié à l'achat/paiement (nullable, aucun nom
    # dénormalisé exposé). Additif : les écritures sans fournisseur restent
    # sérialisées avec ``supplier_id: null``.
    supplier_id: str | None = None
    related_receivable_id: str | None = None
    sale_id: str | None = None
    reversal_of_id: str | None = None
    type: TransactionType
    status: TransactionStatus
    amount: int
    currency: str
    payment_method: PaymentMethod
    category: str | None = None
    description: str | None = None
    occurred_at: datetime
    source_message_id: str | None = None
    idempotency_key: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True, extra="forbid")


class TransactionCorrectionRead(StrictSchema):
    id: str
    transaction_id: str
    reason: str
    before_json: str
    after_json: str
    corrected_at: datetime
    actor_user_id: str | None = None

    model_config = ConfigDict(from_attributes=True, extra="forbid")


class PendingConfirmationDecision(StrictSchema):
    """Résultat d'une confirmation ou d'une annulation depuis l'interface.

    ``ok=False`` n'est pas une erreur HTTP : la confirmation a été refusée
    (expirée, déjà traitée, validation) et le message explique pourquoi. Aucune
    opération n'est alors enregistrée.
    """

    id: str
    kind: str = "transaction_preview"
    status: PendingConfirmationStatus
    ok: bool
    message: str
    transactions: list[TransactionRead] = Field(default_factory=list)
    sale_id: str | None = None
    conversation_state: ConversationState = ConversationState.IDLE


class PendingConfirmationRead(StrictSchema):
    id: str
    business_id: str
    conversation_id: str
    kind: str
    status: PendingConfirmationStatus
    payload: dict[str, Any]
    confirmation_prompt: str | None = None
    expires_at: datetime | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True, extra="ignore")
