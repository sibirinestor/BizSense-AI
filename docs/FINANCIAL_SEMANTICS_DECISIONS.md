# Financial Semantics V2 — Décisions métier

**Date :** 2026-12-10  
**Verdict : `NEEDS HUMAN DECISIONS`.**  
**Field readiness conservé : C. Closed-pilot readiness blocked.**  
**D1 arbitration received. D1 convention retained; implementation scan.** **D4 / D5 NON ARBITRÉS.** **No production / no push / no merge / no deploy.**

---

## 1. Ce qui a été résolu **sans inventer convention**

Ces résolutions sont **techniques** : elles empêchent une mauvaise écriture ou redirigent vers une clarification ; elles ne choisissent pas une convention financière.

### 1.1 `Kossi a payé X` / `Kossi m'a payé X` / `Le client a payé X`

**Problème reproduit.** `Kossi a payé 5 000.` devenait `EXPENSE 5 000`. `Kossi m'a payé`, `Koffi`, `Kossi m a paye`, `Le client a payé` avaient même risque. 

**Résolution appliquée.** Si l'origine n'est pas explicite, **aucune opération** ; clarification `ambiguous_payment_direction`. Nature demandée : **nouvelle vente / remboursement de crédit / paiement partiel d'une vente / autre encaissement / paiement sortant**. Client + contexte. Pas de `EXPENSE`, pas de `CASH_SALE`, pas de `MOBILE_MONEY_SALE`, pas de `CUSTOMER_REPAYMENT`, pas de `CREDIT_SALE`, pas faux client `N'a`. 

**Pour entrer correctement :**
- `Koffi m'a remboursé X` → `CUSTOMER_REPAYMENT`.
- `Koffi m'a payé X pour ce qu'il me devait` / `pour sa dette` → `CUSTOMER_REPAYMENT`.
- `Koffi me doit X` → `CREDIT_SALE`, pas remboursement.
- `J'ai vendu X à Koffi` + paid + total → vente.
- `J'ai vendu... le client a payé X` + produit + contexte → vente + paiement.
- `J'ai payé X au fournisseur Koffi` → `SUPPLIER_PAYMENT`, pas client.
- `J'ai payé X pour...` / `J'ai payé X au commerçant` → `EXPENSE`, pas `Kossi a payé`. 

**Tests.** `test_uncontextualized_payment_is_never_an_expense_or_sale`, `test_explicit_credit_and_existing_remaining_are_distinct_clarifications`, V2 `fsv2-001..007`, `fsv2-029`, `fsv2-030`, `fsv2-035`. 

### 1.2 `J'ai reçu X du client`

**Problème reproduit.** `J'ai reçu 5 000 du client.` devenait `CASH_SALE`. 

**Résolution appliquée.** Sans nature explicite, clarification `ambiguous_payment_direction` ; no sale, no repayment, no expense. Nature demandée : vente / remboursement / paiement partiel / autre encaissement. 

**Pour entrer correctement :**
- `J'ai reçu X pour une vente` + paiement → vente.
- `J'ai reçu X sur Flooz pour une vente` → `MOBILE_MONEY_SALE`.
- `J'ai reçu X cash pour une vente` → `CASH_SALE`.
- `J'ai reçu X pour remboursement` → `CUSTOMER_REPAYMENT`.
- `J'ai reçu X sur Flooz pour une ancienne dette` → `CUSTOMER_REPAYMENT`. 
- `J'ai reçu X pour sa dette`, `pour sa creance`, `pour ce qu'il me devait`, `me doit`, `remboursement`, `remboursé`. 
- `J'ai reçu X pour transfert` → `INTERNAL_TRANSFER` + source + destination, si explicite. 
- `J'ai reçu X pour apport` → `OWNER_CONTRIBUTION`, si explicite. 

### 1.3 `Le client n'a payé que X`, `En fait...`, `a payé une partie`, `a payé X pas Y`

**Problème reproduit.** 
- `Le client n'a payé que X` → `EXPENSE X`. 
- Pending transaction `En fait, le client n'a payé que X` → total replaced X. 
- Pending sale `En fait, le client n'a payé que X` → `client_name` corrompu, `a payé X pas Y`, total/paid not correctly protected. 
- `Le client a payé X pas Y` → `amount` replaced X. 
- `a payé X pas Y`, `a payé X non Y`, `n'a payé que`, `a payé une partie`. 

