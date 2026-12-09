# Validation financière E2E

**Date :** 2026-12-09
**Statut :** `READY FOR INTERNAL TESTING`, pas pilote réel.
**Données :** synthétiques, commerces fictifs. **Bases :** tests isolés + SQLite projet + PostgreSQL temporaire backup séparé. Pas base réelle.

## Reconciliation commune

Chaque scénario testé ou inventorié relie, lorsque le type le supporte : **Transaction + FinancialAccount solde espèces / Mobile Money + `aggregate_activity` + `FinancialSnapshot` + `build_daily_report` + `build_period_report` + `FinancialSnapshot` `cash_gap`, `cash_drop`, `inflow`, `outflow`, `cash`, `mobile`, `sales`, `expenses`, `receivables`, `repayments` + BusinessAdvisor + ConversationTools**. Donnée manquante explicite, pas zéro inventé.

### Sources réelles vérifiées

`app/services/transaction_service.py`, `confirmation_service`, `sale_service`, `sale_conversation_service`, `receivable_service`, `receivable_rules`, `financial_account_service`, `activity_aggregator`, `financial_snapshot_service`, `business_intelligence_service`, `business_advisor`, `assistant_insights`, `weekly_summary_service`, `transaction_extraction`, `app/models/finance`, `app/models/sales`, `app/schemas/transaction`, tests.

---

## Types opération supportés

`CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `CUSTOMER_REPAYMENT`, `PERSONAL_WITHDRAWAL`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`, `CASH_BALANCE_DECLARATION`, `MOBILE_MONEY_BALANCE_DECLARATION`. `MANUAL_TRANSACTION_TYPES`, `_CANCELLABLE_TYPES`, `_CORRECTABLE_TYPES`, `_CONFIRMED_CANCELLABLE_TYPES`.

**Cancellation `_CONFIRMED_CANCELLABLE_TYPES`** : `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`. **`OWNER_CONTRIBUTION` ajouté** + test. **`CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `CASH_BALANCE_DECLARATION`, `MOBILE_MONEY_BALANCE_DECLARATION`, sale / receivable linked** dédiés ou refusés.

**Correction `_CORRECTABLE_TYPES`** : `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION` ; pas `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, sale_id, related_receivable_id.

---

## Scénario 1 — vente payée intégralement espèces

- `CASH_SALE`, payment `CASH`, amount + `CASH_SALE`, account `cash`, `apply_operation_to_accounts`, `inflow`.
- `paid_in_full`, `amount_paid`, `amount_due=0`, `Sale.amount_due`, `CustomerReceivable` absent. `Sale`, `SaleLine`, `stock` si produit suivi. `sales_total`, `cash_sales`, `collected`, `inflow`, `revenue`.
- Tests `test_phase8_mvp_conversation`, `test_phase3_task8_sale_conversation`, `test_phase4_p0`, `test_ai_finalization_corpus`, `test_amount`, `test_conversational`.

## Scénario 2 — vente payée intégralement Mobile Money

- `MOBILE_MONEY_SALE`, `MOBILE_MONEY`, `mobile_money`, `flooz`, `tmoney`, `wave`, `momo`, `orange money`, `mix by yas`. `mobile`, `momo`, `money`, `flooz`, `tmoney`, `wave`, `orange money`.
- `cash` + `mobile_money` distinction, `paid_in_full`, `amount_paid`, `amount_due=0`, `sales`, `mobile`, `collected`, `inflow`, reversal.
- Frais Mobile Money **ne sont pas** automatiquement ajoutés ; condition D4.

## Scénario 3 — vente paiement partiel

- Conversation `SaleDraft` `amount_paid`, `paid_in_full=false`, `payment_received`, `total`, `paid`, `amount_due`, `customer_name`.
- **Reproduction corrigée** `test_partial_payment_on_les_X_keeps_total_paid_and_due`. Phrase exacte sans produit / montant total seul `On m'a donné 15 000 sur les 25 000.` -> clarification, aucune opération ; `J'ai vendu 1 sac de riz à 25 000. On m'a donné 15 000 sur les 25 000.` + paiement + client + confirmation processus.
- Exemple final : total `25 000`, `Payé` `15 000`, `Reste à payer` `10 000`, produit + `Koffi`, paiement `cash`, `CUSTOMER_REPAYMENT` si remboursement. **Ce test valide flux conversationnel synthétique, pas `On m'a donné` seul.**
- Conditions client requis si reste `amount_due`, payment method required, `payment_received`, `amount_paid`, `_CREDIT_SIGNAL`, `_SETTLEMENT_SIGNAL`, `_PAID_RE`, `_PLAIN_AMOUNT_RE`, `_NATURAL_AMOUNT_RE`, `_looks_like_correction_command`, `_receivable`.
- Paiement `On m'a donné` reconnu `_SIMULATED...` si provider le produit ; **backend recompute + validation**.

