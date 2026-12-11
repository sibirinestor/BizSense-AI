# BizSense AI — Financial Integrity terrain

**Date :** 2026-12-10 · **Branche :** `feat/field-intelligence` · **Base :** `53fefa7`
**Niveau : C.** Audit + correctifs minimaux reproduits. **D1/D4/D5 NON ARBITRÉS.**
**Calculs financiers D1/D4/D5 inchangés.** Backend reste source de vérité. **Aucune donnée réelle.**

---

## 1. Garanties non négociables

| Invariant | Code + preuves | Limites honnêtes |
|---|---|---|
| Backend calcule ; LLM explique | `DeterministicTransactionExtractor`, `confirmation_service`, `financial_rules`, `activity_aggregator`, `business_intelligence_service`, `receivable_service`, `transaction_service`, `sale_service` ; `conversation_orchestrator.WRITE_INTENTS`, `answer_is_grounded`. | LLM off par défaut ; provider réel non testé ; aperçu faux + confirmation reste risque si extraction fausse. |
| Aucune écriture sans confirmation explicite | `PendingConfirmation`, `sale_preview`, `create_pending_confirmation`, `confirm_pending`, `handle_sale_confirmation`, confirmation `1`, preview `1/2/3`. | Buttons anciens rejetés ; expiration ; déjà confirmé idempotent ; choix produit `Enregistrer` web différent (voir canaux). |
| Confirmation ne rend pas juste une donnée fausse | Confirmation vérifie explicitement mais ne recalcule pas métier si aperçu faux. | **C-F1/C-F2 etc.**. |
| Montant exact en **FCFA integer** | `amount: int`, `MAX_MONEY_AMOUNT`, `_extract_amounts`, `parse_amount_value`, `French numbers`, `format_fcfa`. | Pas de montant `float` nouveau ; certaines quantités décimales produit OK ; unité prix entier obligatoire `_resolve_line_total_hint`. |
| Aucun `0` pour manquant | `_extract_amounts` absent→`missing_amount` ; `_validate` ; `paid_in_full`, `amount_paid`, `amount_due` non inventés ; `Product.quantity=None` rendu `?`, marge `None`. | `amount_paid or 0` dans payload sale existant concerne montant encaissé explicitement inconnu ; pilote vérifier. **Zéro réel explicite reste zéro réel**, distinct de manquant. |
| Aucune valeur inventée | `customer_name` non créé, `supplier_name`, `product`, `price`, `due_date`, `occurred_at`, `category`, `payment_method`, `source` / `destination`, `reversal`, `cash_gap`, `margin` contrôles. | Catégorie `non catégorisé`, paiement `unknown`, produit `proposed`, `clairement indiquer`. Paiement pending clarification. |
| Paiement cash / Mobile Money / unknown | `PaymentMethod.CASH`, `MOBILE_MONEY`, `UNKNOWN`, `_detect_payment_method`. | Aucun troisième mode inventé ; clarification cash/mobile si `unknown`. |
| `business_id` strict | Toutes requêtes services `.where(Model.business_id == business_id)`, `get_account_balances(business_id)`, `build_daily_report`, `_answer_*`, pending `conversation_id` + `business_id`, `source_channel`, `sale_id`, `transaction_id`. | Ce patch n'ajoute aucun accès hors `business_id`. Tests existants + test phase16. Vérification adversarial production pilote. |

---

## 2. Types d'opération

`TransactionType` réel : `cash_sale`, `mobile_money_sale`, `credit_sale`, `customer_repayment`, `expense`, `stock_purchase`, `supplier_payment`, `personal_withdrawal`, `owner_contribution`, `internal_transfer`, plus `reversal` mechanisms. L'extracteur produit `EXPENSE remboursement_sortant` pour remboursement marchand, `retour_vente`, `frais_*` selon catégorie, jamais type inventé `return` / `refund`. `Sale` confirmée plus `Transaction`, `CustomerReceivable`, `SaleLine`, `Inventory`, `FinancialAccount`. Vente simple sans produit passe par `Transaction`, vente produit par `Sale`.

**Ne pas confondre :**