**Résolution appliquée.** 
- `_CLIENT_PARTIAL_PAYMENT_RE`, `_CLIENT_PAID_CORRECTION_RE`, `_CLIENT_PAID_RE`. 
- `looks_like_client_partial_payment`. 
- `_partial_payment_correction_error`. 
- `apply_correction`, `handle_sale_correction`. 
- Guard `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`. 
- `n'a payé que` + `a payé une partie` + `a payé X pas Y`. 
- **No total → paid replacement.** Preserve `Sale.total_amount`, `Sale.amount_paid`, `Sale.amount_due`, `CustomerReceivable`. 

**Message.** Ne pas corriger le total ; demander `payé X`, `montant payé`, `reste`, `nature`, `client`, `total`, `remboursement`, `paiement partiel`. 

**Correction explicite.** `payé X`, `montant payé X`, `payé X en cash`, `payé X en momo`, `montant payé`, `payé`, `Payé`. Example test `payé 10 000` total20 paid5→paid10 due10 reste10 ; original total preserved. 

**Ce n'est pas implémenté.** Convertir automatiquement `n'a payé que X` en paiement partiel sans savoir total + already paid + `remboursement vs vente`. 

### 1.4 `Il reste X à payer`, `Le reste dû est X`, `reste`, `reste à recevoir`, `reste à payer`

**Problème reproduit.** `Il reste X à payer` devenait `EXPENSE X`. 

**Résolution appliquée.** `_REMAINING_PAYMENT_RE` early clarification `ambiguous_remaining_payment`. No expense. 
**Reste déjà safe.** `Le reste dû est X`, `Reste dû`, `Reste du`, `Il reste X à recevoir`, `Reste X`, `Montant restant`. 
**Question.** Reste pour le client, pour la boutique, déjà payé, paiement futur, vente ou dépense ? `client`, `fournisseur`, `montant total`, `déjà payé`, `reste`, `paid`, `total`. 
**Condition pour écrire.** `reste dû client X`, `vente totale X + paid Y`, `remboursement X`, `dépense X`, `supplier X`, `transfert X`. 

### 1.5 `Rends-lui X`, `Rends lui X`, remboursement entrant vs sortant

**Résolution appliquée.** `Rends-lui`, `Rends`, `Rend`, `_looks_like_merchant_refund`, `EXPENSE remboursement_sortant`, `remboursement`, `rends`, `rend`. `Rends-lui ses X`, `Rends-lui`, `Rends lui`. No `CUSTOMER_REPAYMENT`. 
**Remboursement reçu** `Koffi m'a remboursé`, `m'a payé`, `m'a remis`, `m'a rendu`, `m'a versé`, `m'a réglé`, `me doit`, `sa dette`. 
**Condition.** `Rends-lui` = payer/rende argent client, pas client a déjà remboursé. 

### 1.6 `Il m'a retourné la marchandise`, return of goods

**Résolution.** No invented return type. `Il m'a retourné la marchandise`, `Un client m'a retourné`, `Le client m'a rendu`, `rapport`, `repris`, `retour`, `marchandise`, `stock`. 
**Clarification.** Si pas de montant, `montant` ; si pas de nature, `retour`, `reversal`, `remboursement`, `stock`, `D1`. 
**`Rends-lui` + returned merchandise.** Ne pas confondre remboursement simple + return + reversal. 
**Blocked D1.** 

### 1.7 `J'ai reçu X pour une ancienne dette`, `sa dette`, `me doit`, `sa creance`

**Résolution appliquée.** `_looks_like_repayment`, `recu`, `recois`, `recoit`, `encaisse`, `ancienne dette`, `dette`, `creance`, `me doit`, `devait`, `sa dette`. `CUSTOMER_REPAYMENT`, pas `CREDIT_SALE`. 
**Condition.** Créance ouverte existante `get_open_receivable`, `customer`, `business_id`, `outstanding`, `amount`, `payment_method`, `occurred`, `source`, `dest`. `RepaymentIntegrityError`, `get_open_receivable`. 
**Overpayment** `amount > outstanding` rejected. `apply_operation_to_accounts`. 
**No invented receivable.** Without recorded `CREDIT_SALE`, `CUSTOMER_REPAYMENT` rejected `Aucune créance ouverte`. 

### 1.8 `Le client me doit encore X`, `Koffi me doit X`, `Koffi me doit encore X`, vente à crédit vs reste