## Scénario 4 — vente à crédit + remboursement total

- `CREDIT_SALE`, `original_amount`, `outstanding_amount`, `Customer`, `related_receivable_id`, `receivable`, `CREDIT_SALE` `amount`, `paid`, `due`. `Sale.amount_due` non source truth `CustomerReceivable`.
- `CUSTOMER_REPAYMENT`, `related_receivable_id`, `outstanding_amount`, `status=settled`, `receivable.original_amount`, remboursement `inflow`, `repayments`, `repayments_received`, no double `sales`.
- Repayment `Koffi m'a remboursé 5000 cash`, `Koffi m'a remis...sur sa dette`, `m'a remis`, `m'a rendu`, `a payé sa dette`, `rembourse`, `remboursement`, `settled`, `reversal`.
- Tests P0-1 + P0-2 + `test_lot8_repayment_preview`, `test_phase4_p0_receivables`, `test_phase4_p0_reconciliation`, `test_ai_finalization_corpus`.

## Scénario 5 — vente à crédit + remboursement partiel + remboursements + clôture

- `CUSTOMER_REPAYMENT`, partial `outstanding`, `partially_paid`, `original_amount`, `outstanding_amount`, `settled`. Partial remboursement + repeat jusqu’à `settled`, `outstanding=0`, `repayments_total`, `repayments_count`, `cash`, `inflow`, `CREDIT_SALE`.
- `overdue`, `due_date`, `due_today`, `is_overdue`, `partial`, `partially_paid`, `settled_with_positive_outstanding`, `open_status_with_zero_outstanding`.
- Reversal remboursement : `CUSTOMER_REPAYMENT reversal`, `repayments_total`, `repayments_count`, `unlinked_repayment_count`, `outstanding`, `settled`, `partially_paid`, `reversal_of_id`. Reversal remboursement annulé pas unlinked faux.
- Conditions D5 + montant `repayment amount` + `receivable`.

## Scénario 6 — retour de marchandise

- Retour marchandise `_looks_like_merchant_refund`, `retour_vente`, `remboursement_sortant`, `EXPENSE`. Retour + remboursement client séparés ; retour `CASH_SALE` reversal + `EXPENSE` remboursement sortant + original reversal + returned stock si repo supporte, sinon clarification.
- `cancel_transaction` original sale reversal `-CASH_SALE`, `EXPENSE` retour + outflow `EXPENSE`, no invented return type.
- **Conclusion** : pas mécanisme `RETURN` dédié ; retour remboursé = reversal + `EXPENSE` et/ou reversal + remboursement selon flux. Partial return needs verification, no invent. Condition D1.

## Scénario 7 — dépense opérationnelle

- `EXPENSE`, `category`, `payment_method`, `occurred_at`, `description`, `source`. `_looks_like_expense`, `_detect_category`, `_CATEGORY_HINTS`, `EXPENSE`, `PERSONAL_WITHDRAWAL`, `SUPPLIER_PAYMENT`.
- `cash`, `mobile`, `outflow`, `expenses`, `operating`, `expense_total`, `cash`, `mobile`, `cash_gap`, reversal + correction.
- `J'ai payé`, `J'ai sorti`, `Payé`, `Dépense`, `Frais`, `Ajoute 2,5k`, `2,5k`, `30k`, `FCFA`, `F`, `XOF`. No payment clarification.

## Scénario 8 — frais Mobile Money

- `frais_mobile_money`, `mobile_money_fee`, `MOBILE_MONEY_FEE_CATEGORIES`, `is_mobile_money_fee`, `EXPENSE`. Frais extraction explicite. **Pas** inventer commission. D4.

## Scénario 9 — transfert espèces → Mobile Money

- `INTERNAL_TRANSFER`, `account`, `counter_account`, `source_account`, `destination_account`, `cash`, `momo`, `flooz`, `_detect_transfer_accounts`, `_looks_like_transfer`, `_detect_transfer_accounts`.
- `J'ai transféré 50 000 de la caisse vers Flooz`, `J'ai envoyé l'argent du cash vers le mobile money`, `J'ai transféré 5 000 de cash vers momo`. Source + destination explicite.
- Cash -X, MoMo +X ; no sales / expenses + no `inflow_total`/`outflow_total` phantom. Correction `_CORRECTABLE`, cancel + reversal. `transfer` clarification source/destination.

