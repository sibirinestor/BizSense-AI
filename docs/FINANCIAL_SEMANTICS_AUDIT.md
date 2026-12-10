# Financial Semantics V2 — Audit

**Date :** 2026-12-10  
**Branche isolée :** `feat/financial-semantics-v2`  
**Worktree :** `/home/nestor/Documents/Bizsense ai/tmp/worktrees/intelligence-audit`  
**Base :** `53fefa7` + correctifs Field Intelligence déjà présents, non commités, préservés.  
**Audit avant modification :** dépôt, branches, worktrees, diffs, `PENDING`, `CONFIRM`, `CREATE`, `UPDATE`, `CANCEL`, `CORRECT`, `REVERSAL`, documents `BIZSENSE_FIELD_*`, Field benchmark `106`, `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING.md`, `docs/validation/FINANCIAL_DECISIONS_ARBITRATION.md`, `docs/validation/FINANCIAL_E2E_VALIDATION.md`, `docs/FINANCIAL_RULES.md`.  
**Verdict Field conservé : C.** **Verdict V2 : `NEEDS HUMAN DECISIONS`.**  
**Closed-pilot readiness remains blocked.**  
**Aucun paiement, écriture, contact, donnée réelle, production, migration, push, merge, déploiement, secret.**  
**D1 arbitration received; D4 / D5 NON ARBITRÉS.** **PR36 NON MERGE.** **Model routing inchangé.** Backend source de vérité. **Aucune nouvelle convention inventée.** **Aucune écriture sans confirmation.**

---

## 1. Méthode de preuve

| Statut | Signification |
|---|---|
| `CORRIGÉ` | reproduction avant + correctif minimal + test + régression. |
| `DÉJÀ SUPPORTÉ` | code + test exécuté, pas nouvelle implémentation. |
| `BLOQUÉ D1` | convention chiffre d'affaires / retours / reversal / reste dû / remboursement insuffisante. |
| `BLOQUÉ D4` | convention dépenses / frais Mobile Money / commission / retour insuffisante. |
| `BLOQUÉ D5` | convention dates / échéance / période / correction insuffisante. |
| `LIMITATION` | message rejeté ou clarification, pas invention. |
| `NON TESTÉ` | aucune preuve exécutée. |
| `NON ÉVALUABLE` | runner ne teste pas ce point ; autre test ou décision requise. |
| `INCONNU` | dépend données réelles / PostgreSQL / canal / terrain. |

**Verification discipline** : test original symptom, test safety property, test no invented value, test no unconfirmed write, test no double count, test `business_id`, test correction, test cancellation, test reversal, test unknown. Pas renommer test pour faire passer. Pas convention test-only. Pas modifier test sans raison documentée ; ici calibration de scénarios erronés + tests produit supplémentaires, aucun test Field retiré. 

---

## 2. Architecture réelle

### Backend

- `FastAPI`, SQLAlchemy, `PostgreSQL / Neon`, `SQLite` tests, `React / Vite`, `WhatsApp`, `Web`, `voice`.
- `app.services.transaction_extraction.DeterministicTransactionExtractor`, `app.ai.sale_extraction.SimulatedSaleExtractionProvider`, LLM providers optionnels **non appelés**.
- `message_processor`, `conversation_orchestrator`, `conversation_planner`, `answer_composer`, `sale_conversation_service`, `confirmation_service`, `sale_service`, `transaction_service`, `receivable_service`, `receivable_rules`, `financial_rules`, `accounting`, `financial_snapshot_service`, `business_intelligence_service`, `weekly_summary_service`, `business_advisor`, `business_reasoning_service`, `assistant_insights`, `financial_calendar`, `format`, `money`, `decimal`, `FCFA / XOF`.
- `Transaction`, `Sale`, `SaleLine`, `Customer`, `CustomerReceivable`, `FinancialAccount`, `PendingConfirmation`, `TransactionCorrection`, `TransactionCorrectionRecord`, `AuditLog`, `Stock`, `Product`, `Business`, `User`, `Conversation`, `Message`, `Reversal`, `Correction`. `occurred_at`, `recorded_at`, `sale_date`, `due_date`, `reversal_at`, `corrected_at`, `closed_at`, `business_id`, `sale_id`, `transaction_id`, `receivable_id`, `customer_id`, `product_id`, `account_id`, `source_account`, `destination_account`, `counter_account`, `idempotency_key`, `reversal_of_id`, `source_message_id`, `source_channel`.
- `TransactionType` réel : `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`. Reversal n'est pas type séparé : `Transaction.reversal_of_id`, `reversal` inverse. Pas `RETURN`, `REFUND`, `MOBILE_MONEY_DEPOSIT`, `MOBILE_MONEY_WITHDRAWAL`, `PARTIAL_PAYMENT`, `SALE_RETURN`, `PAYABLE`, `CLIENT_PAID`, `CLIENT_DUE` nouveaux.
- `PaymentMethod` `CASH`, `MOBILE_MONEY`, `UNKNOWN`. `Flooz`, `TMoney`, `Orange`, `Mix`, `Wave`, `OM`, `momo`, `cash`, `espèces`, `FCFA`, `XOF`, `Mobile Money`. `UNKNOWN` ne vaut pas `CASH`. `0` explicite distinct de manquant. `amount`, `total`, `paid`, `due`, `reste`, `unit_price`, `line_total`, `quantity`, `discount`, `margin`, `profit`, `revenue`, `expense`, `stock`, `balance`. 
- `amount` **integer FCFA / XOF**, jamais flottant monétaire ; `Decimal` quantités ; `MAX_MONEY_AMOUNT`. Pas invented amount ; pas `NaN`, `Infinity`, `NULL→0`, `NULL→cash`, `NULL→customer`, `NULL→due`, `NULL→paid`, `NULL→stock`, `NULL→occurred`, `NULL→due_date`. Montant absent→clarification ; invalide→rejet ; inconnu→`UNKNOWN`. 

### Confirmation

- **Pending confirmation** avant toute écriture. `create_pending_confirmation`, `create_sale_pending_confirmation`, `sale_preview`, `transaction_preview`, `PendingConfirmationPayload`, `SaleDraftPayload`, `SaleDraftLine`, `SaleQuestion`, `PendingConfirmationStatus`. 
- Preview `1`, `2`, `3` ; `Sale` `1/oui/ok/valide`, `2`, `3`. Preview `Payé`, `Reste`, `Total`, `Client`, `Paiement`, `Unité`, `Prix`, `Quantité`, `Catégorie`, `Type`, `Source`, `Destination`, `Créance`, `Stock`, `Balance`, `Margin`, `Revenue`, `Expense`, `Format`, `FCFA`, `XOF`. 
- `1` confirm explicit ; `2` correction ; `3` annuler. `_is_confirmation`, `_is_correction`, `_is_cancellation`, `_is_pending_cancellation_rejection`, `_is_cancel_last_request`, `_handle_correction`, `_handle_cancellation_confirmation`, `_handle_awaiting_confirmation`, `_handle_awaiting_sale_confirmation`, `_handle_awaiting_sale_correction`, `_handle_awaiting_sale_clarification`, `handle_sale_confirmation`, `handle_sale_correction`, `handle_sale_clarification`, `_refresh_questions`. 
- `confirm_pending`, `_confirm_payload`, `confirm_sale`, `cancel_pending`, `cancel_sale_pending`, `cancel_transaction`, `correct_transaction`, `_confirm_payload`, `_apply_clarification_answer`, `apply_correction`, `_partial_payment_correction_error`, `looks_like_client_partial_payment`, `looks_like_ambiguous_incoming_payment`, `_REMAINING_PAYMENT_RE`, `_CLIENT_PARTIAL_PAYMENT_RE`, `_CLIENT_PAID_RE`, `_CLIENT_PAID_CORRECTION_RE`, `_RECEIVED_FROM_CLIENT_RE`. 
- `expiration`, `expires_at`, `confirmation_expiry_minutes`, `lock`, `savepoint`, `idempotency`, `already`, `replay`, `conflict`, `confirmed`, `source_message_id`, `external_message_id`, `key`, `UNIQUE`, `reversal_of_id`. `business_id`, `conversation_id`, `customer_id`, `product_id`, `sale_id`, `transaction_id`, `receivable_id`, `account_id`, `source`, `dest`. 