**`DÉJÀ SUPPORTÉ`.** 
- `Koffi me doit X`, `Koffi me doit encore X`, `Le client me doit encore X`, `Un client me doit encore X`. 
- `CREDIT_SALE`, `customer`, `amount`, `due`, `reste`, `paid`. 
- `Koffi`, customer preserved, no invented. 
- `J'ai vendu X, le client me doit encore Y`, `J'ai vendu X + paid + reste`, `_credit_due_amount`, `apply_payment_semantics`, `Sale` `amount_paid=total-due`, `CustomerReceivable`. 
- `CUSTOMER_REPAYMENT`, `Remboursement`, `Payment`. 
**Ambiguité restante.** `Le client me doit encore X` : nouvelle vente à crédit vs reste sur vente existante. `Koffi me doit X` : créance nouvelle vs créance ancienne. `reste X à payer` : sens. 
**Correction protect.** `_CLIENT_PARTIAL`, `_CLIENT_PAID`, `_CLIENT_PAID_CORRECTION`, `_REMAINING`. 

### 1.9 Paiements répétés / paiements `hier` + `aujourd'hui` / même vente / deux fois

**Résultat honnête.** 
- Double confirmation replay **no duplicate** `replay`, `already`, `idempotency`. 
- `Koffi a payé X hier`, `Koffi m'a payé X hier`, `Koffi a payé X aujourd'hui` no invented `CUSTOMER_REPAYMENT` sans dette. 
- `Il a payé X hier et encore Y aujourd'hui`, `pour la même vente`, `deux fois` clarification. 
- **Deux paiements réellement énoncés** : si `CUSTOMER_REPAYMENT` et créance ouverte, deux `CUSTOMER_REPAYMENT` séquentiels réduisent `outstanding` ; pas auto si ambigu. 
- `Koffi a payé X deux fois`, sans préciser `deux fois` vs même paiement déjà enregistré, ne crée pas doublon silencieux. 
- `external_message_id`, `idempotency`, `source_message_id`, `replay`, `conflict`. 
- `Le paiement a été enregistré deux fois` : vérifier `replay` + `repayments`, `Transaction`, `Reversal`, `Correction`, `CustomerReceivable`. 
- `Il a payé X hier et Y aujourd'hui`, dates `occurred_at`, `hier`, `aujourd'hui`, **D5**. 
**Blocked.** `même vente ? vente séparée ? remboursement ? doublon ?`, `occurred_at`, `due`, `reversal`. 

### 1.10 Conditions `La vente était de X, il a payé Y`, `J'ai vendu pour X...`, `La cliente Awa...`, `J'ai vendu X...`

**Safe.** No `EXPENSE`, no `CUSTOMER_REPAYMENT`, no `CREDIT_SALE`, no `CASH_SALE`, no `MOBILE_MONEY_SALE` sans condition. 
**`La vente était de X, il a payé Y`.** Si c'est correction d'une vente pending : `montant payé`, `total`, `reste`, `paid`, `due`, `amount`. Si vente déjà confirmée : `correct_transaction`, `cancel`, `reversal`, `Sale`, `Receivable`. 
**`J'ai vendu pour X, il a payé Y`.** Sans produit / condition / total + paid clarification. Avec produit + quantity + paid + payment + client si reste, `Sale`. 
**`J'ai vendu pour X, il ne m'a donné que Y`.** `ne donné que`, `paid`, `total`, `due`, `reste`. 
**`J'ai vendu pour X, le client me doit encore Y`.** `amount_paid=total-due`, `reste`, `CREDIT`. 
**`La cliente Awa a payé X sur Y`.** `Awa`, `X` paid, `Y` total ; `reste=Y-X`, `CUSTOMER_REPAYMENT X` ou `Sale` paid + credit selon contexte. **Not auto currently** `ambiguous_amounts`. 
**`J'ai vendu X, Koffi a payé Y`.** Paid + total + product + payment + client + `paid_in_full`. 

### 1.11 Multi-opérations