## Scénario 10 — remboursement de créance + source `CustomerReceivable`

`CUSTOMER_REPAYMENT` = client `repayment` not `OWNER_CONTRIBUTION`, not `CASH_SALE`, not `EXPENSE`. `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`, `EXPENSE`, `STOCK_PURCHASE`. No confusion.

## Scénario 11 — correction confirmée simple

Reproduction `test_phase6_transaction_correction`, `test_lot2`, PG concurrency + no-op + reason + tenant + linked sale rejection + transfer + correction balance + audit. `correct_transaction`, `TransactionCorrection`, `TransactionCorrectionRecord`. `before`, `after`, `reason`. **Original corrected** not silent.

## Scénario 12 — annulation confirmée + reversal

Reproduction `test_lot2`, `test_lot3`, `test_phase3`, `test_phase6`, `test_internal_validation`, PG concurrency + `_CANCELLABLE_TYPES`, `reversal`, `_transaction_label`. Reversal original + signs + balances + `reversal_of_id`, `idempotency`, `occurred_at`, `reason`. Original retained.

**`OWNER_CONTRIBUTION`** test `test_conversation_cancel_supports_owner_contribution_already_cancellable_by_backend`. `apport` label.

## Scénario 13 — opérations concurrentes + idempotence + replay

- `_lock_transaction_row`, `_lock_transaction_accounts`, `lock_instance`, `lock_accounts`, `conversation_serialized`. `_existing_reversal_for`, `uq_transaction_reversal_of`, `uq_transaction_business_idempotency`, `idempotency_key`, `source_message_id`, `external_message_id`.
- Confirmation `confirm_pending`, `_handle_awaiting_confirmation`, `_is_confirmation`, `_handle_repeat_last_operation`, `_REPEAT_RE`. Repeat confirmation doesn't create second. `test_repeated_confirmation_is_idempotent`, voice `test_voice_multi_turn_sale_draft_is_written_once`, PG `test_pg_financial_concurrency`, `test_phase14b`.
- `VOICE_TURN`, `claim`, `replay`, `in_progress`, `outcome_unknown`, `rejected`, `scoped_key`.

## Scénario 14 — paiement partiel + corrections + `_extract_amounts`

Conversation + transaction corrections + `_extract_correction_amount`, `_extract_amounts`, `_split_operations`, `apply_correction`, `_handle_correction`, sale correction.

## Scénario 15 — dates

`occurred_at`, `due_date`, `_detect_occurred_at`, `_has_explicit_date`, `shared_occurred_at`, `occurred_at` source. `hier`, `avant-hier`, `aujourd'hui`, `demain`, invalid, `5 décembre`, `4 décembre`, `5/12`, `4/12`, `occurred_at`, `due`. Condition D5. `DailyAccountClose`, reversal + clôture testés. `created_at`, `sale_date`, `_start_of_day`.

## Scénario 16 — isolation commerce + données manquantes

`business_id`, `customer_id`, `product_id`, `supplier_id`, `account_id`, `related_receivable_id`, `sale_id`, `source_message_id`, `correlation`. Tests `test_correction_isolated`, `test_phase16`, `test_business_context`, `test_p0`, `test_ai_finalization`, two commerces. No `Sale.amount_due` vs outstanding confusion. No invented category/payment/customer/provider/amount.

---

## Tests exécutés cette session

**Financial battery : 167 passed.** Commande : `cd backend && python -m pytest -o addopts='' -q app/tests/test_internal_validation_regressions.py app/tests/test_p0_1... app/tests/test_p0_2... ...`. Fichiers repo `test_*`. Aucun test supprimé.

**Conversation battery : 271 passed.** **Advisor : 103 passed.** **Full Finalization corpus + reliability + extraction included.** Full backend current : **1698 passed + 19 skipped**.

## Limites + conditions D1/D4/D5

- `D1` CA net / retour convention non tranchée.
- `D4` frais commission nomenclature non tranchée.
- `D5` dates + reversal + `occurred_at` + `due_date` + clôture semantic non tranchée.
- Flux retour dédié non inventé.
- Production + PostgreSQL réel + reconciliation pilote non testé.
- PR36 memory not merged.
- Backup separate.