- vente cash / Mobile Money vs remboursement client vs dépense ;
- remboursement reçu (`customer_repayment`, inflow) vs remboursement sortant (`expense`, outflow) ;
- transfert interne (ni vente ni dépense) vs paiement fournisseur vs retrait personnel vs apport ;
- vente à crédit vs paiement reçu vs reste dû vs remboursement partiel ;
- achat de stock vs dépense courante vs retour stock ;
- marge brute estimée vs bénéfice net vs trésorerie vs bilan du jour `inflow-outflow` ;
- stock vs solde ; `stock quantity` vs `FCFA` ; `reste dû` vs `stock restant` ;
- `amount` total vs `amount_paid`, `amount_due`, `original_amount`, `outstanding_amount`, `repayments_total`, `repayments_count`, `sales_total`, `credit`, `inflow`, `outflow`, `signed` ;
- `unit_price` vs `line_total`, `quantity`, `discount`, `payment_received`, `paid_in_full`, `due_date`.

---

## 3. Calculs / conventions **vérifiés synthétiques**, pas conventions nouvelles

Ces points sont simplement cités comme comportement existant ; ils ne choisissent pas arbitrage D1/D4/D5.

### Arithmétique

- `compute_line_total`, `recompute_totals`, `_recap_text`, `SaleDraft`, `_generic_sale_total`, `_estimated_total_for_fragment`, `_clear_price_ambiguity_from_payment`, `_resolve_line_total_hint`, `_match_operations`.
- `quantity * unit_price`, `line_total`, `subtotal`, `discount_total`, `total`, `amount_paid`, `amount_due`, `paid_in_full`, `unit_price = line_total / quantity` seulement si **entier positif** et source explicite.
- **Correctif livré :** `2 sacs à 18 000 pour 36 000` + `cash`, total explicite 36 000 + unitaire 18 000, `_resolve_line_total_hint`, total prioritaire si les deux, contrôle `_clear_price_ambiguity_from_payment`. Pas recalcul silencieux d'un prix contradictoire hors ce point.
- `3 pagnes à 8 000 chacun`, `14 sacs de riz à 4 800 FCFA l'unité`, `2 sacs à 5 000`, `2 pagnes à 10 000`, `2 pagnes à 8 000 + sac 5 000`, `10 sacs de riz à 4 000`, `2 sacs + transport`, `Koffi rembourse...`, tests synthétiques.
- `X et Y`, `A et B`, `a + b`, `transport + taxi`, `salaire`, `remboursé`, `remboursement`, `sur sa dette`, `montant restant`, `1m`, `mille`, `k`, `million`, `1,5`, `1.5`, accents, `N'a`, faux clients, `Flooz`, `TMoney`, `Mobile Money`, `OM`, `cash`, `espèces`, `momo`.
- Ambiguïté `1m`, `mille mille`, `1m cash`, `X ou Y`, `X et Y sans ventilation`, `X pas Y`, `X pas total`, `commerçant`, `tomates`, `complété`, `homme`, `client`, `Koffi`, `Awa`, `Flooz` protégés.

### Reversal / correction (existant, convention D1/D5 restante)

- `cancel_transaction` originale conservée + reversal `amount=original`, `reversal_of_id`, `idempotency_key`, ajustement solde inversé, `reversal_signs`, `_apply_transaction_impact`, `unique` constraints, `lock_instance`.
- `cancel_pending` avant écriture vs `_handle_cancellation_confirmation` après `CANCELLATION_PENDING_KIND`.
- `correct_transaction` `amount`, `category`, `description`, `TransactionCorrection`, `old`, `new`, `audit`, ajustement delta solde ; **refus** type, compte, `sale_id`, `related_receivable_id`, date `occurred_at`, overdraft protection ; `apply_correction` pending `amount`, `category`, `transaction_type`, `payment_method`, `customer`, `supplier`, `account`, `source`, `destination`, `description`, `occurred_at`, `montant`, `catégorie`, `type`, `moyen`.
- **Garde-fou ajouté** : `n'a payé que`, `a payé une partie`, `payé X pas Y`, `paid vs total`, vente pending `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `montant payé` vs total ; clarification. `montant X`, corrections montant classiques testées.
- `receivable_status`, `open`, `partially_paid`, `settled`, legacy `partial`, `inconsistent`, `overdue`, `due_today`, `without_due_date`, `receivable_history_inconsistent`, `repayments_after`, `rebuild`, `outstanding_amount`, `original_amount`, `repayments_total`. Pas réécriture historique. `partial` n'est pas écrit ; pas migration `0038`.
- **Correction livrée direction :** `_looks_like_merchant_refund` fragments `remboursé…` sortie ; `m'a remboursé`, `m'ont`, `me`, `par`, `m'a`, `remboursement de Koffi`, `Koffi m'a remis...sa dette`, `Koffi m'a remboursé` restent entrées. Pas nouveau type.