**Déjà** `_split_operations`, `_split_clauses`, `multi`, `multi-op`, `multi-line`. 
**Corrigé Field** `_looks_like_merchant_refund`, `Rends-lui`, `m a`. 
**`J'ai vendu X et remboursé Y`.** `CASH_SALE`, `EXPENSE remboursement`. 
**`J'ai vendu X + paid + transport + remboursement`.** `CASH`, `EXPENSE`, `CUSTOMER_REPAYMENT` conditionnel. 
**Non résolu** `J'ai vendu A et B`, `J'ai vendu X + Y`, `multi-line`, `J'ai payé X et Y`, `A + B`, `B + C`, `et`, `puis`, `ensuite`, `tout cash`, `chacun`, `total`, `paid`, `reste`. 
**Risque safe clarification** not wrong. 

### 1.12 Dépôt / retrait Mobile Money / transfert

**No `0`. No invented.** `INTERNAL_TRANSFER`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `SUPPLIER_PAYMENT`, `EXPENSE`. 
- `J'ai transféré X du cash vers le mobile money`, `momo`, `Flooz`, `TMoney`, `Orange`, `Wave`, `OM`, `Mix`. 
- `J'ai retiré X de Flooz pour mettre dans la caisse`, `J'ai retiré X`, `J'ai pris X`. 
- `J'ai retiré X pour moi`, `J'ai pris X dans la caisse pour mes besoins personnels`, `PERSONAL_WITHDRAWAL`. 
- `J'ai pris X dans la caisse`, `J'ai pris X`, `J'ai envoyé X`, `J'ai déposé X`. 
- `Frais`, `Commission`, `Frais de transfert`, `Frais de retrait`, `Frais Mobile Money`, `Frais déduits`, `Frais payés`. 
**Condition.** source + destination + nature + amount + payment + `occurred_at`. 
**No event.** `MOBILE_MONEY_DEPOSIT`, `MOBILE_MONEY_WITHDRAWAL`, `RETURN`, `PARTIAL`, `REFUND`. 

---

## 2. Décision D1 appliquée + D4 / D5 encore nécessaires

### D1 — Chiffre d'affaires, retours, remboursements, paiement, source de vérité, périodes

**Statut : convention métier retenue pour D1. Règles détaillées validées techniquement.**  
Conditions techniques restantes ne sont pas nouvelles décisions D1 ; aucun D4/D5 n'est inféré.

### Convention D1 reçue + implémentation

**Indicateurs séparés.** `CA brut`, `Retours`, `CA net`. Schéma backend `sales_gross`, `returns`, `sales_net`; `sales_total` reste alias compatible de `sales_net`; `revenue`, `sales`, `frontend` aliases conservés.  
**CA brut.** Somme des montants commerciaux des ventes confirmées, après réductions accordées avant confirmation. Payment method, amount paid et outstanding credit n'affectent pas le CA brut. Ventes `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `Sale`, `SaleLine`, transactions standalone sans `sale_id`.  
**Retours.** Retours de vente acceptés diminuent `CA net`, une seule fois. Conservation original + `reversal` / return event, lien `reversal_of_id`, `sale_id`, `sale`, `receivable`, `audit` si connu. No retroactive rewriting.  
**CA net.** `CA net = CA brut - returns`. `sales_gross - returns = sales_net`.  
**Ce qui n'est pas CA** : remboursement de créances anciennes, transferts internes, apports, dépôts/retraits Mobile Money, remboursement seul, opérations non confirmées. `CUSTOMER_REPAYMENT`, `EXPENSE remboursement_sortant`, `INTERNAL_TRANSFER`, `OWNER_CONTRIBUTION`, `PERSONAL_WITHDRAWAL`, `SUPPLIER_PAYMENT`.  
**Remboursement.** Mouvement de trésorerie / `CUSTOMER_REPAYMENT`, `EXPENSE remboursement_sortant`, `reversal` distinct. `CUSTOMER_REPAYMENT` ne réduit pas le CA net sauf si paiement reçu d'une vente déjà reconnue ; remboursement de créance ancienne ne crée pas revenu. Retour accepté vs remboursement effectif.  
**Réduction de créance** `outstanding_amount`, `repayments`, `settled`, `partially_paid` ne vaut pas automatiquement remboursement effectif ni retour.  
**Vente annulée** avant confirmation aucun CA ; vente confirmée conserve historique + correction / annulation traçable + `reversal`, no delete. 
**Correction confirmée** `correct_transaction`, `TransactionCorrection`, `audit`, `before`, `after`, `amount`, `category`, `description`, `reversal`, `cancel`. 
**Vente totale** `total`, `subtotal`, `discount`, `paid`, `due`, `reste`, `unit`, `quantity`, `sale`, `format`, `XOF`, `FCFA`. 
**Périodes.** `occurred_at`, `sale_date`, `reversal_at`, `return`, `accepted_at`. Ventes `sale` + `transaction`, retours + reversal recorded in return acceptance period; original non retroactively changed. Reporting standard `movement`. Lien original connu. **D5** still governs exact timestamps / closed periods. 
**Backend source truth.** Same `sales_gross`, `returns`, `sales_net`, `sales_total` rules across `activity_aggregator`, `business_intelligence`, `weekly`, `FinancialSnapshot`, `Advisor`, `assistant`, `dashboard`, `WhatsApp`, `Web`. 
**Cadence D1 applied.** `Sale` + `Transaction` deduplicate `sale_id`, no `Sale` + `Transaction` double count. `Sale.amount_due`, `Sale.amount_paid`, `CustomerReceivable`, `Sale.total_amount`. 
**Accepted return technical.** `reversal` for original `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`; `EXPENSE retour_vente`, `remboursement`, `remboursement_sortant`, `return` scenarios only when event actually represented. No invented `RETURN`, `RETURN_REVERSAL`, `PARTIAL_RETURN`, `FULL_RETURN`, `SALE_RETURN`, `REFUND` type. Full standalone return + payback + stock + partial return requires eventual technical model but not new financial event in this mission. 