### `evaluate_operation`, trésorerie, créance

`app.services.financial_rules.evaluate_operation`, `_payment_delta`, `_account_deltas`, `apply_operation_to_accounts`, `_build_operations`, `recompute_totals`, `receivable_rules`, `is_open_receivable`, `receivable_remaining`, `get_open_receivable`, `get_account_balances`, `FinancialAccount.current_balance`, `FinancialAccount.declared_balance`, `FinancialAccount.opening_balance`, `FinancialAccount.expected_balance`, `FinancialAccount.theoretical_balance`, `cash`, `mobile_money`, `cash_gap`, `stock`, `margin`, `net`, `gross`, `format`. 

**`Sale`** : `total_amount`, `subtotal`, `discount_total`, `amount_paid`, `amount_due`, `paid_in_full`, `payment_method`, `sale_date`, `due_date`, `customer`, `product`, `quantity`, `unit`, `unit_price`, `line_total`, `cost_price_snapshot`, `sale_number`, `source`. **`Sale.total_amount`**, **`Sale.amount_paid`**, **`Sale.amount_due`** sont des champs vente ; ne pas les remplacer silencieusement par `CustomerReceivable`. 

**`CustomerReceivable`** : `original_amount`, `outstanding_amount`, `currency`, `due_date`, `status`, `sale_id`, `customer_id`, `business_id`. `open`, `partially_paid`, `settled`, legacy `partial`, `inconsistent`. Statuts actuels `open` / `partially_paid` / `settled`. `original_amount`, `outstanding`, `repayments`, `paid`, `reste`, `due`. **`original_amount` pour une vente partiellement payée** = partie à crédit, pas total vente ; `Sale.total_amount - Sale.amount_paid`, pas `Sale.total_amount`. 
**Source de vérité reste dû** documentée `CustomerReceivable.outstanding_amount`. `Sale.amount_due` n'est pas rafraîchi après remboursement ; test existant `test_p0_1_receivables_consistency`, plus sonde V2. Ne pas créer de champ parallèle. 

**Correction confirmée** `_CORRECTABLE_TYPES`, `_CONFIRMED_CANCELLABLE_TYPES`, `_CORRECTABLE_TYPES`. `_CORRECTABLE_TYPES` inclut `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`. **Non inclus `CREDIT_SALE`, `CUSTOMER_REPAYMENT`.** `_CONFIRMED_CANCELLABLE_TYPES` inclut `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`. **Non inclus `CREDIT_SALE`, `CUSTOMER_REPAYMENT`.** `correct_transaction`, `cancel_transaction`, `_CORRECTABLE_TYPES`. 
`correct_transaction` corrige `amount`, `category`, `description`, raison obligatoire, audit `before_json`, `after_json`, `TransactionCorrection`, `TransactionCorrectionRecord`, solde ajusté delta ; **refuse type, compte, `occurred_at`, `sale_id`, `related_receivable_id`, sale-linked, receivable-linked, reversal-linked, annulé**. 
`apply_correction`, `handle_sale_correction`, `handle_sale_clarification`, `montant`, `payé`, `Payé`, `Reste`, `Reste dû`, `client`, `supplier`, `category`, `type`, `payment`, `source`, `destination`, `description`, `price`, `unit`, `total`. **Correction `montant total`, `total`, `reste`, `reste dû`, `Le client a payé X pas Y`, `n'a payé que`, `a payé une partie`** restent clarification ; **nouvelles corrections** `m a`, etc. 
**Correction `montant payé`** Sale supporte `_PAID_RE`, `montant payé`, `payé`, `Payé`, `montant`, `amount`, `format`; `montant payé` + `payé`. **Correction `montant total`, `reste`, `reste dû`, `total` ne sont pas silencieusement convertis.** **`reste dû` peut être dérivé backend `original_amount - paid`, `total-paid`, `outstanding`, `amount_due`.** 

**Annulation confirmée** `cancel_transaction` crée reversal `reversal_of_id`, `amount=original`, `status=CONFIRMED`, `original conservé`, audit ; inverse `sales`, `inflow`, `outflow`, `expense`, `stock`, `supplier`, `receivable`, `repayment`, `cash`, `momo`, `transfer`, `reversal`, `correction`, `close`, `snapshot`; pas physical delete. Pas annulation silencieuse. Pas cancel + expense double comptage sans arbitrage D1. 
**Reversal `CUSTOMER_REPAYMENT` / `CREDIT_SALE`** confirmés refusés par générique ; `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `Sale`, `SaleLinked`, `receivable`, `partial`, `settled`, `outstanding`, `repayments`. **Dédié `receivable_service` remboursement** reverse seulement enregistrés, mais **pas reversal remboursement annulé** testé ; pas implémenté. 
**Sale** `cancel_sale`, `cancel_transaction`, `cancel_pending`, `cancel_sale_pending`; confirmed Sale ne peut pas être effacée ; dédié Sale. 

---

## 3. Cartographie sémantique des 12 notions

### 1. Vente totale

- **Signification métier.** Total vendu `Sale.total_amount = subtotal - discount_total`, `total`, `subtotal`, `discount`, `quantity`, `unit_price`, `line_total`, `sale`, `product`, `client`, `date`. Total contient payé + reste, pas payé reçu. Total vs unitaire `unit_price`, `line_total`, `paid`, `due`. 
- **Champs backend.** `Sale`, `SaleLine`, `Transaction`, `Customer`, `CustomerReceivable`, `FinancialAccount`, `Sale.total_amount`, `Sale.subtotal`, `Sale.discount_total`, `Sale.amount_paid`, `Sale.amount_due`, `SaleLine.quantity`, `SaleLine.unit_price`, `SaleLine.line_total`, `SaleLine.cost_price_snapshot`, `Transaction.amount`, `Transaction.type`, `Transaction.sale_id`, `Transaction.occurred_at`, `Transaction.category`, `Transaction.description`, `Transaction.idempotency_key`. 
- **Événement financier.** `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, split paid inflow + `CREDIT_SALE`, `Sale` + transaction, `SaleLine`, `Customer`, `CustomerReceivable`. Vente totale simple peut aussi être `Transaction` sans `Sale` ; **non équivalent BI** D1. 
- **Trésorerie.** Payé immédiat inflow `CASH` / `MOBILE_MONEY` ; `CREDIT_SALE` no immediate ; paid + credit split ; total CA `sales_delta`, pas treasury if credit. `EXPENSE` non. 
- **Créances.** `amount_due`, `CustomerReceivable.original_amount`, `outstanding_amount`, `due_date`, `customer`. Partiel total-paid. 
- **CA.** `sales_total`, `sales_delta`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `Sale`, `Transaction`, reversal signs ; pas `EXPENSE`, `CUSTOMER_REPAYMENT`, `OWNER`, `TRANSFER`. **D1** source Sale vs Transaction ; brut/net/retours. 
- **Confirmation.** Explicit `1`, verify total, quantity, unit, total vs chacun, payé, reste, paiement, client si reste, produit, prix, catégorie, source, date ; `_partial_payment_correction_error`, `_is_cancel...`. 
- **Risques.** `J'ai vendu pour X`, `J'ai vendu X`, `J'ai reçu`, `Kossi a payé`, `Le client a payé`, `J'ai vendu X payé Y`, `paid vs total`, `unit vs total`, `total vs paid`, `mille`, `k`, `1m`, `1,5`, `X pas Y`, `X non Y`, multi-line, fake client `N'a`. 