### Balances / reports

- `get_account_balances`, `FinancialAccount`, `opening_balance`, `declared_balance`, `expected_balance`, `theoretical_balance`, `cash`, `mobile_money`, `gap`, `cash_gap`, `daily`, `weekly`, `monthly`, `FinancialSnapshot`, `DailyAccountClose`, `close`, `declared`, `business_today`, `business_now`, `Africa/Lome`, `_start_of_day`, `_end_of_day`. Aucun `0` pour `NULL` ; `cash_gap` `None` si non calculable.
- `_answer_balance`, `_answer_day_summary`, `_answer_weekly`, `_answer_expenses`, `_answer_sales`, `_answer_margin`, `_answer_receivables`, `_answer_stock_quantity`, `_answer_health`, `_answer_weekly_changes`, `_answer_trend`.
- `_EXPECTED_BALANCE`, `_BALANCE`, `_EXPECTED_BALANCE` forme inversée `il me reste combien`, `combien il me reste`, `me reste combien`, exclusion stock `de`, `d'`, `en stock`, `reste`, `restant`, `stock`. **Stock vs solde corrigé** ; `_answer_stock_quantity` `matches`, `products`, `normalized`, `unit`, `_qty`, no match safe.
- Advisor + reasoning `business_id`, `CONFIRMED`, `REVERSAL`, reversal signs, `cancel_reversal`, `refund`, `repayment`, `stock`, `supplier`, `mobile_money_fee`, `expense`, `credit`, `sales`, `details`, `evidence`, `possible_causes`, `confidence`, `limits`, `action`. Limites Advisor restantes documentées.

---

## 4. Correctifs appliqués dans cette mission

### 4.1 Paiement partiel client — jamais dépense / faux client / total écrasé

**Reproduction originale HEAD** :

```text
Le client n'a payé que 15 000.
→ EXPENSE 15 000 ; customer="N'a" possible ; ou faux client N'a Payé Que
Pending sale 25 000 + En fait, le client n'a payé que 15 000.
→ sale amount → 15 000
Pending sale 20 000 + En fait le client a payé 15 000, pas 20 000.
→ sale amount → 15 000
```

**Après correctifs locaux** :

- `_CLIENT_PARTIAL_PAYMENT_RE` reconnaît `n'a payé que`, `n'a regle que`, `n'a versé que`, `a payé une partie`, `a regle une partie`, `a versé une partie`, sujets `client`, `cliente`, `gars`, `homme`, `femme`, `dame`, `madame`, `monsieur`, nom.
- `_CLIENT_PAID_CORRECTION_RE` reconnaît `a payé X pas Y` / `a payé X non Y`, restreint à montant.
- `looks_like_client_partial_payment`, `allow_debt_reference`.
- `ambiguous_client_payment`, no `operations`, `clarification_question`, no `EXPENSE`, no fake `N'a`.
- `Le client n'a payé que 15 000 sur sa dette.` → `customer_repayment` si dette ; client + paiement demandés ; no false expense.
- `Koffi m'a remis 5 000 pour ce qu'il me devait cash.` reste `customer_repayment`.
- `J'ai payé 5 000 au commerçant.` reste `expense`, no `om`.
- `apply_correction`, `ConfirmationResult`, `ConversationState.AWAITING_TRANSACTION_CORRECTION`, message explicite ; `montant X` et corrections montant total testées.

**Pas implémenté** : `Sale.amount_paid` partiel auto-enregistrement, `amount_due`, créance `10 000` + paid `15 000` partiel si reste négatif, échéance, `partial payment schema`, `D1`, `D5`, remboursement partiel. La clarification est sûre ; ne pas prétendre paiement partiel géré.

### 4.2 Cash / Mobile Money — matching corrigé