#### Questions exactes + options + conséquences + recommandation + modules + tests — historical audit, D1 now selected

The preceding D1 questions were analysis; **A** `sales_gross`, `returns`, `sales_net`, **B** alias `sales_total`, **C** separate `collected` are reconciled with retained convention. Remaining technical work not contradicting it:

1. **Source CA.** `Sale`, `Transaction`, `sales_total`, `sales_gross`, `sales_net`, `returns`, `reversal`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `Sale.total_amount`, `Sale.amount_due`. 
   - A. CA produits brut + `sales_gross`, `returns`, `sales_net`. 
   - B. `sales_total` = net après reversal + `sales_gross` + `returns`. 
   - C. CA = encaissement réel, séparé trésorerie. 
   - **Conséquences.** `Sale`, `Transaction`, BI `Sale`, Advisor `Transaction`, weekly, snapshot, reversal, closed periods. 
   - **Recommandation.** Ne pas mélanger CA vs trésorerie ; exposer `sales_gross`, `returns`, `sales_net`, `collected` si humain valide ; test même jeu de données. 
   - **Modules.** `activity_aggregator`, `business_intelligence_service`, `weekly_summary_service`, `financial_snapshot_service`, `business_advisor`, `assistant_insights`, `sale_service`, `transaction_service`, `receivable`, `reports`, `frontend`. 
   - **Tests.** `CASH`, `MOBILE`, `CREDIT`, paid + credit, return total/partial, reversal current/prior period, `correct`, `cancel`, `reversal`, `Sale` + `Transaction`, `DailyAccountClose`, `FinancialSnapshot`, `Sale`, `Revenue`, `Format`. 
2. **Reste dû.** `Sale.amount_due`, `Sale.amount_paid`, `Sale.total_amount`, `CustomerReceivable.original_amount`, `outstanding_amount`, `repayments`, `settled`, `partial`, `overpaid`. 
   - A. `Sale.amount_due` figé vs `CustomerReceivable` dynamique. 
   - B. Renommer libellé `credit` / `nouveau crédit`. 
   - C. Afficher `credit_initial`, `outstanding`, `repayments`, `due`, `reste`. 
   - **Constat.** `Sale.amount_due` n'est pas recalculé après `CUSTOMER_REPAYMENT` ; source documentée `CustomerReceivable`. 
   - **Recommandation.** `CustomerReceivable.outstanding_amount`, `reste`, `paid`, `total`, `repayments`. Ne pas écrire parallèle. 
   - **Modules.** `sale_service`, `receivable_service`, `business_intelligence`, `assistant`, `advisor`, `frontend`. 
   - **Tests.** `sale 10k + reste5k`, `paid5`, `repay3`, `repay2`, `settled`, `partial`, `overpaid`, `replay`, `reversal`, `correction`, `business_id`. 
