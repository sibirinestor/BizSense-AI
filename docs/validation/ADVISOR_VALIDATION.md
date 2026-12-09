# Advisor validation

**Date :** 2026-12-09
**Statut :** synthetic diagnostic + regression validation ; pas calibration terrain.

## Source

`BusinessReasoningService`, `BusinessDiagnostic`, `detect_diagnostic_kind`, `build_diagnostic`, `format_fcfa`, `answer_business_intelligence`, `_handle_turn`, `_consultation_answer`.

**Kinds réellement implémentés** : `cash_drop`, `cash_gap`, `overdue_receivables`, `receivables_accumulation`, `expense_rise`, `activity_drop`, `data_quality`. Pas inventer `margin`, `pricing`, `customer`, `supplier`, `stock`, `return`, `prediction`. **Marge brute** séparément `assistant_insights._MARGIN`, `build_daily_report`, `gross_margin_estimate`, `gross_margin_note`, `margin_note`, coût absent + output `depenses` + charges.

### Structure obligatoire

`kind`, `title`, `observation`, `evidence`, `period_start`, `period_end`, `possible_causes`, `confidence`, `confidence_reason`, `limits`, `action`. Output `Diagnostic`, `Période`, `Observation`, `Preuves`, `Causes possibles (à vérifier)`, `Confiance`, `Limites`, `Action recommandée`. `fact` vs `hypothesis`, `_basis`, `cause possible`, `non prouvé`. `CONFIRMED`, source backend, `business_id`.

Confidence `élevée`, `moyenne`, `faible`, `_confidence`. Conditions current / previous transactions, `missing_data`, `margin`, `cost`. Conditions strictes. Limites `base_limits`.

---

# Fixtures synthetic testées / à tester dans validation corpus

Repo tests `test_advisor_structured_diagnostics`, `test_ai_finalization_corpus_diagnostics`, `test_ai_finalization_corpus_data_quality`, `test_business_intelligence`, `test_phase6`, `test_p0`, `test_lot`, `test_internal`.

## Scénario 1 — trésorerie diminue malgré ventes régulières

Synthetic current + previous sales regulière + output augmenté. `cash_drop`. Evidence `inflow`, `outflow`, `previous_inflow`, `previous_outflow`, `current_in`, `current_out`. `current.sales`, `previous.sales`, `current.sales > 0`, `current.sales == previous`. Cash vs crédit : `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`. Ventes régulières + caisse down needs `_cash_movement`, `sales`, `credit_sales`, `repayments`. Cause possible vente à crédit + sorties hausse, pas cause prouvée.

## Scénario 2 — ventes augmentent sans augmentation liquidités

`sales` + `collected`, `cash`, `mobile`, `repayments`. `CREDIT_SALE` `sales_total` + no inflow, vente paid vs credit, remboursement séparé. Cash current vs previous. `_answer_health`, `_answer_day_summary`. Condition diagnostic `activity_drop` not fire, `cash_drop`.

## Scénario 3 — accumulation créances

`_open_receivable_rows`, `_overdue_rows`, `receivable_remaining`, `is_open_receivable`, `receivables_accumulation`, `overdue_receivables`. `original_amount`, `outstanding_amount`, `settled`, `partially_paid`, `partial`, `open`, `settled_with_positive_outstanding`. Current `credit_sales`, `repayments`. `_answer_receivables`. No false totals.

## Scénario 4 — dépenses inhabituelles

`expense_rise`. `_expense_total`, `expenses`, `stock`, `supplier`, `_expense_categories`, `_expense_categories`, `_top_expense_categories`. Category output top 3 + `non catégorisé`. Reversal + corrected + return filters. `current.expenses`, `previous`. `unusual_expenses`, `sales_drop`.

## Scénario 5 — créances en retard

`overdue_receivables`, `_overdue_rows`, `due_date`, `is_overdue`, `due_today`, `without_due_date`, `overdue_count`, `overdue_amount`, `_receivables_summary`. `as_utc`. Conditions due `< start`, `due_today`, `due <=`, business vs UTC unresolved D5. Partial + `settled`, `reversal`, `reversal remboursement`.