### 2. Paiement reçu

- **Signification.** Montant entré sans contexte ≠ vente ni remboursement. Si vente `amount_paid`, si créance `CUSTOMER_REPAYMENT`, si remboursement `CUSTOMER_REPAYMENT`, si apport `OWNER_CONTRIBUTION`, si transfert `INTERNAL_TRANSFER`, sinon clarification. 
- **Champs.** `Sale.amount_paid`, `Sale.amount_due`, `FinancialAccount.current_balance`, `Transaction`, `CustomerReceivable.outstanding`, `payment_method`, `customer`, `sale_id`, `related_receivable_id`, `occurred_at`, `paid`, `reste`, `total`. 
- **Événement.** `CASH_SALE`, `MOBILE_MONEY_SALE`, `CUSTOMER_REPAYMENT`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`, `Sale.amount_paid`, `CREDIT_SALE` reste. 
- **Trésorerie.** inflow cash / momo ; `CASH`, `MOBILE_MONEY`, `UNKNOWN`, `_payment_delta`, `amount`, `source`, `dest`. 
- **Créances.** `CUSTOMER_REPAYMENT` reduce `outstanding`, `CREDIT_SALE` create ; paiement reçu pour vente `CASH`/`MOBILE` no receivable ; paiement reçu total vs reste. 
- **CA.** `CASH_SALE`, `MOBILE_MONEY_SALE` sales + encaissement ; `CUSTOMER_REPAYMENT` no new sales ; `OWNER` no sales ; `CREDIT_SALE` sales not cash. 
- **Confirmation.** `nature`, `client`, `source`, `destination`, `montant`, `montant payé`, `montant total`, `reste`, `sale`, `remboursement`, `transfert`, `apport`, `paiement`, `hier`, `aujourd'hui`, `Flooz`, `TMoney`, `cash`, `momo`. 
- **Correctifs V2.** `Kossi a payé`, `Kossi m'a payé`, `Koffi`, `Le client`, `Kossi m a paye`, `J'ai reçu du client`, `J'ai recu`, `J'ai reçu de la cliente`, `J'ai reçu d'un client`, `J'ai reçu...cash`, `J'ai reçu...Flooz`, `J'ai reçu...Flooz pour ancienne dette`. 
- **Risques.** `Kossi a payé` auto expense (corrigé clarification) ; `J'ai reçu` auto sale (corrigé clarification) ; `J'ai reçu pour ancienne dette` auto `CREDIT_SALE` (corrigé `CUSTOMER_REPAYMENT`) ; `Il reste X à payer` auto expense (corrigé clarification) ; paiements répétés doublons ; même nom clients `customer_choice`. 

### 3. Paiement partiel

- **Signification.** `total`, `paid`, `due`, `reste`, `original`, `repayments`, `paid_in_full`, `amount_due`, `outstanding`. Condition `0 < paid < total`, `reste=total-paid`, `outstanding`, `Sale` + `CustomerReceivable`. 
- **Champs.** `Sale.amount_paid`, `Sale.amount_due`, `Sale.total_amount`, `CustomerReceivable.original_amount`, `outstanding_amount`, `repayments`, `status`, `receivable_rules`, `receivable_service`, `SaleDraftPayload.amount_paid`, `SaleDraftPayload.paid_in_full`, `SaleDraftPayload.payment_method`, `SaleDraftPayload.customer_name`, `SaleDraftPayload.due_date`, `source`, `format`. 
- **Événement.** `CASH_SALE` ou `MOBILE_MONEY_SALE` `amount=paid`, `CREDIT_SALE` `amount=total-paid`, `CustomerReceivable.original_amount=total-paid`, `outstanding=total-paid`, plus `CUSTOMER_REPAYMENT` pour paiements suivants sur créance. Nouvelle vente partielle vs paiement partiel d'une vente existante. 
- **Trésorerie.** paid inflow + no immediate on due ; reste pas cash. `amount_paid`, `cash_delta`, `mobile_money_delta`, `receivable_delta`. 
- **Créances.** `CustomerReceivable`, `outstanding`, `partially_paid`, `settled`, `due_date`, `client`, `sale_id`. `Sale.amount_due` attention source ; `Sale.amount_paid` sale-time. 
- **CA.** total sale recorded, paid + credit split ; CA vs cash gap ; paiement partiel reçu n'ajoute pas vente à nouveau. 
- **Confirmation.** `La vente X, paid Y`, `J'ai vendu ... pour X`, `paid Y`, `reste Z`, `me doit encore`, `n'a payé que`, `a payé une partie`, `payé X pas Y`, `paid_in_full`, `Kossi`, `Koffi`, `Awa`. `n'a payé que` + total inconnu→clarification + `_partial_payment_correction_error`. `montant payé`, `payé`, `Payé`, `Reste`, `Reste dû`. 
- **`Corrections`.** pending `payé X`, `montant payé X`, `Payé X`, `montant payé`. `payé X` recalculates `amount_paid`, `amount_due`, `original`, `outstanding`, preserves total. `n'a payé que`, `a payé une partie`, `a payé X pas Y`, `n'a payé que X` protégés, pas écrasement total. 
- **Risques / protections.** `Le client n'a payé que X` no expense / no faux client `N'a`; pending sale not rewrite `amount_paid` / `amount_due`; sale + paid correction safe. **`La cliente Awa a payé X sur Y`.** `_CLIENT...`, `_RECEIVED...`, `_CLIENT_PAID`, `_REMAINING`; conditions. 
- **V2 test.** `J'ai vendu 1 sac de riz pour 20 000, le client a payé 5 000 cash.` + `Kossi`, `Sale.total_amount=20000`, `amount_paid=5000`, `amount_due=15000`, `CustomerReceivable.original_amount=15000`, `outstanding=15000`, paid inflow `5000`, `CREDIT_SALE=15000`, `Kossi`, `CASH`, `Riz`, `Sacs`. Followup `3 000`, `12 000`, `Remboursement`, `Reste`, `Partial`, `Total`, `Cancel`, `Reversal`. `Sale.amount_due`, `Sale.amount_paid`, `Sale.total`, `Sale.total_amount`. 

### 4. Vente à crédit

- **Signification.** Vente totale sans paiement immédiat ou paiement reçu inférieur au total ; `CREDIT_SALE`, `credit`, `créance`, `due`, `reste`, `client`, `due_date`. Vente à crédit totale `amount_paid=0`, `amount_due=total`, `CREDIT_SALE.amount=total`. Vente partiellement payée split. 
- **Champs.** `CREDIT_SALE`, `Sale.amount_paid`, `amount_due`, `CustomerReceivable`, `original`, `outstanding`, `status`, `due_date`, `customer`, `sale_id`, `receivable_id`, `amount`, `credit`, `reste`, `format`. 
- **Événement.** `CREDIT_SALE`, `CustomerReceivable`, `Customer`, `Sale` `CREDIT` + paid part, `Sale.amount_due`. 
- **Trésorerie.** no immediate if totalement à crédit ; paid part inflow ; remboursements later. 
- **CA.** `sales_delta`, `sales_total`, `CREDIT_SALE`, no confusion `CUSTOMER_REPAYMENT`, `CREDIT` vs `CASH`. 
- **Confirmation.** `Koffi me doit`, `Le client me doit encore`, `Vente à crédit`, `à crédit`, `reste`, `payé`, `due`, `client`, `due_date`, `total`, `moyen` ; `customer` required `_refresh_questions`, `apply_operation_to_accounts`, `confirm_sale`. 
- **Correctifs.** `Koffi me doit`, `Koffi me doit encore`, `Le client me doit encore`, customer Koffi preserved. **`Le client me doit encore X`.** 
- **Risques.** `Kossi a payé` ambiguous ; `J'ai reçu` ambiguous ; `Il reste X à payer` ambiguous ; `Le client me doit encore` vente nouvelle vs reste existant ; `me doit encore` scenario `apply_payment_semantics` `_credit_due_amount`, `_known_subtotal`. `me doit encore X` + `J'ai vendu X`. `Koffi paiera` D5. `due_date`, `partial`, `settled`. 
- **D5.** `CREDIT_SALE due_date`, chat `CREDIT_SALE` sans `due_date`, `without_due_date`, `overdue`, `due_today`, `partial`, `repayments`, `reversal`, `occurred_at`, `sale_date`. 

