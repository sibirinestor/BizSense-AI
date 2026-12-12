"""Contrats du snapshot financier transmis à l'analyse IA.

Le snapshot est construit exclusivement à partir de données backend. Il ne
contient ni identité client, ni coordonnées, ni note libre de clôture. Les
montants sont des entiers FCFA et les listes sont ordonnées de façon stable afin
que le hash SHA-256 soit reproductible.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import PaymentMethod, TransactionType


class SnapshotSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SnapshotPeriod(SnapshotSchema):
    start_date: date
    end_date: date
    days: int = Field(ge=1, le=31)
    timezone: str = Field(min_length=1, max_length=64)


class SnapshotClose(SnapshotSchema):
    id: str = Field(min_length=1, max_length=64)
    account_id: str = Field(min_length=1, max_length=64)
    account_name: str = Field(max_length=120)
    account_type: str = Field(min_length=1, max_length=32)
    close_date: date
    theoretical_balance: int
    declared_balance: int = Field(ge=0)
    difference: int
    # Convention existante de P0-A : declared_balance - theoretical_balance.
    difference_definition: Literal["declared_minus_theoretical"] = (
        "declared_minus_theoretical"
    )
    currency: str = Field(min_length=3, max_length=8)
    status: str = Field(min_length=1, max_length=16)


class SnapshotAccount(SnapshotSchema):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(max_length=120)
    account_type: str = Field(min_length=1, max_length=32)
    currency: str = Field(min_length=3, max_length=8)
    opening_balance: int = Field(ge=0)
    theoretical_balance: int
    declared_balance: int | None = Field(default=None, ge=0)
    difference: int | None = None
    declared_at: datetime | None = None


class SnapshotTransaction(SnapshotSchema):
    id: str = Field(min_length=1, max_length=64)
    type: TransactionType
    amount: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=8)
    occurred_at: datetime
    account_id: str | None = Field(default=None, max_length=64)
    counter_account_id: str | None = Field(default=None, max_length=64)
    payment_method: PaymentMethod
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=160)


# Convention « agrégat net signé » : les totaux monétaires de flux sont la
# somme des montants signés de la période. Une écriture de reversal qui annule
# une opération née avant la période rend donc l'agrégat négatif ; ce n'est pas
# une donnée corrompue. Les compteurs, les montants bruts, les soldes déclarés
# et les créances restent, eux, strictement positifs ou nuls.
class SnapshotTransactionTypeAggregate(SnapshotSchema):
    type: TransactionType
    count: int = Field(ge=0)
    gross_amount: int = Field(ge=0)
    inflow_total: int
    outflow_total: int
    unassigned_count: int = Field(ge=0)
    non_reconcilable_count: int = Field(ge=0)


class SnapshotDay(SnapshotSchema):
    date: date
    transaction_count: int = Field(ge=0)
    inflow_total: int
    outflow_total: int
    net_treasury_delta: int


class SnapshotActivity(SnapshotSchema):
    transaction_count: int = Field(ge=0)
    cash_sales_total: int
    mobile_money_sales_total: int
    credit_sales_total: int
    sales_total: int
    # D1 explicit split. sales_total remains compatible alias for sales_net.
    sales_gross: int = 0
    returns: int = 0
    sales_net: int = 0
    repayments_total: int
    expense_total: int
    # FIN-D4 (additif) : frais Mobile Money reconnus, séparés du poste
    # EXPENSE. ``expense_total`` garde sa sémantique historique
    # (fonctionnement + remboursements sortants, hors frais et hors retours).
    mobile_money_fee_total: int = 0
    # FIN-D4 (additif, défaut 0 = anciens snapshots lisibles) : seaux
    # canoniques disjoints de l'agrégateur + totaux de sorties nommés.
    # ``expense_total`` reste l'alias legacy (operating + outgoing).
    operating_expenses: int = 0
    outgoing_refunds: int = 0
    accepted_returns: int = 0
    sorties_professionnelles: int = 0
    sorties_totales_tresorerie: int = 0
    stock_purchase_total: int
    supplier_payment_total: int
    personal_withdrawal_total: int
    owner_contribution_total: int = 0
    internal_transfer_total: int
    inflow_total: int
    outflow_total: int
    net_treasury_delta: int
    by_type: list[SnapshotTransactionTypeAggregate] = Field(default_factory=list)
    daily: list[SnapshotDay] = Field(default_factory=list)
    transactions: list[SnapshotTransaction] = Field(default_factory=list)


class SnapshotReceivables(SnapshotSchema):
    as_of_date: date
    open_count: int = Field(ge=0)
    overdue_count: int = Field(ge=0)
    overdue_total: int = Field(ge=0)
    total_outstanding: int = Field(ge=0)
    without_due_date_count: int = Field(ge=0)
    repayments_count: int = Field(ge=0)
    repayments_total: int = Field(ge=0)
    unlinked_repayment_count: int = Field(ge=0)


class SnapshotQuality(SnapshotSchema):
    sufficient_for_analysis: bool
    insufficiency_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    days_without_transactions: list[date] = Field(default_factory=list)
    unassigned_transaction_count: int = Field(ge=0)
    uncategorized_transaction_count: int = Field(ge=0)
    non_reconcilable_transaction_count: int = Field(ge=0)
    transactions_truncated: bool = False
    close_theoretical_mismatch: bool = False
    receivable_history_inconsistent: bool = False


class FinancialSnapshot(SnapshotSchema):
    """Entrée structurée et déterministe de l'analyse financière."""

    schema_version: Literal["p0b-1"] = "p0b-1"
    currency: str = Field(min_length=3, max_length=8)
    timezone: str = Field(min_length=1, max_length=64)
    period: SnapshotPeriod
    close: SnapshotClose
    accounts: list[SnapshotAccount] = Field(default_factory=list)
    activity: SnapshotActivity
    receivables: SnapshotReceivables
    quality: SnapshotQuality
    references: dict[str, int] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# B3 - Contrat métier de résultat d'analyse. Strict, sans montant flottant,