## Scénario 6 — déséquilibre espèces vs Mobile Money

`get_account_balances`, `get_cash_gap`, `_negative_accounts`, `_account_balances`, `_cash_movement`, `cash`, `mobile`, `FinancialAccount`, `source`, `destination`. `INTERNAL_TRANSFER` no expense + no income. `cash_gap`, `cash_drop`. `_cash_gap`.

## Scénario 7 — marges faibles

- `_MARGIN`, `gross_margin_estimate`, `gross_margin_note`, `margin`, `purchase_price`, `sale_price`, `cost`, `SaleLine`, `Sale`, `unit_price`, `sale_price`.
- Marge brute = ventes - `purchase_price`, condition `margin is None` if any cost missing. Ne pas assimiler `report.financial.expenses` = COGS sans vérification. **Observation** output `depenses` peut être exploitation + stock + fournisseur, pas marge brute.
- Causes possibles faible marge : prix de vente vs coût d'achat + stock + remise + retour + transport + frais + promotion + prix habituel + facture. Pas prouver.
- `bénéfice net`, charges fixes, impôts, amortissements, salaires, loyer, `gross_margin` not `net`.
- Source `_MARGIN`, `_gross_margin`. Marge faible `margin < seuil` sans seuil inventé. Conditions D1/D4 + business humaine.

## Scénario 8 — données insuffisantes

- `data_quality`. `report.data_quality.missing`, `_validate`, `margin`, `margin_note`.
- Conditions no transactions current/previous, `occurred_at`, `category`, `customer`, `due_date`, `purchase_price`, `payment_method`, `receivable`, `source`, `stock`.
- `non mesuré`, `donnée manquante`, `non disponible`, `non arbitré`, `incohérence`, `non catégorisé`, `sans coût`. Never zero.
- `settled_with_positive_outstanding`, `open_status_with_zero_outstanding`, `unknown_status`, `missing_or_invalid`, `negative`, `unlinked`, `history_inconsistent`, `receivable_history`. `inconsistent_receivables`.
- Source `_detect_occurred_at`, `_has`, clarifications + pending + confirmation.

## Scénario 9 — corrections + reversal + retour + annulation

Correction `correct_transaction`, `TransactionCorrection`, balance delta + audit ; `amount`, `category`, `description` modifiables, `occurred_at` + type + compte conservés. Pas `reversal + remplacement`. `cancel_transaction`, `reversal`, `reversal_of_id`. `_looks_like_merchant_refund`, retour `EXPENSE`. Reversal + correction no double.

## Scénario 10 — périodes

`_comparison_pair`, `_period`, `current`, `previous`, `label`, `previous_label`. `today`, `yesterday`, `week`, `current_week`, `last_week`, `month`, `last_month`, `custom`, `start`, `end`, `period_start`, `period_end`. `occurred_at`, `_start_of_day`, `_end_of_day`, `_period_activity`.

- Période vide current + previous `_confidence`. Période courte + durée précédente + même période.
- `_detect_occurred_at`, `hier`, `demain`, invalid. Conditions D5.
- Clôture `DailyAccountClose`, `FinancialSnapshot`, `reversal_of_prior_period`, `repayments_after`.

# Résultats mesurés session

- `test_advisor_structured_diagnostics`, corpus diagnostic + data quality + BI + weekly + P0 + lot : **103 passed**.
- Full Finalization diagnostic **20** + data quality **20** + amounts + multi + corrections + other **190**.
- Full repo `3280e13` **1693 passed** baseline ; current repo + internal validation **1698 passed + 19 skipped**.
- No real margins + Lomé + pilote measured.

# Correctifs minimaux liés Advisor

- Signes reversal `business_advisor`, `assistant_insights`, `business_intelligence`, `financial_snapshot`.
- `_receivables_summary`, `_receivables`, `receivable_remaining`, `_as_utc`.
- `Décaissements` added `cash_drop`.
- Conversation diagnostic priorité `_handle_turn`.
- No change D1/D4/D5.
- No LLM numeric invention + no confidence overstating.