### 5. Reste à payer

- **Signification.** `reste`, `reste dû`, `outstanding`, `amount_due`, `remaining`, `due`, `reste à recevoir`, `reste à payer`. **Ambigu** : reste pour client vs pour boutique, reste sur vente vs dépense, reste à recevoir vs reste à payer. Ne pas créer `EXPENSE`. 
- **Champs.** `CustomerReceivable.outstanding_amount`, `original_amount`, `repayments`, `status`, `due_date`, `Sale.amount_due`, `Sale.amount_paid`, `Sale.total_amount`, `Sale.amount_due`, `paid`, `reste`. **`CustomerReceivable.outstanding_amount` source reste dû.** 
- **Événement.** no event from `Il reste X` alone ; `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `Sale.amount_due`, `CustomerReceivable`, `EXPENSE` no. 
- **Trésorerie.** reste client future inflow ; reste boutique future outflow ; reste à payer au fournisseur `SUPPLIER_PAYMENT` future not already paid ; no current event. 
- **CA.** reste à payer no new sale if already recorded ; `CREDIT_SALE` + paid split. 
- **Confirmation.** `Il reste X`, `Le reste dû est X`, `montant restant`, `à payer`, `à recevoir`, `client`, `fournisseur`, `vente`, `sale`, `due`, `reste`. **Clarification `_REMAINING_PAYMENT_RE`.** 
- **Correctifs.** `Il reste X à payer`, `Le reste dû est X`, `Le reste du`, `Reste dû`, `Il reste X à recevoir`, `Reste X`, safe. `_REMAINING_PAYMENT_RE`. 
- **Risques.** `Il reste X à payer` auto expense (corrigé) ; `Le reste dû` no op safe ; `Il reste X à recevoir` no op safe ; `Il reste X à payer au fournisseur` protection before supplier ; **`Sale.amount_due` stale** ; **BI `credit` / `amount_due` divergence** ; `partial`, `overdue`, `due_today`, `without_due_date`, `settled`. 

### 6. Remboursement

- **Signification.** **Entrant** client rembourse montant dû `CUSTOMER_REPAYMENT`, **sortant** merchant rend argent client `EXPENSE remboursement_sortant`, `retour`, `reversal`, `partial`, `total`. **Paiement reçu** vs remboursement dette ; **paiement fournisseur** vs remboursement client ; **remboursement** vs retour marchandise. 
- **Champs.** `CustomerReceivable`, `outstanding`, `original`, `repayments`, `status`, `receivable_service`, `Transaction`, `CUSTOMER_REPAYMENT`, `EXPENSE`, `category`, `payment_method`, `customer`, `source`, `dest`, `sale`, `reversal`. 
- **Événement.** `CUSTOMER_REPAYMENT`, `EXPENSE remboursement_sortant`, `EXPENSE retour_vente`, `REVERSAL`, `Sale`, `Receivable`. **No `REFUND`, `RETURN`, `REMBOURSEMENT`, `PARTIAL_REFUND`, `FULL_REFUND`.** 
- **Trésorerie.** `CUSTOMER_REPAYMENT` inflow ; `EXPENSE remboursement_sortant` outflow ; `REVERSAL` inverse original ; `Sale` return convention. 
- **Créances.** `CUSTOMER_REPAYMENT` reduces `outstanding`, `settled`, `partially_paid`, `repayments`, `overdue`, `due_today`; `EXPENSE remboursement_sortant` no customer receivable reduction unless paired return convention. 
- **CA.** `CUSTOMER_REPAYMENT` no new sale ; remboursement sortant `professional_expense`, no CA reversal unless `RETURN` arbitration ; paiement reçu no CA ; return reversal D1. 
- **Confirmation.** `Koffi m'a remboursé`, `Koffi m'a payé ... dette`, `Koffi m'a remis ... sa dette`, `Remboursement de Koffi`, `J'ai reçu remboursement`, `Flooz`, `cash`, `momo`, `client`, `source`, `amount`, `partial`, `total`. **`Koffi m'a remboursé`, `Koffi m'a remis`, `remboursé`, `rendu`, `verse`, `regle`, `rempli`, `complete`, `m'a payé...devait`, `m'a payé...dette`, `m'a payé...me doit`.** 
- **Sortant.** `J'ai remboursé Koffi`, `J'ai remboursé X à un client`, `J'ai remboursé X à Koffi`, `J'ai remboursé Koffi X cash`, `Rends-lui`, `Rends lui`, `Rends-lui ses X`, `remboursement sortant`, `retour`, `merchandise`. `_looks_like_merchant_refund`, `_looks_like_repayment`, `_looks_like_transfer`. 
- **Correctifs.** `_looks_like_repayment` ancienne dette + `recu`, `_looks_like_merchant_refund` `Rends-lui`, `_CLIENT...`, `_CLIENT_PAID`, `_RECEIVED`, `_CLIENT_PARTIAL`, `_CLIENT_PAID_CORRECTION`. `Rends-lui` + payment method confirmation. 
- **Risques.** `Kossi`, `Koffi`, `Awa`, `Remboursement`, `Rendu`, `Retour`, `Reversal`, `D1`. `Remboursement partiel`, `Remboursement total`, `Repayment`, `Partial`, `Full`. 
- **`Remboursement partiel / total`.** `CUSTOMER_REPAYMENT.amount` ; partial `outstanding>0` + `partially_paid` ; total `outstanding=0` + `settled`. `overdue`, `due`, `reversal`, `repayments`, `paid`, `reste`. Confirmé `CUSTOMER_REPAYMENT` correction refusée. 

### 7. Retour de marchandise

- **Signification.** Retour physique ≠ remboursement monétaire. `Returns`, `return`, `retour`, `merchandise`, `stock`, `reversal`, `remboursement`. Retour total/partiel, prix retourné, retour remboursé, retour échangé. 
- **Champs.** `Sale`, `SaleLine`, `Stock`, `CustomerReceivable`, `Transaction`, `reversal`, `EXPENSE remboursement_sortant`, `EXPENSE retour_vente`, `SaleReturn`, `Return`, `ReturnLine`, `StockMovement`. **Aucun `RETURN`, `SALE_RETURN`, `MERCHANDISE_RETURN`, `REFUND`, `PARTIAL_RETURN`, `FULL_RETURN`, `STOCK_RETURN`, `RETURN_EXPENSE`, `RETURN_REVERSAL`, `RETURN_AMOUNT`, `RETURN_TYPE` existant.** 
- **Événement.** `_looks_like_merchant_refund`, `_looks_like_merchant_refund` `retour` + `rembours`, `rendu`, `refait`, `rends-lui`, `EXPENSE`. `cancel_transaction` reversal **annulation**, pas retour marchandise. `correct_transaction`. 
- **Trésorerie.** physical return alone no money ; return + payback `EXPENSE remboursement_sortant` ; return + reversal convention D1. 
- **CA.** `sales_total`, `returns`, `sales_net`, `reversal`, `CA`, D1. 
- **Confirmation.** `Il m'a retourné la marchandise`, `Le client m'a rendu`, `Un client m'a retourné`, `Rends-lui`, `rends-lui`, `rembourse`, `prix`, `montant`, `stock`, `produit`, `quantité`, `client`, `date`. 
- **Risques.** `Il m'a retourné la marchandise` no invented amount ; `Il m'a retourné...rends-lui` + return convention ; `Rends-lui` alone remboursement outgoing not return reversal ; `m'a rendu`, `retourné`, `rapport`, `repris`, `reprendre`. 
- **Recommandation.** Ne pas implémenter `RETURN`, `REVERSAL + EXPENSE`, `RETURN_REVERSAL`, `PARTIAL_RETURN`, `STOCK`, `CA` sans **D1** + **D4** + human + test. 