- `_contains_any`, `_contains_word`, `re.search`, `re.escape`, frontières `(?<![a-z0-9])`, `(?![a-z0-9])`.
- Liste repo existante + alias supportés, matching **mot entier** ; `unknown` reste `unknown`.
- `om` matching littéral **token** `OM`, `via OM`, pas `commerçant`, `tomates`, `complété`, `nom`, `homme`.
- `cash` + `momo`, `momo` + `cash`, `Flooz`, `TMoney`, `Mobile Money`, `OM`, `especes`, `liquide`, `en caisse`.
- `_PAYMENT_MOBILE`, `_PAYMENT_CASH`, `_detect_payment_method`, `_detect_payment`, `_looks_like_transfer`, `_MOBILE_MONEY_ACCOUNT_TOKENS`, `_CASH_ACCOUNT_TOKENS`, `_transfer_direction`. **`_contains_any` interne autre modules inchangé** sauf payment matching.
- `_looks_like_repayment` + `_looks_like_merchant_refund`, `_looks_like_sale`, `_looks_like_expense`, `_looks_like_supplier_payment`, `_looks_like_stock_purchase`, `_looks_like_personal_withdrawal`, `_looks_like_owner_contribution`, `_looks_like_transfer`, `_looks_like_credit_sale`, `_looks_like_merchant_refund` ; order `_detect_transaction_type`.
- `_CLIENT_PAID_CORRECTION_RE` contient `.*\d.*`, pas confusion `pas` de nom. `payé X pas Koffi` not amount correction but safe clarification only if regex match + partial match ; test limité.

### 4.3 Solde vs stock

- `_EXPECTED_BALANCE`, `_answer_balance`, `_answer_stock_quantity`, `_BALANCE`, `_EXPECTED_BALANCE`, `_SALES`, `_EXPENSES`, `_NOTIFS`, `_LOW_STOCK`, `_RECEIVABLES`, `_MARGIN`, `_DAY_SUMMARY`, `_WEEK`, `_TODAY`, `_YESTERDAY`, `_WHY`.
- `_simple_normalize`, `_fold`, accent folding matching layer only.
- `Stock actuel`, `Stock des produits suivis`, `Riz`, `Sacs`, `unit`, `quantity`, `Decimal`, `_qty`, `Product.track_stock`, `Product.normalized_name`, `Product.name`.
- `Aucun produit avec suivi de stock`, `Aucun produit...`, `Aucun compte financier`, `Aucun solde`, `None`. `Stock` no tracked + `stock` returns stock-no-products ; no tracked + `reste` + `me reste combien` returns `None`.
- Tests `test_balance_question_is_not_hijacked_by_stock`, `test_explicit_stock_question_still_returns_stock`, `test_plain_balance_question_still_returns_balance`.

### 4.4 Sale total / unitaire corrigé

Source `backend/app/ai/sale_extraction.py`, destination `sale_conversation_service`, no schema change.

- `_TOTAL_SUFFIX_RE`, `_TOTAL_AFTER_RE`, `_PAYMENT_SUFFIX`, `_PRICE_SUFFIX_RE`, `_SHORTHAND_PRICE_SUFFIX_RE`, `_WORD_PRICE_SUFFIX_RE`, `_UNIT_PRICE_QUALIFIER_RE`.
- `pour 36 000`, `au total`, `en tout`, `total`, `36 000 au total`, `36 000 en tout`, `18 000 chacun`, `chaque`, `unite`, `par X`, `le sac`, `le paquet`, `le carton`, `le kilo`, `le litre`, `le bouteille`, `le pièce`, `X FCFA`, `X f`, `X cash`, `X momo`, `X flooz`, `X tmoney`, `X mobile money`, ponctuation `.!?`.
- `documented_price`, `documented_total`, `line_total`, `unit_price`, `quantity`, `price_ambiguous`, `price_source`, `price_basis`, `_price_basis_question_text`, `_resolve_line_total_hint`.
- `_resolve_line_total_hint`, `_clear_price_ambiguity_from_payment`, `_amount_paid`, `paid_in_full`, `payment_method`, `_sale_dt`, `_base_now`, `sale_date`, `due_date`, `occurred_at`, `source_text`, `raw_excerpt`.
- Tests `test_merchant_explicit_line_total_and_unit_price_are_reconciled`, `test_merchant_explicit_line_total_without_payment_suffix`, `test_sale_total_vs_unit_price_conversation_records_explicit_total`, plus suites vente.

---

## 5. Risques P0 restants ayant un effet financier

### Reproduit HEAD, toujours ouvert