3. **Paiement partiel.** `amount_paid`, `amount_due`, `reste`, `outstanding`, `original`, `repayments`, `paid_in_full`. 
   - A. Paiement partiel `Sale` + `CREDIT` + paid, no new event. 
   - B. Paiement partiel vente existante `CUSTOMER_REPAYMENT`. 
   - C. Nouveau `PARTIAL_PAYMENT`. 
   - **Recommandation.** Reuse `Sale` + `CUSTOMER_REPAYMENT` + `CustomerReceivable`; no `PARTIAL_PAYMENT`. 
   - **Tests.** `total`, `paid`, `due`, `reste`, `paid_in_full`, `partial`, `full`, `repeated`, `correction`, `cancel`, `no double`. 
4. **Retour marchandise / remboursement sortant.** `RETURN`, `RETURN_REVERSAL`, `RETURN_EXPENSE`, `EXPENSE remboursement_sortant`, `EXPENSE retour_vente`, `REVERSAL`, `CANCEL`, `Sale`, `Stock`. 
   - A. `cancel_transaction` reversal + `EXPENSE`. 
   - B. `EXPENSE remboursement_sortant` seul. 
   - C. `RETURN` type + return reversal + refund. 
   - D. `REVERSAL + EXPENSE`, no double count. 
   - **Recommendation.** No choice. 
   - **Tests.** total / partial return, return + remboursement, return + reversal, stock, CA, trésorerie, `Sale`, `SaleLine`, `reversal`, `reversal + expense`, `already returned`, `partial`. 
5. **Période.** `occurred_at`, `reversal_at`, `recorded_at`, `sale_date`, `corrected_at`, `closed_at`, `period`, `DailyAccountClose`, `FinancialSnapshot`, `reversal current`, `reversal original`. 
   - A. Effet dans période reversal. 
   - B. Période originale. 
   - C. Vue double. 
   - **Recommandation.** Conserver original + reversal + `reversal_at`, pas clôture immuable sans arbitrage. 
   - **Tests.** période originale annulée après clôture ; `snapshot`, `BI`, `weekly`, `monthly`, `closed`. 
6. **Correction vs reversal + remplacement.** `correct_transaction`, `cancel_transaction`, `reversal + remplacement`, `in-place`, `corrected_at`, `occurred_at`, `original`, `replacement`. 
   - A. Correction in place + audit + account delta (supporté `amount`, `category`, `description`). 
   - B. Reversal + remplacement. 
   - C. Reversal seul. 
   - **Recommandation.** Conserver `correct_transaction`, pas `CREDIT`, `CUSTOMER_REPAYMENT`, `Sale`, `type`, `account`, `occurred`. 
   - **Tests.** amount/category/description, sale-linked, receivable-linked, type/account refusal, closed period, backup, reconstruction. 
7. **Remboursement `CUSTOMER_REPAYMENT`.** `CUSTOMER_REPAYMENT`, `remboursement`, `repay`, `reversal`, `reversal_of_id`, `RepaymentIntegrityError`, `m'a remboursé`, `m'a payé`, `m'a remis`. 
   - Confirmé `CUSTOMER_REPAYMENT` correction + cancellation refusés ; dédié repayment reversal à concevoir si requis. 
   - **Tests.** partial, full, repeated, overdue, `settled`, `partially_paid`, `overpaid`, `reversal`, `original`, `repayments`. 

### D4 — Dépenses, frais Mobile Money, remboursements, catégories

**Statut `NON ARBITRÉ`.** 

1. **Définition « Dépenses ».** `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`, `CREDIT`, `RECEIVABLE`, `EXPENSE remboursement`, `frais`, `commission`. 
   - `expense_total`, `mobile_money_fee_total`, `stock`, `supplier`, `operating`, `total_expenses`, `outflow`, `personal_withdrawal`, `owner`, `inflow`. 
   - Options `EXPENSE+FEES+STOCK+SUPPLIER`, `EXPENSE+FEES`, `EXPENSE only`, `excluded`. 
   - **Recommandation.** KPI séparé `expense_total`, `mobile_money_fee_total`, `stock`, `supplier`, `personal_withdrawal`, `operating`, `total`. 
   - **Modules.** `activity_aggregator`, `business_intelligence`, `weekly`, `advisor`, `assistant`, `frontend`. 
   - **Tests.** `EXPENSE`, `FRAIS`, `STOCK`, `SUPPLIER`, `PERSONAL`, `OWNER`, `TRANSFER`, `RETURN`, `REMBOURSEMENT`, `REVERSAL`. 