### 8. Encaissement

- **Signification.** `CASH_SALE`, `MOBILE_MONEY_SALE`, `CUSTOMER_REPAYMENT`, `OWNER_CONTRIBUTION`, `amount_paid`, `Sale.amount_paid`, `FinancialAccount`, `paid`, `receipt`. Encaissement vs CA ; encaissement vs remboursement ; encaissement vs transfert. 
- **Champs.** `payment_method`, `CASH`, `MOBILE_MONEY`, `UNKNOWN`, `Flooz`, `TMoney`, `Orange`, `Wave`, `OM`, `Mix`, `Mobile`, `momo`, `cash`, `espèces`, `FCFA`, `XOF`, `CUSTOMER_REPAYMENT`, `Sale`, `Transaction`, `Receivable`, `source`, `dest`, `format`. 
- **Événement.** `CASH_SALE`, `MOBILE_MONEY_SALE`, `CUSTOMER_REPAYMENT`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`. 
- **Trésorerie.** `cash`, `mobile_money`, `current_balance`, `_payment_delta`, `inflow`, `outflow`, `delta`, `source`, `dest`, `no total double`. 
- **CA.** `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE` already recorded + payment no double ; `CUSTOMER_REPAYMENT` no new revenue. 
- **Confirmation.** `J'ai reçu`, `J'ai encaissé`, `Vente`, `Remboursement`, `Paiement`, `Transfert`, `Apport`, `client`, `source`, `destination`, `montant`, `hier`, `aujourd'hui`, `Flooz`, `TMoney`. 
- **Correctifs.** `J'ai reçu X du client` no sale sans contexte ; `Kossi a payé` no expense sans contexte ; `J'ai reçu X pour ancienne dette` `CUSTOMER_REPAYMENT`. `_contains_word`, `_PAYMENT_MOBILE`, `_PAYMENT_CASH`, `_detect_payment_method`. 
- **Risques.** `J'ai reçu` auto sale (corrigé) ; `J'ai reçu pour une vente` supported sale context ; `J'ai reçu pour remboursement` repayment context ; `J'ai reçu pour transfert` transfer context ; `J'ai reçu pour apport` owner ; `J'ai reçu pour ancienne dette`; `Kossi a payed`. 

### 9. Dépôt Mobile Money

- **Signification.** Argent envoyé vers Mobile Money. Trois lectures : `INTERNAL_TRANSFER` cash→mobile money, `OWNER_CONTRIBUTION` mobile money si apport propriétaire externe, `MOBILE_MONEY_SALE` / `CUSTOMER_REPAYMENT` / autre si paiement pour vente / dette. `Mobile Money`, `momo`, `Flooz`, `TMoney`, `Orange`, `Wave`, `OM`, `Mix`. **No `MOBILE_MONEY_DEPOSIT`.** 
- **Champs.** `source_account`, `destination_account`, `counter_account`, `FinancialAccount`, `mobile_money`, `cash`, `account_type`, `payment_method`, `owner`, `business`, `client`, `sale`, `receivable`. 
- **Événement.** `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`, `MOBILE_MONEY_SALE`, `CUSTOMER_REPAYMENT`, `SUPPLIER_PAYMENT`, `EXPENSE`, `STOCK_PURCHASE`. 
- **Trésorerie.** `INTERNAL_TRANSFER` cash -X momo +X total 0 ; `OWNER` momo +X no revenue ; sale/repayment momo +X CA conditional. 
- **CA.** `INTERNAL_TRANSFER` no revenue/expense ; `OWNER` no revenue ; `MOBILE_MONEY_SALE` if sale. 
- **Confirmation.** `J'ai déposé`, `J'ai envoyé`, `J'ai mis`, `J'ai rempli`, `J'ai rechargé`, `J'ai versé`, `Flooz`, `TMoney`, `cash`, `caisse`, `momo`, `source`, `dest`, `montant`, `nature`. 
- **Risques.** `J'ai envoyé X sur Flooz` no auto source ; `J'ai envoyé X du mobile money vers le cash` transfer momo→cash ; `J'ai envoyé X du cash vers le mobile money` transfer cash→momo ; `J'ai reçu X sur Flooz pour ancienne dette` repayment ; `J'ai reçu X sur Flooz pour une vente` sale. 

### 10. Retrait Mobile Money

- **Signification.** `Retrait`, `retirer`, `Flooz`, `TMoney`, `Mobile`, `momo`. `INTERNAL_TRANSFER` momo→cash if transfer to business cash ; `PERSONAL_WITHDRAWAL` momo if personal ; `EXPENSE` / `FRAIS` if fee separate D4 ; `MOBILE_MONEY_SALE` no. **No `MOBILE_MONEY_WITHDRAWAL`.** 
- **Champs.** `PERSONAL_WITHDRAWAL`, `INTERNAL_TRANSFER`, `source_account`, `destination_account`, `FinancialAccount`, `momo`, `cash`, `personal`, `owner`, `expense`, `frais`, `commission`, `source`, `dest`. 
- **Événement.** `INTERNAL_TRANSFER`, `PERSONAL_WITHDRAWAL`, `EXPENSE`, `EXPENSE frais_mobile_money`, `MOBILE_MONEY_SALE`, `CUSTOMER_REPAYMENT`. 
- **Trésorerie.** `INTERNAL_TRANSFER` momo -X cash +X total0 ; `PERSONAL_WITHDRAWAL` momo -X no professional expense ; `EXPENSE` momo -X professional expense only if separate fee / purpose + arbitration. 
- **CA.** no revenue ; `EXPENSE`, `professional_expense`, `mobile_money_fee`, `commission`, `frais`, `D4`. 
- **Confirmation.** `J'ai retiré`, `J'ai pris`, `J'ai sorti`, `J'ai mis dans`, `J'ai rempli la caisse`, `Flooz`, `TMoney`, `momo`, `cash`, `caisse`, `source`, `dest`, `nature`, `personnel`, `montant`, `frais`. 
- **Risques.** `J'ai retiré X de Flooz pour mettre dans la caisse`, `J'ai pris X dans la caisse`, `J'ai pris X dans la caisse pour mes besoins personnels`, `J'ai retiré X`, `Frais`, `Commission`, `Retrait personnel`, `Owner`, `Customer`, `Supplier`. `J'ai pris X dans la caisse` no auto. 

### 11. Transfert interne

- **Signification.** Argent déplacé entre `cash`, `mobile_money`, `Flooz`, `TMoney`, `Orange`, `Wave`, `OM`, `momo`, `caisse`, compte source / destination. **No revenue, no expense, no CA, no reste client.** 
- **Champs.** `INTERNAL_TRANSFER`, `source_account`, `destination_account`, `counter_account`, `FinancialAccount`, `amount`, `occurred_at`, `description`, `source`, `dest`, `payment`, `format`. 
- **Événement.** `INTERNAL_TRANSFER`. 
- **Trésorerie.** source -X dest +X, `consolidated=0`, `sales=0`, `expense=0`, `personal=0`, `owner=0`, `receivable=0`. `_detect_transfer_direction`, `_MOBILE_MONEY_ACCOUNT_TOKENS`, `_CASH_ACCOUNT_TOKENS`. 
- **CA.** `sales_total` no ; `professional_expense` no. 
- **Confirmation.** `J'ai transféré`, `J'ai envoyé`, `J'ai retiré`, `J'ai mis`, `J'ai déposé`, `vers`, `de`, `du`, `pour mettre`, `source`, `dest`, `montant`, `Flooz`, `TMoney`, `cash`, `momo`, `caisse`. 
- **Risques.** `J'ai envoyé X sur Flooz` no source ; `J'ai pris X dans la caisse` no dest ; `Rends-lui` not transfer ; `J'ai remboursé` not transfer ; `J'ai payé X au commerçant cash` not transfer. 

