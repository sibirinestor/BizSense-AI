"""Deterministic financial rules for BizSense AI.

All money-impact calculations live here. AI/extraction must never compute financial totals.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.enums import PaymentMethod, TransactionType
from app.schemas.transaction import TransactionOperationDraft


@dataclass
class OperationImpact:
    operation_index: int
    transaction_type: TransactionType
    amount: int
    sales_delta: int = 0
    cash_delta: int = 0
    mobile_money_delta: int = 0
    receivable_delta: int = 0
    payable_delta: int = 0
    professional_expense_delta: int = 0
    stock_purchase_delta: int = 0
    personal_withdrawal_delta: int = 0
    owner_contribution_delta: int = 0
    consolidated_treasury_delta: int = 0
    creates_sale: bool = False
    creates_encaissement: bool = False
    affects_consolidated_treasury: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class FinancialValidationResult:
    ok: bool
    impacts: list[OperationImpact] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    can_compute_net_profit: bool = False
    net_profit_reason: str | None = None


def _payment_delta(amount: int, payment_method: PaymentMethod) -> tuple[int, int]:
    if payment_method == PaymentMethod.CASH:
        return amount, 0
    if payment_method == PaymentMethod.MOBILE_MONEY:
        return 0, amount
    return 0, 0


def evaluate_operation(op: TransactionOperationDraft) -> OperationImpact:
    impact = OperationImpact(
        operation_index=op.operation_index,
        transaction_type=op.transaction_type,
        amount=op.amount,
    )
    amount = op.amount
    pm = op.payment_method

    if op.transaction_type == TransactionType.CASH_SALE:
        impact.sales_delta = amount
        impact.cash_delta = amount
        impact.consolidated_treasury_delta = amount
        impact.creates_sale = True
        impact.creates_encaissement = True
        impact.affects_consolidated_treasury = True
        if pm == PaymentMethod.MOBILE_MONEY:
            # Draft type/payment mismatch; caller should validate.
            impact.warnings.append("cash_sale_with_mobile_money_payment_method")

    elif op.transaction_type == TransactionType.MOBILE_MONEY_SALE:
        impact.sales_delta = amount
        impact.mobile_money_delta = amount
        impact.consolidated_treasury_delta = amount
        impact.creates_sale = True
        impact.creates_encaissement = True
        impact.affects_consolidated_treasury = True
        if pm == PaymentMethod.CASH:
            impact.warnings.append("mobile_money_sale_with_cash_payment_method")

    elif op.transaction_type == TransactionType.CREDIT_SALE:
        impact.sales_delta = amount
        impact.receivable_delta = amount
        impact.creates_sale = True
        impact.creates_encaissement = False
        impact.affects_consolidated_treasury = False
        # No treasury impact immediately.

    elif op.transaction_type == TransactionType.CUSTOMER_REPAYMENT:
        cash_delta, momo_delta = _payment_delta(amount, pm)
        impact.cash_delta = cash_delta
        impact.mobile_money_delta = momo_delta
        impact.receivable_delta = -amount
        impact.consolidated_treasury_delta = cash_delta + momo_delta
        impact.creates_sale = False
        impact.creates_encaissement = True
        impact.affects_consolidated_treasury = True

    elif op.transaction_type == TransactionType.SUPPLIER_PAYMENT:
        cash_delta, momo_delta = _payment_delta(amount, pm)
        impact.cash_delta = -cash_delta
        impact.mobile_money_delta = -momo_delta
        impact.consolidated_treasury_delta = -(cash_delta + momo_delta)
        impact.affects_consolidated_treasury = True

    elif op.transaction_type == TransactionType.STOCK_PURCHASE:
        cash_delta, momo_delta = _payment_delta(amount, pm)
        impact.cash_delta = -cash_delta
        impact.mobile_money_delta = -momo_delta
        impact.stock_purchase_delta = amount
        impact.consolidated_treasury_delta = -(cash_delta + momo_delta)
        impact.affects_consolidated_treasury = True

    elif op.transaction_type == TransactionType.EXPENSE:
        cash_delta, momo_delta = _payment_delta(amount, pm)
        impact.cash_delta = -cash_delta
        impact.mobile_money_delta = -momo_delta
        impact.professional_expense_delta = amount
        impact.consolidated_treasury_delta = -(cash_delta + momo_delta)
        impact.affects_consolidated_treasury = True

    elif op.transaction_type == TransactionType.PERSONAL_WITHDRAWAL:
        cash_delta, momo_delta = _payment_delta(amount, pm)
        impact.cash_delta = -cash_delta
        impact.mobile_money_delta = -momo_delta
        impact.personal_withdrawal_delta = amount
        impact.consolidated_treasury_delta = -(cash_delta + momo_delta)
        impact.affects_consolidated_treasury = True
        # Not a professional expense.

    elif op.transaction_type == TransactionType.OWNER_CONTRIBUTION:
        # Apport du propriétaire : entrée de trésorerie, mais jamais une vente
        # ni un revenu commercial.
        cash_delta, momo_delta = _payment_delta(amount, pm)
        impact.cash_delta = cash_delta
        impact.mobile_money_delta = momo_delta
        impact.owner_contribution_delta = amount
        impact.consolidated_treasury_delta = cash_delta + momo_delta
        impact.creates_sale = False
        impact.creates_encaissement = False
        impact.affects_consolidated_treasury = True

    elif op.transaction_type == TransactionType.INTERNAL_TRANSFER:
        # Directional transfer must be represented in description/source/destination.
        # Default to cash -> mobile money only when explicitly indicated by extraction.
        source = (op.source_account or "").lower()
        dest = (op.destination_account or "").lower()
        if "cash" in source and ("momo" in dest or "mobile" in dest):
            impact.cash_delta = -amount
            impact.mobile_money_delta = amount
        elif ("momo" in source or "mobile" in source) and "cash" in dest:
            impact.cash_delta = amount
            impact.mobile_money_delta = -amount
        else:
            impact.warnings.append("internal_transfer_direction_unknown")
        impact.consolidated_treasury_delta = 0
        impact.affects_consolidated_treasury = False

    return impact


def validate_operations(operations: list[TransactionOperationDraft]) -> FinancialValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    impacts: list[OperationImpact] = []

    if not operations:
        return FinancialValidationResult(ok=False, errors=["no_operations"])

    for op in operations:
        if op.amount <= 0:
            errors.append(f"operation_{op.operation_index}:amount_must_be_positive")
            continue
        if op.currency.upper() != "XOF":
            errors.append(f"operation_{op.operation_index}:unsupported_currency")
        if op.needs_clarification:
            errors.append(f"operation_{op.operation_index}:needs_clarification")

        impact = evaluate_operation(op)
        impacts.append(impact)
        warnings.extend([f"operation_{op.operation_index}:{w}" for w in impact.warnings])

        # Type-specific validations
        if op.transaction_type in {
            TransactionType.CASH_SALE,
            TransactionType.MOBILE_MONEY_SALE,
            TransactionType.EXPENSE,
            TransactionType.STOCK_PURCHASE,
            TransactionType.SUPPLIER_PAYMENT,
            TransactionType.CUSTOMER_REPAYMENT,
            TransactionType.PERSONAL_WITHDRAWAL,
            TransactionType.OWNER_CONTRIBUTION,
        }:
            if op.payment_method == PaymentMethod.UNKNOWN:
                # Credit sale is excluded; others need payment method for treasury impact.
                errors.append(f"operation_{op.operation_index}:payment_method_required")

        if op.transaction_type == TransactionType.CREDIT_SALE and not op.customer_name:
            errors.append(f"operation_{op.operation_index}:customer_required_for_credit_sale")
        if op.transaction_type == TransactionType.CUSTOMER_REPAYMENT and not op.customer_name:
            errors.append(f"operation_{op.operation_index}:customer_required_for_repayment")
        if op.transaction_type == TransactionType.INTERNAL_TRANSFER:
            if "internal_transfer_direction_unknown" in impact.warnings:
                errors.append(f"operation_{op.operation_index}:transfer_direction_required")

        # Enforce type/payment coherence for sales.
        if op.transaction_type == TransactionType.CASH_SALE and op.payment_method == PaymentMethod.MOBILE_MONEY:
            errors.append(f"operation_{op.operation_index}:sale_type_payment_mismatch")
        if op.transaction_type == TransactionType.MOBILE_MONEY_SALE and op.payment_method == PaymentMethod.CASH:
            errors.append(f"operation_{op.operation_index}:sale_type_payment_mismatch")

    # Net profit guardrail
    can_compute_net_profit = False
    net_profit_reason = "insufficient_data: net profit requires complete revenue, COGS, expenses and period scope"
    # We never compute net profit in Phase 2.

    return FinancialValidationResult(
        ok=len(errors) == 0,
        impacts=impacts,
        errors=errors,
        warnings=warnings,
        can_compute_net_profit=can_compute_net_profit,
        net_profit_reason=net_profit_reason,
    )