2. **Frais Mobile Money / commission.** `frais_mobile_money`, `frais momo`, `frais mobile money`, `frais de retrait mobile money`, `frais de transfert mobile money`, `commission momo`, `commission mobile money`, `frais_retrait`, `frais_transfert`, `frais_vente`, `frais_client`, `frais_fournisseur`, `frais_encaissement`, `frais_paiement`, `frais_transport`, `non catégorisé`, `divers`, `transport`, `loyer`, `electricite`, `eau`, `salaire`, `stock`, `marchandise`, `remboursement`, `credit`, `vente`, `vente_credit`, `approvisionnement`. 
   - Options `EXPENSE`, `FRAIS`, `SUPPLIER`, `INTERNAL_TRANSFER`, `OUT_OF_PERIMETER`, `UNKNOWN`, `FRAIS` separate, `COMMISSION`. 
   - **Frais de transfert** `fsv2`, `exp-13`, Field known_gap. 
   - **Frais déduits du montant reçu vs payés en plus.** `amount_paid`, `inflow`, `receipt`, `fee`, `commission`, `brut`, `net`. 
   - `Flooz`, `TMoney`, `Orange`, `Wave`, `OM`, `Mix`, `momo`, `cash`, `mobile`. 
   - **Recommandation.** No regex `om`, no `_contains_any`, no implicit commission ; human list. 
   - **Tests.** `commission`, `frais`, `frais déduits`, `frais payés`, `brut`, `net`, `transfert`, `retrait`, `dépôt`, `vente`, `fournisseur`, `reversal`. 
3. **Remboursement** `remboursement`, `remboursement_sortant`, `reversal`, `RETURN`, `partial`, `total`. 
   - **Remboursement sortant `EXPENSE`.** 
   - **Remboursement reçu `CUSTOMER_REPAYMENT`.** 
   - **Return** D1. 
4. **Catégorie exacte.** `_detect_category`, `format`, `category`, `non catégorisé`, `divers`, `frais_mobile_money`, `remboursement`, `remboursement_sortant`, `reversal`, `source`. 

### D5 — Dates métier et périodes

**Statut `NON ARBITRÉ`.** `_detect_occurred_at`, `_detect_due`, `explicit_dates_from_text`. 

1. **Date d'effet.** `occurred_at`, `recorded_at`, `created_at`, `sale_date`, `reversal_at`, `corrected_at`, `closed_at`, `due_date`. 
   - `hier`, `avant-hier`, `aujourd'hui`, `demain`, `le X`, `5/12`, `4/12`, `5/12/2026`, `le 5 décembre`, `le 5`, `ce jour`, `cette semaine`, `la semaine passée`, `le mois dernier`, `ce mois`, `aujourdhui`, `aujourd’hui`, `ajd`, `pr`. 
   - `Africa/Lome`, `UTC`, `business_timezone`, `start_of_day`, `end_of_day`, `period`, `format`. 
   - Options `occurred_at`, `recorded_at`, `sale_date`, `reversal_at`, `corrected_at`. 
   - **Recommandation.** `occurred_at`, `recorded_at`, `due`, `reversal_at`, `corrected_at`, `closed_at`, `Africa/Lome`. 
   - **Modules.** `_detect_occurred_at`, `_detect_due`, `_split`, `sale`, `reversal`, `correct`, `report`, `snapshot`, `close`. 
   - **Tests.** `hier`, `aujourd'hui`, `demain`, `invalid`, `future`, `timezone`, `midnight`, `week`, `month`. 
2. **`CREDIT_SALE`.** `due_date`, `without_due_date`, `due`, `due_today`, `overdue`, `settled`, `partial`, `reversal`. 
   - Constat confirmation chat `CREDIT_SALE` sans `due_date`. 
   - Options `due_date explicit`, `due_date inferred`, `due_date absent + diagnostic`, `due_date required`. 
   - **Recommandation.** no inference ; `due_date`, `overdue`, `due_today`, `without_due_date`. 
   - **Tests.** no due, explicit, inferred rejected, `due`, `due_today`, `overdue`, `partial`, `settled`, `reversal`. 
3. **`CUSTOMER_REPAYMENT`.** `occurred_at`, `due_date`, `reversal_at`, `repayments`, `reversal remboursement annulé`, `receivable_history_inconsistent`. 
4. **Retard.** `due < start_of_day`, `due <= now`, `due.date()==today`, `due_today`, `overdue`, `is_overdue`, `close_start`, `start_of_day`. 
   - Constats divergences. 
   - **Tests.** `due`, `due_today`, `overdue`, `without_due_date`, `due_date`, `midnight`, `noon`. 
