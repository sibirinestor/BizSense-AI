from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


NotificationCategory = Literal["sales", "expenses", "stock", "receivables", "cash", "report"]
NotificationChannel = Literal["in_app", "voice", "push", "whatsapp"]


class SalesReport(BaseModel):
    count: int = 0
    revenue: int = 0
    cash: int = 0
    mobile_money: int = 0
    credit: int = 0
    collected: int = 0
    # D1 explicit split. `revenue` remains compatible alias for sales_net.
    sales_gross: int = 0
    returns: int = 0
    sales_net: int = 0
    previous_day_revenue: int | None = None
    same_weekday_revenue: int | None = None
    change_vs_previous_day_pct: float | None = None
    change_vs_same_weekday_pct: float | None = None


class ProductAmount(BaseModel):
    description: str
    quantity: Decimal = Decimal("0")
    revenue: int = 0


class CategoryAmount(BaseModel):
    category: str
    amount: int


class ExpenseReport(BaseModel):
    count: int = 0
    total: int = 0
    operating: int = 0
    stock: int = 0
    supplier: int = 0
    by_category: list[CategoryAmount] = Field(default_factory=list)
    previous_day_total: int | None = None
    change_vs_previous_day_pct: float | None = None


class CollectionReport(BaseModel):
    cash: int = 0
    mobile_money: int = 0
    repayments: int = 0
    total: int = 0


class ReceivableReport(BaseModel):
    new_credit: int = 0
    repayments_received: int = 0
    outstanding: int = 0
    overdue_count: int = 0
    overdue_amount: int = 0
    due_today_count: int = 0
    due_today_amount: int = 0


class LowStockAlert(BaseModel):
    product_id: str
    name: str
    quantity: Decimal
    unit: str
    threshold: Decimal | None = None
    sold_last_7_days: Decimal | None = None
    days_of_cover: Decimal | None = None


class StockReport(BaseModel):
    tracked_count: int = 0
    low_stock: list[LowStockAlert] = Field(default_factory=list)
    top_products: list[ProductAmount] = Field(default_factory=list)
    missing_cost_count: int = 0


class FinancialReport(BaseModel):
    revenue: int = 0
    expenses: int = 0
    gross_margin_estimate: int | None = None
    gross_margin_note: str
    theoretical_cash_total: int | None = None
    cash_gap: int | None = None
    cash_gap_note: str


class DataQualityReport(BaseModel):
    has_sales: bool = False
    has_expenses: bool = False
    missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class DailyAdvice(BaseModel):
    positive: str | None = None
    attention: str | None = None
    tomorrow: str | None = None


class DailyReport(BaseModel):
    business_id: str
    report_date: date
    timezone: str
    currency: str
    generated_at: datetime
    sales: SalesReport
    expenses: ExpenseReport
    collections: CollectionReport
    receivables: ReceivableReport
    stock: StockReport
    financial: FinancialReport
    data_quality: DataQualityReport
    advice: DailyAdvice
    text: str


class PeriodReport(BaseModel):
    business_id: str
    report_type: Literal["weekly", "monthly"]
    period_start: date
    period_end: date
    timezone: str
    currency: str
    generated_at: datetime
    facts: dict[str, Any]
    text: str


class StoredReportRead(BaseModel):
    id: str
    business_id: str
    report_type: Literal["daily", "weekly", "monthly"]
    period_start: date
    period_end: date
    generated_at: datetime
    status: str
    text: str
    payload: dict[str, Any]


class NotificationRead(BaseModel):
    id: str
    business_id: str
    category: str
    priority: str
    title: str
    body: str
    data: dict[str, Any] = Field(default_factory=dict)
    status: str
    scheduled_for: datetime
    created_at: datetime
    read_at: datetime | None = None


class NotificationList(BaseModel):
    unread_count: int
    items: list[NotificationRead]


class NotificationPreferenceRead(BaseModel):
    business_id: str
    enabled_categories: list[NotificationCategory]
    channels: list[NotificationChannel]
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    daily_report_enabled: bool
    daily_report_time: str
    weekly_report_enabled: bool
    weekly_report_time: str
    monthly_report_enabled: bool
    monthly_report_time: str
    paused_until: datetime | None = None


class NotificationPreferenceUpdate(BaseModel):
    enabled_categories: list[NotificationCategory] | None = None
    channels: list[NotificationChannel] | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    daily_report_enabled: bool | None = None
    daily_report_time: str | None = None
    weekly_report_enabled: bool | None = None
    weekly_report_time: str | None = None
    monthly_report_enabled: bool | None = None
    monthly_report_time: str | None = None
    paused_until: datetime | None = None

    @field_validator(
        "daily_report_time",
        "weekly_report_time",
        "monthly_report_time",
        "quiet_hours_start",
        "quiet_hours_end",
    )
    @classmethod
    def validate_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parts = value.strip().split(":")
        if len(parts) != 2:
            raise ValueError("L'heure doit être au format HH:MM.")
        try:
            hour, minute = int(parts[0]), int(parts[1])
        except ValueError as exc:
            raise ValueError("L'heure doit être au format HH:MM.") from exc
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("L'heure doit être au format HH:MM.")
        return f"{hour:02d}:{minute:02d}"