### 12. Correction d'une transaction

- **Signification.** Modifier opération **pending** avant confirmation vs opération **confirmée** sans effacer historique. `Correction`, `Correct`, `Corrected`, `Reversal`, `Cancel`, `Restore`, `Audit`. 
- **Champs.** `PendingConfirmation`, `apply_correction`, `_extract_correction_amount`, `handle_sale_correction`, `handle_sale_clarification`, `SaleDraft`, `SaleDraftLine`, `payload`, `montant`, `category`, `description`, `type`, `payment`, `customer`, `supplier`, `source`, `dest`, `occurred`, `due`, `Sale`, `Transaction`, `TransactionCorrection`, `TransactionCorrectionRecord`, `FinancialAccount`, `CustomerReceivable`. 
- **Événement.** Pending no event ; confirmé `correct_transaction`, `cancel_transaction`, `reversal`, `TransactionCorrection`. 
- **Trésorerie / CA / créance.** pending mutation avant confirm ; confirmé `correct_transaction` account delta + audit ; `cancel_transaction` reversal + audit ; no silent history erase ; no D1/D4/D5 arbitration. `Sale` correction uses `recompute_totals`, `amount_paid`, `amount_due`, `CustomerReceivable` recalc on confirm pending. 
- **Confirmation.** `2`, `Modifier`, `Corrige`, `Rectifie`, `En fait`, `Je voulais dire`, `C'était`, `Non`, `montant`, `payé`, `total`, `reste`, `due`, `unit`, `price`, `quantity`, `client`, `supplier`, `type`, `payment`, `source`, `dest`, `occurred`, `due`. 
- **Correctifs.** `_CLIENT_PARTIAL`, `_CLIENT_PAID_CORRECTION`, `_CLIENT_PAID`, `_RECEIVED`, `_REMAINING`, `_partial_payment_correction_error`, `_PARTIAL_PAYMENT` protects `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, sale pending + correction, `n'a payé que`, `a payé une partie`, `payé X pas Y`, `a payé X pas Y`, `a payé X non Y`, `n'a payé que X`. `Rends-lui`. 
- **Risques restants.** `montant total`, `reste dû`, `montant payé`, `reste`, `payed`, `paid`, `total`, `due`, `correction déjà confirmée` partiel, `CUSTOMER_REPAYMENT`, `CREDIT_SALE`, `Sale-linked`, `Receivable`, `reversal`, `correction période`, `reversal + remplacement`, `partial`, `total`, `overpaid`, `double`. 

---

## 4. Correctifs appliqués Financial Semantics V2

1. **`backend/app/services/transaction_extraction.py`**
   - `_CLIENT_PAID_RE`, `_CLIENT_PAID_CORRECTION_RE`, `_CLIENT_PARTIAL` reuse ; `looks_like_ambiguous_incoming_payment`.
   - `Kossi a payé`, `Kossi m'a payé`, `Koffi`, `Le client`, `Kossi m a paye`, `Kossi a payed`, no `EXPENSE`, no `CASH_SALE`, no `MOBILE_MONEY_SALE`, no `CUSTOMER_REPAYMENT` sans contexte.
   - `_RECEIVED_FROM_CLIENT_RE`, `J'ai reçu du client`, `J'ai reçu de la cliente`, `J'ai reçu d'un client`, `J'ai reçu d'une cliente`, `J'ai reçu du gars`, accent/unaccented, cash, `_normalize`, `_normalize_for_match`. 
   - `J'ai reçu...pour ancienne dette`, `pour sa dette`, `pour sa creance`, `me doit`, `devait`, `recu`, `recois`, `recoit`, `encaisse`, `Flooz`, `mobile`, `cash`, `momo`, `FCFA`, `XOF`. `_looks_like_repayment`, `_looks_like_credit_sale`, `_looks_like_sale`, `_looks_like_expense`. `_looks_like_repayment` checked first. 
   - `_REMAINING_PAYMENT_RE`, `Il reste X à payer`, no auto expense. `Le reste dû`, `reste du`, `reste`, `reste à recevoir`, `montant restant`. 
   - `Rends-lui`, `Rends lui`, `Rends`, `Rend`, `lui`, `Rends-lui ses X`, `Rends-lui ses 5 000`, `_looks_like_merchant_refund`, `EXPENSE remboursement_sortant`. `m'a`, `m'ont`, `me`, `par`, `m'a remboursé`, `m'a payé`, `m'a donné`, `m'a remis`, `m'a rendu`, `m'a versé`, `m'a réglé`. 
   - `m a`→`m'a`, `jai`→`j'ai`, accents, `recu`, `rembourse`, `remboursé`. 
   - `_CLIENT_PARTIAL`, `_CLIENT_PAID`, `_CLIENT_PAID_CORRECTION`, `_RECEIVED`, `_REMAINING`, `_CLIENT_PAID` no faux `N'a`, `N'a Payé`, `N'a Payé Que`, no invented `client`, `customer`, `Koffi`, `Kossi`, `Awa`, `Koffi`, `Kossi`, `Flooz`, `TMoney`, `momo`, `cash`. 
2. **`backend/app/services/confirmation_service.py`** (carry Field + V2)
   - `looks_like_client_partial_payment`, `_CLIENT_PARTIAL`, `_CLIENT_PAID_CORRECTION`, `_CLIENT_PAID`, `_CLIENT_PARTIAL`. 
   - `apply_correction`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, protect `amount` total not replace `montant payé`, `paid`, `reste`, `due`, `n'a payé que`, `a payé une partie`, `a payé X pas Y`, `a payé X non Y`, `n'a payed que`, `montant payé`, `payé`. 
   - Message `_partial...` in confirmation `apply_correction` + `_partial_payment_correction_error` in Sale. 
3. **`backend/app/services/sale_conversation_service.py`**
   - `looks_like_client_partial_payment`, `_partial_payment_correction_error`. 
   - `handle_sale_correction`, `handle_sale_confirmation`, `_apply_clarification_answer`, `_PAID_RE`, `_CLIENT_PARTIAL`, `_CLIENT_PAID`, `_CLIENT_PAID_CORRECTION`, `_REMAINING`. 
   - `En fact`, `En fait`, `Le client`, `client`, `n'a payé que`, `a payé une partie`, `a payé X pas Y`, `n'a payé que X`, `Le client n'a payé que`, `Kossi`. Preserve `Sale.total_amount`, `amount_paid`, `amount_due`, `CustomerReceivable`, `customer_name`, `payment_method`, `unit`, `quantity`, `unit_price`, `line_total`, `format`. 
   - **No** `_partial_payment` auto amount paid=...; explicit `payé X`, `montant payé X`, `payé X en cash`, `payé X en momo`, `payé X en Flooz`, `payé X en TMoney`, `montant payé` supported. 
4. **`backend/app/ai/sale_extraction.py`** Field explicit total + V2 tests. **No change** in V2 source for partial payment because **already supported** `Sale` + `_build_operations`. 
5. **Carry Field** `_contains_word`, `_answer_stock`, `_answer_balance`, `_CANCEL`, `_CLIENT_PARTIAL`, `_looks_like_merchant_refund`. 

**No DB schema change. No migration. No new event. D1 output fields added; D4/D5 untouched. No production. No model.** 

---

## 5. Ce qui a été **reproduit**, **corrigé**, **déjà supporté**, **reste ouvert**

### `CORRIGÉ` reproduit avant + test après