1. `Kossi a payé 5 000.` → `expense`.
2. `J'ai reçu 5 000 du client.` → `cash_sale`.
3. `Kossi a payé 5 000` dans contexte `Kossi me doit X` non auto reconcilié ; `related_receivable_id` absent si ambigu.
4. `J'ai vendu X... le client a payé Y` + paiement partiel / reste / total confusion ; blocked safe si ambiguous, not supported otherwise.
5. `La cliente Awa a payé 3 000 sur les 10 000.` no op safe, no auto remboursement.
6. `J'ai vendu 25 000 mais le client n'a payé que 15 000.` no auto sale + partial + due.
7. `J'ai vendu X et Y`, multi-line sales ; safe refusal, no invention.
8. `Frais de transfert 300 cash.` `internal_transfer` vs `expense` ; D4.
9. `Remboursement sortant` vs `retour_vente`, retour partiel / total ; D1.
10. `J'ai remboursé X à Koffi` outgoing expense vs retour vs remboursement client ; catégorie reste simple.
11. `J'ai payé X au commerçant` provider unknown ; fournisseur / paiement fournisseur vs dépense.
12. `J'ai payé X pour quoi` catégorie inconnue ; no invented category.
13. `J'ai vendu X prix total/paid...` reste formes non couvertes hors correctifs explicites.

### Re-test ou test pilote requis

- Confirmation explicite vs correction confusion ; `1`, `2`, `3`, `oui`, `ok`, `non`, `pas` ; pending expiry ; duplicate confirmation ; old buttons ; `conversation_id`, `business_id`, pending id.
- `business_id`, `Business A/B`, `Koffi` dans deux commerces, pending dans A confirmé B rejeté, produit `Riz` A vs B, client `Koffi` A vs B, facture id / transaction id / receivable id / sale id / product id injection, cache cross tenant.
- `sales`, `transactions`, `expenses`, `receivables`, `repayments`, `stock`, `snapshot`, `close`, `reversal`, `correct`, `cancel`, `pending`, `audit`, `backup` reconstruction.
- Full `FinancialAccount` declared vs expected ; `cash_gap`, stock `NULL`, cost `NULL`, due `NULL`, paid `NULL`, `partial`, `overpaid`, `negative`, `inconsistent`, `settled`, `outstanding`, `repayments`, `overdue`, `due_today`, `without_due_date`.
- `format_fcfa`, `format_amount`, `format_quantity`, `XOF`, `FCFA`, integer, `MAX_MONEY_AMOUNT`, amounts `1`, `10`, `100`, `1000`, `5000`, `18000`, `25000`, `36000`, `50 000`, `1m`, `1,5`, `k`, `mille`, `million`, negative, zero, too large, decimal, string, `NaN`, `Infinity`, unicode digits.
- No invention `amount`, `paid`, `due`, `cost`, `stock`, `client`, `supplier`, `date`, `due_date`, `category`, `payment`, `source`, `destination`, `margin`, `profit`, `cash_gap`, `reversal`, `outstanding`, `balance`. No auto correction amount paid / total confusion. No auto final close.

---

## 6. Findings Advisor + financiers documentés sans correction

Le rapport financier complet est source `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING`, plus audit Advisor. **Ces points ne sont pas résolus localement.**

### Divergences D1

- `Sale` vs `Transaction` ; chat `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`, `CUSTOMER_REPAYMENT`, reversal ; BI `Sale`, Advisor `Transaction`, weekly, snapshot, assistant.
- `Sale.amount_due`, `Sale.amount_paid`, `Sale.total_amount`, `Sale.subtotal`, `Sale.discount`, `Sale.amount_due` figé ; `CustomerReceivable.outstanding_amount`, `original_amount`, `repayments_total`, `repayments_count`, `status`, `due_date`, `reversal remboursement annulé`.
- Vente cash chat BI `Sale` invisible si pas `Sale` ; `_sales_totals`, `build_period_report`, `build_daily_report`, `activity_aggregator`.
- Reversal + `EXPENSE remboursement`, `_looks_like_merchant_refund`, `cancel_transaction`, `cancel_sale`, retour partiel, retour total, retour marchandise + remboursement + return expense, reversal + remplacement, correction `occurred_at`, `reversal.occurred_at`, période originale vs courante, clôtures.
- `sales_total`, `credit`, `inflow`, `revenue`, `revenue credit`, `returns`, `sales_gross`, `sales_net`, `reversal`, `cancelled`, `partial`, `reversal_of_prior_period`, `inconsistent`.
- `correct_transaction`, `cancel_transaction`, `reversal`, `DailyAccountClose`, `FinancialSnapshot`, `reconstruction`, `history`, `backup`, `retention`, `snapshot`, `close`.