5. **Legacy `partial`.** read alias `is_open_receivable`, `receivable_remaining`, `partial`, `partially_paid`, not written. Requires measure. 
6. **Correction vs cancel.** `correct_transaction`, `cancel_transaction`, `apply_correction`, `reversal`, `reversal + remplacement`, `occurred_at`, `reversal.occurred_at=now`, `reversal_at`, `corrected_at`. 
7. **Opérations multi-op.** `shared_occurred_at`, `_has_explicit_date`, `_detect`, `propre`, `fragment`, `global`, `demain`, `hier`, `pour`, `clairement`. `demain`, `date invalid`, `future`. 
8. **Sale + stock + period.** `sale_date`, `stock created`, `report`, `daily`, `weekly`, `monthly`, `period`, `timezone`, `closed`. 
9. **Message merchant `Kossi a payé X hier`, `Il a payé X hier et Y aujourd'hui`.** clarification no invented. 

---

## 3. Ce que je recommande, sans appliquer

### Recommandation V2 interne
1. Conserver protections clarification ajoutées ; **pas changer** `EXPENSE→CUSTOMER_REPAYMENT`, `CASH→MOBILE`, `CREDIT→PAID`, `TOTAL→PAID`. 
2. Reuse `Sale` partial payment existant ; test + document `CustomerReceivable` source + `Sale.amount_due` non-rafraîchi. 
3. Fix `Sale.amount_due`, `Sale.amount_paid`, BI `credit`, `amount_due`, `new_credit`, `outstanding` **uniquement après D1** ; proposer test non modifiant. 
4. Si `montant total`, `reste`, `reste dû`, `montant payé`, `paid`, `due`, `total`, `reste à payer` corrections demandées, concevoir **correction syntax précise** + recalcul `total`, `paid`, `due`, `outstanding`, `unit`, `quantity`, `discount` + test. 
5. Si `CUSTOMER_REPAYMENT`, `CREDIT_SALE`, `Sale` corrections demandées, utiliser `receivable_service`, `Sale`, `correct`, `reversal`, `reversal + remplacement`, not `correct_transaction`. 
6. Si `RETURN` demandé, human D1 + D4 + D5 + stock + remboursement + reversal + `partial`, `total`, `return`, `refund`. 
7. Si `MOBILE_MONEY` `FRAIS`, `COMMISSION`, `FRAIS`, `RETRAIT`, `DEPOT`, `TRANSFERT`, human D4. 
8. Si `Voice`, `Mina`, `Gen`, `Éwé`, `French accents`, `transcription`, `WER`, terrain + consent. 

### Recommendation `Kossi`, `Koffi`, `Awa`
- `Kossi a payé`, `Koffi`, `Awa`, `Riz`, `Sacs`, `Pagnes`, `Flooz`, `TMoney`, `cash`, `momo`, `XOF`, `FCFA`. No real. 
- `Koffi`, `Kossi`, `Awa`, `Riz`, `Sacs`, `Pagnes`. `Koffi me doit`, `Koffi m'a remboursé`. 

---

## 4. Conditions de clôture des décisions

- Humain confirme convention + exemple numérique + période + compte + source + impact reversal + correction + stock + test. 
- `D1`, `D4`, `D5`. 
- `SYSCOHADA` si requis. 
- `migration`, `backup`, `retention`, `reconstruction`, `history`, `closes`, `snapshot`, `audit`, `test`, `PostgreSQL`, `restore`. 
- Consent, `PII`, `retention`, `source`, `voice`, `Lomé`, `French`, `Mina`, `Gen`, `Éwé`, `WhatsApp`, `Voice`, `Web`. 
- `F1-F9`, `0038`, PR36 separate. 
- `READY FOR FIELD REASSESSMENT` requires `BLOCKED`, `NEEDS HUMAN DECISIONS` blockers closed. 
- `READY FOR INTERNAL VALIDATION` only internal synthetic. 
- `BLOCKED`, `NEEDS HUMAN DECISIONS`, `READY FOR INTERNAL VALIDATION`, `READY FOR FIELD REASSESSMENT`. 
- `C`, `A`, `B`, `D`. 
- No silent. 