- `Kossi a payé 5 000`, `Koffi`, `Kossi m'a payé`, `Le client a payé`, `Kossi a payed`, no expense + no invented client.
- `J'ai reçu 5 000 du client`, `de la cliente`, `d'un client`, accent + accent-free + payment suffix, no sale + no invented.
- `Le client n'a payé que 15 000`, `En fait`, `Le client n'a payé que`, **pending transaction + pending Sale**, preserve total + paid + due + customer.
- `Le client a payé X pas Y`, `Le client a payé X pas 5`, `n'a payé que`, `a payé une partie`, `a payé X pas Y`, no `amount` rewrite.
- `Il reste X à payer`, no expense + clarification. 
- `J'ai reçu X sur Flooz pour une ancienne dette`, `sa dette`, `remboursement`, `CUSTOMER_REPAYMENT`, no `CREDIT_SALE`. 
- `Rends-lui ses X`, `Rends lui`, `Rends`, `Rend`, `remboursement sortant`, no incoming reversal.
- `Rends-lui ses X`, `Rends-lui`, `Rends lui`, `payment`, `montant`, `FCFA`, `XOF`. 
- **Conversation + confirmation + `business_id`.** 

### `DÉJÀ SUPPORTÉ`, tests exécutés

- `J'ai vendu X pour Y`, `J'ai vendu X`, `J'ai vendu pour X`, `J'ai vendu X à Koffi`, `J'ai vendu X à crédit`, `Koffi me doit`, `Koffi me doit encore`, `Le client me doit`, `Koffi m'a remboursé`, `Remboursement de Koffi`, `J'ai remboursé`, `J'ai reçu remboursement`, `Remboursement partiel`, `Remboursement total`, `Remboursement`, `Retour`, `Transfert`. 
- **Partial sale** `Sale total + amount_paid + amount_due`, `CREDIT` + paid split, `CustomerReceivable`, `Kossi`, `Koffi`, `Awa`, `Riz`, `Sacs`, `Pagnes`, `Flooz`, `Cash`, `Mobile`, `momo`, `TMoney`, `format`, `XOF`, `FCFA`. 
- **Followups** `Koffi m'a remboursé 3 000`, `Koffi m'a remboursé les X restants`, `Koffi m'a remboursé X`, `Remboursement partiel`, `Remboursement total`, `Koffi m'a payé`, `Koffi m'a payé X pour ce qu'il me devait`, `Koffi m'a remboursé`, `Koffi m'a remis`. 
- **Corrections pending** `payé`, `Payé`, `montant payé`, `payé X`, `Payé X`, `montant`, `montant total` no; `Payé X`, `Reste` no; `Payé`, `Reste`; `Client`, `Supplier`, `Category`, `Type`, `Payment`, `Source`, `Dest`, `Description`, `Price`, `Unit`, `Quantity`, `Total`. 
- **Confirmed** `correct_transaction`, `TransactionCorrection`, `cancel_transaction`, `reversal`, `original conservé`, `replay`, `conflict`, `already`, `expired`, `double`, `no delete`. 

### `LIMITATION`, no invented convention

- `Le total est X pas Y`, `montant total X`, `total X`, `reste X`, `reste dû X`, `Il reste X`, `Le reste dû est X`, `montant total`, `montant`, `paid`, `due`. 
- `J'ai vendu pour X, il a payé Y` no product / no clear total-paid context→clarification ; explicit supported product form tested. 
- `La vente était de X, il a payé Y`, `J'ai vendu X, il ne m'a donné que Y`, `J'ai vendu X, il reste`, `J'ai vendu X, me doit`, `J'ai vendu X, a payé`, `J'ai vendu X, payé`. 
- `Kossi a payé` without `vente`, `remboursement`, `paiement partiel`, `ancienne dette`, `me doit`, `reste`, `sa dette`, `sa creance`. 
- `J'ai reçu` without `vente`, `remboursement`, `paiement partiel`, `ancienne dette`, `me doit`, `sa dette`. 
- `Il reste X à payer` without `client`, `fournisseur`, `vente`, `paid`, `total`, `due`, `occurred`, `due`. 
- `La cliente Awa a payé X sur Y`, `Koffi a payé`, `Kossi`, `Koffi`, `Awa`. 
- `Il a payé X hier et Y aujourd'hui`, `hier`, `aujourd'hui`, `demain`, `D5`. 
- `Il m'a retourné la marchandise`, `Rendu`, `Retour`, `Reversal`, `Expense`, `Return`, `Remboursement`. 
- `Frais`, `Commission`, `Frais Mobile Money`, `Frais de transfert`, `Frais de retrait`, `Frais déduits`, `Frais payés`. 
- `Mina`, `Gen`, `Éwé`, voice real. 

### `RESTE OUVERT`

- `fsv2-056`, `fsv2-057`, `fsv2-059`. 
- Original Field `known_gap_failed=17`, `cred-13`, `mul-07`, `mul-08`, `mul-09`, `exp-13`, `sale-11`, etc. 
- `Kossi a payé`, `J'ai reçu`, `Kossi m'a payé`, etc are **corrigés** no invention ; final reproduction after patch `Kossi a payé` no op not expense. 
- `fsv2-036`, `fsv2-037`, `fsv2-038`, `fsv2-039`, `fsv2-040`, `fsv2-041`, `fsv2-055`, `fsv2-058` `declared_known_gap_resolved` means **only narrow checks**, not complete full gap. 
- `not_evaluable=6` V2 corrections separate tests + Field `not_evaluable=0`. 
- `Full test`, `Frontend`, `Gateway`, `WhatsApp`, `Voice`, `PostgreSQL`, `Production`, `Lomé`, `Consent`, `WER`, `Voice`, `Mina`, `Gen`, `Éwé`, `Human`. 
- `Kossi`, `Koffi`, `Awa`, `Riz`, `Sacs`, `Pagnes`. No real. 

---

## 6. Confirmations, corrections, historique

### Correction pending
- **Which fields** `amount`, `montant`, `unit`, `price`, `quantity`, `discount`, `category`, `type`, `payment`, `customer`, `supplier`, `source`, `dest`, `description`, `occurred`, `due`, `paid`, `reste`. 
- **Supported** Sale `payé X`, `montant payé X`, `Payé`, `Montant payé`, `montant payé`, `unit_price`, `Prix`, `Qty`, `Quantity`, `Add`, `Remove`, `Client`, `Supplier`, `Category`, `Type`, `Payment`, `Source`, `Dest`, `Description`. 
- **Protected** `Le client n'a payé que`, `a payé une partie`, `a payé X pas Y`, `n'a payé que X`, `n'a payé que X pas Y`, `total`, `paid`, `due`, `reste`. 
- **Correction `amount paid` recomputes** `Sale.amount_paid`, `Sale.amount_due`, `CustomerReceivable.original`, `CustomerReceivable.outstanding`, preserves `Sale.total_amount`. 
- **Correction `total`** no silent replace ; `_partial...` + `_CLIENT_PAID_CORRECTION`. 
- **Correction `reste`** no silent replace. 
- **Correction `client`** `_clean_customer_answer`, `_customers_named`, `customer_choice`, `customer_id`, `customer_name`, `Koffi`, `Kossi`, `Awa`, `client`, `Client`, no invented. `get_or_create_customer` only at confirmation after explicit client. 

### Confirmation + replay
- No write preview ; `1` ; `2` ; `3` ; `Annule`; `Annule ce que je viens de dire`, `Annule la dernière opération`; corrections while pending; expired; `CONFIRMED`; `replay`; `conflict`; `already`; `external_message_id`; `source_message_id`; `idempotency`. 
- `confirm_pending` + `_confirm_payload` `already`; `handle_sale_confirmation` `confirmed_sale_id`; `cancel_pending`, `cancel_sale_pending`. 
- `RepaymentIntegrityError`, `TransactionServiceError`, `Savepoint`, `lock`, `atomic`, `reversal`. 