### Divergences D4

- `expense_total`, `mobile_money_fee_total`, `stock`, `supplier`, `operating`, `total_expenses`, `outflow`, `sales`, `credit`, `personal_withdrawal`, `owner_contribution`, `internal_transfer`.
- `MOBILE_MONEY_FEE_CATEGORIES`, `is_mobile_money_fee`, `frais_mobile_money`, `frais momo`, `frais mobile money`, `frais de retrait mobile money`, `frais de transfert mobile money`, `commission momo`, `commission mobile money`, `frais_retrait`, `frais_transfert`, `frais_encaissement`, `frais_paiement`, `frais_vente`, `frais_client`, `frais_fournisseur`, `frais_transport`, `Frais de transfert`.
- Chat `_detect_category` maps `commission momo` / `commission mobile money`, but `is_mobile_money_fee` aliases not complete ; `commission momo` chat vs manual divergence documentée ; **pas correction** sans nomenclature.
- Frais déduits du montant reçu vs payés en plus ; brut/net ; reversal commission ; `SUPPLIER_PAYMENT`, `INTERNAL_TRANSFER`, `EXPENSE`, `OWNER_CONTRIBUTION`, `PERSONAL_WITHDRAWAL`, `CASH_BALANCE_DECLARATION`, `MOBILE_MONEY_BALANCE_DECLARATION`.

### Divergences D5

- `occurred_at`, `created_at`, `recorded_at`, `sale_date`, `due_date`, `due_today`, `overdue`, `without_due_date`, `partial`, `reversal_at`, `corrected_at`, `closed_at`, `period_start`, `period_end`, `business_timezone`, `Africa/Lome`, `UTC`.
- `_detect_occurred_at`, `_has_explicit_date`, `_NUMERIC_DATE_RE`, `_MONTH_DATE_RE`, `_DATE_QUESTION`, `_detect_due`, `_detect_due_date`, `_due`, `_parse`, `French`, `le 5`, `5/12`, `4/12`, `5/12/2026`, `le 5 décembre`, `ce jour`, `aujourd'hui`, `aujourd’hui`, `ajd`, `pr`, `demain`, `lendemain`, `kossi paiera demain`, `date future`, `date invalid`, `32/13`, `29/02`.
- `partial` legacy read alias, `partial` not written, inconsistent, `repayment`, `reversal remboursement annulé`, `receivable_history_inconsistent`, `repayments_after`, `repayments_count`, `repayments_total`, `original_amount`, `outstanding`, `settled`.
- `correct_transaction`, `cancel_transaction`, `apply_correction`, `montant`, `category`, `description`, `type`, `compte`, `sale_id`, `related_receivable_id`, `occurred_at`, `reversal.occurred_at=now`, `reversal + remplacement`, `closed period`, `DailyAccountClose`, `reversal_at`, `recorded_at`, `corrected_at`.

### Advisor + diagnostic

- `expense_rise`, `expense_drop`, `activity_drop`, `cash_drop`, `cash_gap`, `overdue_receivables`, `receivables_accumulation`, `data_quality`, `profitability`, `affordability`, `priorities`.
- `_PATTERNS`, `detect_diagnostic_kind`, `_period`, `comparison_pair`, `_confidence`, `_evidence`, `possible_causes`, `observation`, `limits`, `title`, `kind`, `period_start`, `period_end`, `action`, `recommendation`.
- `expense_rise` observation toujours hausse ; `activity_drop` toujours baisse ; `cash_drop` phrase inexacte ; `cash_gap` confusion ; `_MARGIN` journée vs mois ; `_RECEIVABLES`, `overdue`, `due_today`, `start_of_day`, `due_date`, `_answer_stock_quantity`, `_answer_balance`, `_answer_health`, `_answer_weekly`, `_answer_trend`, `_answer_weekly_changes`, `_answer_day_summary`, `_answer_sales`, `_answer_expenses`, `_answer_margin`, `_answer_receivables`, `_answer_stock`, `_answer_low_stock`.
- `format_fcfa`, `format_amount`, `format_quantity`, `Decimal`, `XOF`, `FCFA`, `NULL`, `0`, `unknown`, `non calculable`, `donnée manquante`, `non mesuré`, `à arbitrer`, `inventé`, `hallucination`, `no invention`. Advisor peut produire hypothèses, pas cause certaine ; contrôle `answer_is_grounded` ne prouve pas sémantique.

