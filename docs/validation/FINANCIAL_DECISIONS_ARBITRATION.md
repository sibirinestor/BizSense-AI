# D1 / D4 / D5 — arbitrage humain requis

**Date :** 2026-12-09
**Branche :** `feat/prepilot-internal-validation`
**Statut :** `NOT ARBITRATED`. Aucune convention comptable, nomenclature ou sémantique de dates inventée. Aucun correctif produit n’est appliqué pour ces décisions.

Source détaillée existante : `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING.md`.

## Correction des inexactitudes détectées

### `correct_transaction` réellement implémentée

Sur une opération `CONFIRMED`, **correction simple confirmée** avec raison obligatoire :

- `amount`, `category`, `description` peuvent être modifiés.
- Montant / catégorie / description originaux ne sont pas protégés par reversal dans ce flux ; **ils sont modifiés explicitement**, avec `TransactionCorrection` `before_json` + `after_json`, `AuditLog`.
- `source_account.current_balance` / `destination` est ajusté du **delta**, pas remplacé arbitrairement.
- `TransactionCorrection` + `transaction_corrections`, type original conservé, `occurred_at` conservé.
- `type`, `account`, `counter_account`, `sale_id`, `related_receivable_id`, `reversal_of_id`, opération déjà annulée refusés.
- `_CORRECTABLE_TYPES`, `_CANCELLABLE_TYPES`, `_CONFIRMED_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, type dédié.
- `sale`, `receivable`, `sale_conversation`, `receivable_service`, clôtures séparés.

### `apply_correction` réellement implémentée

`apply_correction` s'applique à `PendingConfirmation`, pas opération `CONFIRMED`. Il modifie `amount`, `category`, `transaction_type`, `payment_method`, `customer_name`, `counterparty_name`, opération `operation_index` N ; type + paiement + catégorie + client + montant + date selon schémas. `operation_index`, `source_text`, `created_from=correction`, `confirmation_prompt`. Sans modification `ok=False`, brouillon intact.

### Annulation réellement implémentée

`cancel_transaction`, `TransactionCancellation`, `cancel_pending`, `_handle_cancellation_confirmation`, `_start_cancellation_confirmation`, `_CONFIRMED_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `_transaction_label`. Annulation **n'est pas** `correct_transaction`. `reversal`, `reversal_of_id`, `reversal.amount = original.amount`, `reversal.type=original.type`, `reversal.account_id`, `reversal.counter_account_id`, `reversal.category`, `reversal.payment_method`, `reversal.occurred_at=now`, `reversal.description="Annulation : [raison]"`, `reversal.idempotency_key="reversal:[id]"`, `uq_transaction_reversal_of`. Originale `CONFIRMED`, pas supprimée, pas `CANCELLED` ; effets inversés compte + ledger + `reversal` agrégats. `OWNER_CONTRIBUTION` ajouté aux cancellations conversationnelles car backend `_CANCELLABLE_TYPES` le supporte. Credit / repayment / sale linked / sale reversal flux dédiés.

---

# D1 — Chiffre d'affaires et retours

## Ce qui est prouvé

- `sales_total = cash_sales + mobile_money_sales + credit_sales`, reversal `-amount`, correction in place ne recrée pas vente ; `cancel_transaction` reversal `-sale`, séparé.
- `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, reversal, `CUSTOMER_REPAYMENT`, reversal remboursement, `EXPENSE`, `reversal`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`.
- `_looks_like_merchant_refund`, `retour_vente`, `remboursement_sortant`, `EXPENSE` retour marchandise. Retour remboursé nécessite preuve + périmètre ; aucun mécanisme retour séparé inventé.
- `_answer_day_summary`, `_answer_month_summary`, `build_daily_report`, `build_period_report`, `FinancialSnapshot`, BI + Advisor utilisent `aggregate_activity` ou corrections explicites. `reversal_of_prior_period`, reversal période + clôture testés partiellement.

## Options, recommandation non arbitrée

**A.** Séparer `sales_gross`, `sales_net`, `returns`, `refunds`, `sales_total` historique. Recommandation technique minimale, non décision D1.
**B.** Faire `sales_total=net`, ajouter `sales_gross`, `returns`.
**C.** Confondre CA + encaissement rejeté ; inutile.

**Questions humaines** : CA = brut / net / encaissé ? retour = reversal + expense ou flux dédié ? retour partiel ? retour marchandise remboursé ? reversal de vente + remboursement merchant double ? période reversal vs période originale ? quels KPI Advisor + pilote ?

## Déjà reproduit + corrigé hors D1