# sans propriété supplémentaire. Les montants financiers sont validés et
# remplacés côté backend à partir des références du snapshot.
# ---------------------------------------------------------------------------


class AnalysisResultSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnalysisFact(AnalysisResultSchema):
    statement: str = Field(min_length=1, max_length=280)
    reference: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9_.-]+$")
    amount: int


class AnalysisHypothesis(AnalysisResultSchema):
    statement: str = Field(min_length=1, max_length=280)
    reason: str = Field(min_length=1, max_length=280)
    confidence: Literal["low", "medium", "high"]


class AnalysisMissingData(AnalysisResultSchema):
    code: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$")
    label: str = Field(min_length=1, max_length=160)


class AnalysisRecommendation(AnalysisResultSchema):
    action: str = Field(min_length=1, max_length=280)
    priority: Literal["low", "medium", "high"]


class AnalysisConfidence(AnalysisResultSchema):
    level: Literal["low", "medium", "high"]
    score: int = Field(ge=0, le=100)
    reasons: list[str] = Field(default_factory=list, max_length=8)


class FinancialAnalysisResultPayload(AnalysisResultSchema):
    """Résultat métier strict validé par le backend avant persistance."""

    summary: str = Field(min_length=1, max_length=500)
    facts: list[AnalysisFact] = Field(default_factory=list, max_length=12)
    hypotheses: list[AnalysisHypothesis] = Field(default_factory=list, max_length=8)
    missing_data: list[AnalysisMissingData] = Field(default_factory=list, max_length=10)
    recommendations: list[AnalysisRecommendation] = Field(default_factory=list, max_length=8)
    confidence: AnalysisConfidence


class AIAnalysisCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    close_id: str = Field(min_length=1, max_length=64)


class AIAnalysisRead(BaseModel):
    """Vue diagnostic complète (admin/support technique autorisé)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    business_id: str
    analysis_type: str
    close_id: str
    account_id: str | None = None
    period_start: date
    period_end: date
    status: str
    provider: str | None = None
    model: str | None = None
    snapshot_hash: str
    result: FinancialAnalysisResultPayload | None = None
    confidence: str | None = None
    error_code: str | None = None
    created_by_user_id: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


# ---------------------------------------------------------------------------
# Vue commerçant : uniquement des informations exploitables, sans identifiants
# techniques, références snapshot, codes internes ni score numérique.
# ---------------------------------------------------------------------------


class MerchantAnalysisFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=280)
    amount: int


class MerchantAnalysisHypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=280)
    reason: str = Field(min_length=1, max_length=280)


class MerchantMissingData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=160)


class MerchantRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(min_length=1, max_length=280)


class MerchantAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=500)
    facts: list[MerchantAnalysisFact] = Field(default_factory=list, max_length=12)
    hypotheses: list[MerchantAnalysisHypothesis] = Field(default_factory=list, max_length=8)
    missing_data: list[MerchantMissingData] = Field(default_factory=list, max_length=10)
    recommendations: list[MerchantRecommendation] = Field(default_factory=list, max_length=8)
    confidence_label: str = Field(min_length=1, max_length=40)


class MerchantAIAnalysisRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    business_id: str
    analysis_type: str
    close_id: str
    account_id: str | None = None
    period_start: date
    period_end: date
    status: str
    result: MerchantAnalysisResult | None = None
    confidence_label: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