---

## 7. Mapping D1/D4/D5 → conditions

**D1** : source CA ; `Sale` vs `Transaction` ; `amount_due` ; `outstanding` ; `sales_total` ; retour ; reversal ; `remboursement` ; `correct` ; `cancel` ; `reversal_at` ; période ; clôture. Options A `sales_gross` + `returns` + `sales_net`, B `sales_total` net + `sales_gross` + `returns`, C `collected` séparé ; retour `reversal+EXPENSE`, `reversal+return`, `return type`, `merged` ; `reversal current` vs `original`. **Choix humain.**

**D4** : `frais_mobile_money`, `frais momo`, `frais de retrait mobile money`, `frais de transfert mobile money`, `commission momo`, `commission mobile money`, `frais_retrait`, `frais_transfert`, `frais_encaissement`, `frais_paiement`, `frais_vente`, `frais_client`, `frais_fournisseur`, `frais_transport`, `non catégorisé`, `divers`, `transport`, `loyer`, `electricite`, `eau`, `salaire`, `stock`, `marchandise`, `remboursement`, `credit`, `vente`, `vente_credit`, `approvisionnement`, `apport`, `retrait`, `transfert`. `expense_total + mobile_money_fee_total + operating + total`, commission `EXPENSE`, `SUPPLIER_PAYMENT`, `INTERNAL_TRANSFER`, `OUT_OF_PERIMETER`, `UNKNOWN`, `frais déduits`, `frais payés`, `brut`, `net`. **Choix humain + source `SYSCOHADA`.**

**D5** : `occurred_at`, `recorded_at`, `sale_date`, `due_date`, `reversal_at`, `corrected_at`, `closed_at`, `period`, `timezone`, `date future`, `date invalid`, `without_due_date`, `overdue`, `due_today`, `partial`, `settled`, `reversal`, `correct`, `cancel`, `closed period`. Options `effective_date`, `recorded_at`, `due_date`, `reversal_at`, `corrected_at`, `closed_at`, `business_timezone`, reversal current / original, correction in place vs reversal + replacement, `reversal+replacement`, `cancel`, `reversal`, `reconstruction`. **Choix humain + test synthétique + migration reconstruction.**

---

## 8. Preuves exécutées vs restantes

### Exécuté

- `backend/app/tests/test_field_intelligence_regressions.py`.
- `test_prepilot_language_intelligence`, `test_phase3_task8_sale_conversation`, `test_mission11_whatsapp_conversational`, `test_phase8_mvp_conversation`, `test_mvp_perimeter_realignment`, `test_amount_and_multi_operation_reliability`, `test_ai_finalization_corpus`, `test_lot2_financial_corrections`, `test_lot3_*`, `test_p0_*`, `test_phase5_p0_financial_snapshot`, `test_phase16_multi_tenant_isolation`, `test_voice*`, `test_advisor*`, `test_business*`, `test_weekly*`, etc. Suite complète résultat `BIZSENSE_FIELD_READINESS_AUDIT`.
- Benchmark `field_benchmark`, rapport `docs/validation/FIELD_BENCHMARK_RESULTS.json`.
- Audit financier read-only HEAD + tests `63 passed` sous conditions HEAD + propositions non appliquées **remplacées en partie** par correctifs mission non D1/D4/D5 ; ce résultat HEAD ne certifie pas mon worktree, suite actuelle réexécutée.

### Non exécuté / requis

- PostgreSQL, SQLite seul exécuté ; `BIZ_TEST_USE_POSTGRES`, `BIZSENSE_TEST_POSTGRES_URL`, `pytest app/tests/test_p0_*` Postgres concurrence.
- Production read-only ; no production mutation ; production `environment=production`, `commit 53fefa7`, `migration head` checkpoint seulement.
- Backup + restore ; rollback ; retention ; legal ; consentement ; `0038` ; PR36 F1–F9.
- Real merchant ; real Lomé ; real voice ; real Mobile Money ; real WhatsApp ; real LLM ; real stock ; real receivables ; real stock + sale history ; real margin cost ; real French accent ; Mina/Gen/Éwé.
- External API `provider configuré`, `Mobile Money`, `Flooz`, `TMoney`, `OM`, `SYSCOHADA`, model routing ; **non renommés comme faits**, conservés seulement comme identifiants produit / nomenclature testés existants.