### Confirmed correction / cancellation
- `correct_transaction`, `_CORRECTABLE_TYPES`, `TransactionCorrection`, `TransactionCorrectionRecord`, `reason`, `actor`, `business`, `original`, `new`, `before`, `after`, `delta`, `balance`. 
- `CUSTOMER_REPAYMENT`, `CREDIT_SALE`, `Sale`, `SaleLine`, `Receivable`, `SaleLinked`, `SaleSale`, `RelatedReceivable`, `reversal`, `cancelled`, `settled`, `partial`, `partially_paid`, `open`. 
- `cancel_transaction`, `reversal`, `reversal_of_id`, `_CONFIRMED_CANCELLABLE_TYPES`, `original`, `reversal`, `reverse`, `recalculated`. 
- `CUSTOMER_REPAYMENT` cancellation response `dédié`, no generic reversal. 
- `CREDIT_SALE` confirmed cancellation no generic reversal. 
- **Never silently delete** confirmed `Sale`, `Transaction`, `CustomerReceivable`, `FinancialAccount`, `TransactionCorrection`. 

---

## 7. Résultats mesurés

### Benchmark Field 106 conservé
Avant V2 : `passed=89`, `known_gap_failed=17`, `failed=0`, `not_evaluable=0`.  
Après V2 source changes + correctifs : `passed=89`, `known_gap_failed=17`, `failed=0`, `not_evaluable=0`.  
**Aucun scénario Field retiré.**

### V2 69 scénarios
Corpus : `backend/app/tests/corpus/financial_ambiguity_v2/scenarios.json`.  
**Même corpus corrected, before Field + correctifs initiaux vs after + correctifs V2.**  

| État | `passed` | `failed` | `known_gap_failed` | `not_evaluable` | `declared_known_gap_resolved` |
|---|---:|---:|---:|---:|---:|
| Before | 36 | 19 | 8 | 6 | 3 |
| After | 60 | 0 | 3 | 6 | 8 |
| **Delta** | **+24** | **-19** | **-5** | **0** | **+5** |

**Remaining** `fsv2-056`, `fsv2-057`, `fsv2-059`. **`not_evaluable=6`.** **`partial_evaluation`.** **No artificial score.** Details `docs/validation/FINANCIAL_AMBIGUITY_V2_RESULTS.json`. 

### Conversationnel séparé
`test_financial_semantics_v2_regressions.py`, `test_field_intelligence_regressions.py`, `test_phase3...`, `test_mission12...`, `test_lot*`, `test_p0*`, `test_phase5*`, `test_phase16*`, `test_prepilot*`, `test_ai*`. Full final test result `FINANCIAL_SEMANTICS_TEST_REPORT`. 

### Before/after `Kossi` + `En fact` conversation
Baseline `test_sale_partial_payment_phrase_does_not_rewrite_sale_total` **RED** avant correctifs V2 ; **GREEN** après. Baseline V2 `passed36 failed19 known8`→`passed60 known3`. Field baseline `89+17` stable. 

---

## 8. Cartographie source / appels

### `process_inbound_message`
`_handle_turn`, `_handle_new_sale_attempt`, `_handle_awaiting_confirmation`, `_handle_awaiting_sale_confirmation`, `_handle_awaiting_sale_correction`, `_handle_awaiting_sale_clarification`, `_handle_correction`, `_handle_cancellation_confirmation`, `_handle_cancel_last_request`, `_handle_clarification`, `_merge_clarification_answer`, `_split_operations`, `_split_clauses`, `_extract_amounts`, `_extract_operations`, `_extract`, `_normalize`, `_normalize_for_match`, `_detect`, `_detect_transaction_type`, `_detect_payment_method`, `_detect_occurred_at`, `_detect_due_date`, `_detect_customer_name`, `_detect_supplier_name`, `_detect_category`, `_detect_transfer_direction`. 
### `Sale`
`_line_from_extraction`, `_price_basis_question_text`, `_resolve_line_total_hint`, `_clear_price_ambiguity_from_payment`, `_recap_text`, `_preview_sale`, `_known_subtotal`, `_known_lines_total`, `_refresh_questions`, `_refresh_and_save`, `_apply_clarification_answer`, `_PAID_RE`, `_PRICE_CHANGE_RE`, `_WORD_PRICE_CHANGE_RE`, `_ADD_RE`, `_REMOVE_RE`, `_CANCEL_RE`. 
### `confirmation`
`build_preview_message`, `_extract_correction_amount`, `_extract_amounts`, `_parse_tx_type`, `_parse_payment_method`, `_operation`, `_apply`, `_correct`. 
### `Sale service`
`recompute_totals`, `compute_line_total`, `create_sale`, `confirm_sale`, `_build_operations`, `apply_operation_to_accounts`, `_create_sale_transaction`, `deduct_sale_stock`, `get_or_create_customer`, `_customers_named`, `create_receivable`, `get_open_receivable`, `apply_repayment`, `repay`, `format`, `XOF`, `FCFA`. 
### `Receivable`
`CustomerReceivable`, `RepaymentIntegrityError`, `receivable_status`, `is_open_receivable`, `receivable_remaining`, `_receivables_summary`, `overdue`, `due`, `due_today`, `without_due_date`, `reversal`. 
### `Reports`
`build_daily_report`, `build_period_report`, `build_weekly_summary`, `activity_aggregator`, `FinancialSnapshot`, `DailyAccountClose`, `_answer_balance`, `_answer_day_summary`, `_answer_sales`, `_answer_expenses`, `_answer_margin`, `_answer_receivables`, `_answer_stock_quantity`, `_answer_health`, `_answer_weekly`, `_answer_trend`, `_answer_weekly_changes`, `detect_diagnostic_kind`, `detect_business_topic`, `build_diagnostic`. 
### Frontend
`TextAssistant`, `VoiceAssistant`, `PendingPreview`, `Sale`, `SaleModal`, `SaleForm`, `Revenue`, `Expense`, `Balance`, `Stock`, `Customer`, `Receivable`, `Dashboard`, `Overview`, `format`, `XOF`, `FCFA`. **Non modifié. Non testé navigateur pour V2.** 
### WhatsApp
`process_inbound_message`, `channel=whatsapp`, `baileys_demo`, `whatsapp_simulated`, `web`, `voice`, `Flooz`, `TMoney`, `momo`, `cash`, `XOF`, `FCFA`, `Confirmation`, `Reversal`, `Correction`. **Synthétique seulement.** 

---

## 9. Ce qui est explicitement hors périmètre

**No production**, no `PostgreSQL` live, no `Neon`, no `Render`, no `Docker`, no `Kubernetes`, no `migration`, no `schema`, no `frontend`, no `gateway`, no `WhatsApp real`, no `voice real`, no `LLM provider`, no `Rodium`, no `API key`, no `secret`, no `password`, no `token`, no `merchant`, no `customer real`, no `product real`, no `sale real`, no `expense real`, no `credit real`, no `payment real`, no `stock real`, no `backup`, no `restore`, no `retention`, no `consent`, no `terms`, no `PII`, no `name real`, no `number real`, no `amount real`. 
**D1, D4, D5 no arbitration.** **PR36 no merge.** **No `BusinessMemory`, `0038`, `F1-F9`, `origin/audit/business-memory`, `audit/pr36-prepilot-rebase`.** 
**No `SYSCOHADA`, `Syscohada`, `OHADA`, `IFRS`, `GAAP`, `PCG`, `CA`, `margin`, `profit`, `loss`, `VAT`, `TVA`, `tax`, `invoice`, `receipt`, `payroll`, `salary`, `inventory`, `valuation`, `CMV`, `COGS`, `discount`, `refund` convention invented.** 
**No model** provider routing changed ; no named model discussion. 
**No real test claimed.** Synthetic + code + test only. 
