import enum


class UserRole(str, enum.Enum):
    MERCHANT_OWNER = "merchant_owner"
    ADMIN = "admin"
    SUPPORT = "support"
    SUPER_ADMIN = "super_admin"


class ConversationState(str, enum.Enum):
    IDLE = "idle"
    PROCESSING_MESSAGE = "processing_message"
    AWAITING_TRANSACTION_CONFIRMATION = "awaiting_transaction_confirmation"
    AWAITING_TRANSACTION_CORRECTION = "awaiting_transaction_correction"
    AWAITING_CLARIFICATION = "awaiting_clarification"
    AWAITING_ACCOUNT_DECLARATION = "awaiting_account_declaration"
    AWAITING_SALE_CLARIFICATION = "awaiting_sale_clarification"
    AWAITING_SALE_CONFIRMATION = "awaiting_sale_confirmation"
    AWAITING_SALE_CORRECTION = "awaiting_sale_correction"


class MessageDirection(str, enum.Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class MessageType(str, enum.Enum):
    TEXT = "text"
    AUDIO = "audio"
    INTERACTIVE = "interactive"
    SYSTEM = "system"
    UNKNOWN = "unknown"


class MessageStatus(str, enum.Enum):
    RECEIVED = "received"
    PROCESSED = "processed"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    FAILED = "failed"


class TransactionType(str, enum.Enum):
    CASH_SALE = "cash_sale"
    MOBILE_MONEY_SALE = "mobile_money_sale"
    CREDIT_SALE = "credit_sale"
    EXPENSE = "expense"
    STOCK_PURCHASE = "stock_purchase"
    SUPPLIER_PAYMENT = "supplier_payment"
    CUSTOMER_REPAYMENT = "customer_repayment"
    PERSONAL_WITHDRAWAL = "personal_withdrawal"
    INTERNAL_TRANSFER = "internal_transfer"
    OWNER_CONTRIBUTION = "owner_contribution"
    CASH_BALANCE_DECLARATION = "cash_balance_declaration"
    MOBILE_MONEY_BALANCE_DECLARATION = "mobile_money_balance_declaration"


class TransactionStatus(str, enum.Enum):
    PENDING_CONFIRMATION = "pending_confirmation"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    CORRECTED = "corrected"


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    MOBILE_MONEY = "mobile_money"
    UNKNOWN = "unknown"


class PendingConfirmationStatus(str, enum.Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class SaleStatus(str, enum.Enum):
    PENDING_CONFIRMATION = "pending_confirmation"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class ReconciliationCompleteness(str, enum.Enum):
    """Statut de complétude d'un bilan de rapprochement.

    Défini explicitement dans docs/FINANCIAL_RULES.md (Section « Règles de
    complétude des bilans »).
    """

    COMPLETE = "complete"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"