Ce n'est pas arbitrage métier : faux `CREDIT_SALE` créé par `J'ai acheté des marchandises à crédit pour 10 000` remplacé par clarification `ambiguous_credit_direction`. Pas de choix `credit_sale` vs achat `credit`. Pas de nouvelle règle D1.

---

# D4 — Dépenses, commissions Mobile Money, retours

## Ce qui est prouvé

- `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`. `INTERNAL_TRANSFER` exclu revenue / expense + no phantom `inflow` / `outflow`.
- `frais_mobile_money`, `mobile_money_fee`, `MOBILE_MONEY_FEE_CATEGORIES`, `is_mobile_money_fee`, catégories Flooz / TMoney / Wave / Orange Money etc si présentes. `expense_total`, `mobile_money_fee_total`, `operating`, `total_expenses`, `stock`, `supplier`, `sales`, `cash`, `mobile`.
- Categories `transport`, `loyer`, `electricite`, `eau`, `salaire`, `stock`, `marchandise`, `non catégorisé`, `retour_vente`, `remboursement_sortant`, `remboursement_client`, `approvisionnement`, `commission mobile money`.
- Reversal expense / stock / supplier / mobile fee annulé `-amount` dans aggregate + snapshot + BI + Advisor + assistant, exclusion catégorie nulle, double comptage interdit.
- `Frais mobile money`, `Frais mobile money 500 cash`, `Frais momo`, `frais_mobile_money`, `frais de retrait`, `frais de transfert`, `commission mobile money`, `commission momo`, `mobile_money` payment method.
- `apply_correction`, `_CATEGORY_HINTS`, `_detect_category`, `_validate`, type correction.

## Options non arbitrées

1. Frais Mobile Money en `EXPENSE` catégorisée `frais_mobile_money`.
2. `mobile_money_fee_total` + `expense_total` + `operating` + `total_expenses`.
3. Frais séparés + commission + payment hors opération.
4. Frais en `SUPPLIER_PAYMENT` / `INTERNAL_TRANSFER` + supplier.
5. Hors périmètre + `non mesuré`.

**Questions humaines** : nomenclature exacte ; inclusion dépense exploitation ou ligne séparée ; frais déduits du montant reçu vs débités ; commissions envoi / retrait / transfert / encaissement / vente / fournisseur ; `momo`, `flooz`, `tmoney`, `wave`, `orange money`, `mix by yas`, `om`, Flooz nom ; reversal commission + original + correction + `settled` ; SYSCOHADA.

---

# D5 — Dates, échéances, créances

## Ce qui est prouvé

- `occurred_at`, `created_at`, `updated_at`, `sale_date`, `receivable.created_at`, `due_date`, `reversal.occurred_at`, `reversal_of_prior_period`, `recorded_at` proposé option mais non implémenté.
- `_detect_occurred_at`, `_has_explicit_date`, `shared_occurred_at`, `_NUMERIC_DATE_RE`, `_MONTH_DATE_RE`, `_MONTHS`, `hier`, `avant-hier`, `aujourd'hui`, `demain`, `ajd`, `pr`, `_detect_occurred`.
- Date message entier `shared_occurred_at`, fragments avec date propre prioritaire. `_detect_occurred_at` **rejette `demain`**, invalid `32/13`, invalid `29/02`, invalid date + `_date_question`, future dates. Corrections n'altèrent pas `occurred_at`.
- `Africa/Lome`, `business_timezone`, `business_today`, `business_now`, `start_of_day`, `end_of_day`, `_start_of_day`, `_end_of_day`, `_period_bounds`, `_comparison_pair`, `_start_of_day`.
- `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `related_receivable_id`, `original_amount`, `outstanding_amount`, `due_date`, `settled`, `partially_paid`, `partial`, `open`, `due_today`, `overdue`, `is_overdue`, `without_due_date`, `repayments`, `repayments_after`, `receivable_history_inconsistent`, `settled_with_positive_outstanding`, `open_status_with_zero_outstanding`.
- `_receivables_summary` `as_utc`, SQLite naive + Postgres aware, `_as_utc`, due date. **Bug technique corrigé sans changer comparaison métier.**
- `test_reversal_of_prior_period`, `repayments_after`, `DailyAccountClose`, `FinancialSnapshot`, `close_date`, `period_start`, `period_end`, `closed_at`, `declared_at`, `occurred_at` reversal testés partiellement.
- `_start_cancellation_confirmation`, `_handle_cancellation_confirmation`, `_handle_correction`, `apply_correction`, reversal `occurred_at=now`, correction in place `occurred_at` inchangé.

## Options non arbitrées

- date d'effet vs date saisie vs paiement vs livraison.
- `occurred_at` + `recorded_at` + `due_date`.
- `due_date` explicite / inférée / absente.
- échéance `due < start_of_day`, `due <= now`, `due.date() == today`, business vs UTC date.
- `due_today`, `overdue`, `overdue_count`, `due_today_count`, `without_due_date`.
- remboursement partiel + `outstanding`, `settled`, `partial`, `partially_paid`.
- `due_date` antidatée / `occurred_at` antidatée / reversal antidatée.
- **Correction simple in place** vs `reversal + remplacement` pour `occurred_at`, date originale / correction / jour ; **reversal + remplacement reste option D5, pas `correct_transaction`.**
- Période close : reversal période courante + reconstitution `repayments_after`, comme projet, vs période originale.

**Condition** : exemples numériques + période + compte + source + date originale + reversal + clôture + test avant modification.

---

# Sources absentes

`BIZSENSE_FINANCIAL_CONSISTENCY_PLAN.md`, `BIZSENSE_FINANCIAL_DECISIONS.md`, `BIZSENSE_ADVISOR_AUDIT.md`, `SYSCOHADA_PHASE1_FINAL.md`, `SYSCOHADA`, conventions légales / comptables non trouvées. **Pas convention inventée.**
