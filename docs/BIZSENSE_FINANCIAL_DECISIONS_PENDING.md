# BizSense AI — Décisions financières en attente

**Date :** 2026-12-09
**Statut :** human arbitration required. **D1, D4, D5 restent NON arbitrés.**
Aucune convention comptable, nomenclature ou sémantique de dates n'est inventée. Aucun changement silencieux, aucune donnée historique réécrite.

## Ce qui a été vérifié sans arbitrer D1/D4/D5

### Fiabilité déjà démontrée synthétiquement

- `CustomerReceivable.outstanding_amount`, pas `Sale.amount_due`, source reste due.
- `open`, `partially_paid`, `settled`, `partial` legacy read alias ; `partial` non écrit ; incohérent exclu + diagnostic.
- Reversals inversent effets sans double comptage ; ventes, remboursements, dépenses, stock, fournisseur, transfert exclu revenue/depense selon règles existantes ; `reversal_of_id`, `idempotency_key`.
- `cancel_transaction` reversal amount = original amount ; effets inversés ; originale conservée. `correct_transaction` correction simple confirmée : original montant/catégorie/description modifié + `TransactionCorrection` avant/après + audit + ajustement du solde ; type / compte / sale_id / related_receivable_id refusés. Pas `reversal + remplacement`.
- `original_amount`, `outstanding_amount`, `repayments_total`, `repayments_count`, `cash_gap`, snapshot, reconstruction ; `_transaction_impact`, `aggregate_activity`.
- Snapshot convention testée `gross_amount`, `inflow`, `outflow`, `signed` ; ne pas confondre `gross_amount` positif + flux nets.
- Cash / mobile, cash sale, mobile sale, vente à crédit, remboursement, dépense, stock, fournisseur, retrait, apport, transfert.
- `FCFA`, integer ; `MAX_MONEY_AMOUNT`, `price_ambiguous`, ambiguous montant.

### Sources / documents absents

Recherchés refs consultés sans retrouver : `BIZSENSE_FINANCIAL_CONSISTENCY_PLAN.md`, `BIZSENSE_FINANCIAL_DECISIONS.md`, `BIZSENSE_ADVISOR_AUDIT.md`, `SYSCOHADA_PHASE1_FINAL.md`. Ce document **n'est pas** substitution inventée.

---

# D1 — Chiffre d'affaires et retours

## Blocage

Les tests prouvent arithmétique sur mouvements enregistrés ; ils ne prouvent pas quelle **convention commerciale** le pilote doit afficher. D1 reste à trancher : *ventes brutes*, *retours*, *remboursements*, *ventes nettes*, effet reversal sur `sales_total`, `credit`, `inflow`, revenue, rapports, Advisor.

## Questions humaines exactes

1. D1 vise-t-il **CA produits brut / net de retours**, **encaissements**, ou **ventes nettes après reversals** ? Ces concepts sont-ils présentés séparément ou sous un seul libellé ?
2. Un reversal de vente conserve-t-il la vente brute avec sortie inverse (reversal inversant effets) + indicateur retour, ou retire-t-il totalement la vente d'un KPI « ventes nettes » ? Quel KPI s'applique aux `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, reversal `reversal_of_id`, `correct_transaction`, `cancel_transaction`, reversal remboursement ?
3. Retour marchandise remboursé = reversal vente + `EXPENSE` remboursement sortant (`_looks_like_merchant_refund`) ou mécanisme retour dédié hors périmètre ? Quid partiel ?
4. Les remboursements clients `CUSTOMER_REPAYMENT`, reversal remboursement annulé affectent-ils CA ? ils affectent caisse / créance, pas nécessairement CA. Confirmer.
5. Période : reversal dans période courante inverse effet dans période reversal ou période originale ? Quel traitement `reversal_of_prior_period` + clôture `DailyAccountClose`, `FinancialSnapshot`, Advisor, `build_daily_report`, `build_period_report`, `weekly` ?
6. Reversal amount mismatch externe : rejeter, marquer incohérent, recalculer original + reversal ? `cancel_transaction` crée montant égal, mais DB incohérente existante.
7. Nomenclature produit/service/retour/stock, annulations totales/partielles, réduction prix, `TransactionCorrection`, `price_ambiguous`.
8. SYSCOHADA prévu phase 1 ou hors pilote ? Source `SYSCOHADA_PHASE1_FINAL` absent.

## Options à faire arbitrer, pas choix

- **A.** `sales_total` reste cumul des ventes `+1`, reversal `-1`, ajouter `sales_net`, `returns`, `sales_gross`.
- **B.** `sales_total` = net après reversal, ajouter `sales_gross`, `returns`.
- **C.** CA = encaissement réel, à ne pas mélanger CA et trésorerie.

Recommandation *technique non arbitrée* : exposer indicateurs séparés si possible, sans changer `sales_total`. Ce n'est pas décision métier.

---

# D4 — Dépenses et commissions Mobile Money

## Blocage

Code contient `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `INTERNAL_TRANSFER`, `frais_mobile_money`, `mobile_money_fee_total`, `MOBILE_MONEY_FEE_CATEGORIES`, `is_mobile_money_fee`, `_looks_like_merchant_refund`, `remboursement_sortant`, `retour_vente`. Ces classifications techniques ne prouvent pas nomenclature définitive ni compte cible.

## Questions humaines exactes

1. Catégorie exacte `frais_mobile_money`, `frais_momo`, `frais de retrait mobile money`, `frais de transfert mobile money`, `commission momo`, `commission mobile money`, `frais_transfert`, `frais_retrait`, `frais_encaissement`, `frais_paiement`, `frais_vente`, `frais_client`, `frais_fournisseur`, `frais_retrait` ?
2. `EXPENSE` vs `SUPPLIER_PAYMENT` vs `PERSONAL_WITHDRAWAL` vs `INTERNAL_TRANSFER` vs `OWNER_CONTRIBUTION` vs `CASH_BALANCE_DECLARATION` / `MOBILE_MONEY_BALANCE_DECLARATION` pour commission envoyée/reçue, frais retrait, frais transfert, frais envoi, frais dépôt, frais vente, frais fournisseur, frais transport ?
3. Catégorie `non catégorisé`, `divers`, `transport`, `loyer`, `electricite`, `eau`, `salaire`, `stock`, `marchandise`, `remboursement_client`, `remboursement_sortant`, `retour_vente`, `credit`, `vente`, `vente_credit`, `approvisionnement`.
4. Commission Mobile Money incluse dépense exploitation, séparée, exclue temporairement ? Frais mobile money débités séparément vs déduits du montant reçu ?
5. Quels fournisseurs `momo`, `flooz`, `tmoney`, `wave`, `orange money`, `mix by yas`, `om`, `cash`, `mobile money` en tire-on règles ou clarification ?
6. Reversal commission annulée inverse commission seule, commission + transfert original, ou correction séparée ? Quel statut `settled`, reversal incohérent ?
7. SYSCOHADA ou nomenclature interne + D1 convention comptable ? Source D4 original introuvable.

## Options à arbitrer

- `frais_mobile_money` séparée + `expense_total`, `mobile_money_fee_total`, `operating` + `frais_mobile_money`, + `total_expenses`.
- Commission = `EXPENSE` catégorisée `frais_mobile_money`.
- Commission = `SUPPLIER_PAYMENT` ou `INTERNAL_TRANSFER`.
- Commission hors périmètre pilote + donnée manquante.

Recommandation *non arbitrée* : conserver `frais_mobile_money` séparée techniquement si disponible, `non mesuré` si source absente.

---

# D5 — Dates et échéances

## Blocage

Techniques `occurred_at`, `created_at`, `updated_at`, `sale_date`, `due_date`, `report_date`, `period`, `Africa/Lome`, `_detect_occurred_at`, `_NUMERIC_DATE_RE`, `_MONTH_DATE_RE`, `_has_explicit_date`, `_comparison_pair`, `_start_of_day`, `_end_of_day`, `start_of_day`, `end_of_day`, `as_utc`. Règles *existantes non modifiées* ne prouvent pas arbitrage métier D5.

**Fix technique non sémantique** : `_receivables_summary` normalise SQLite naive / Postgres aware `as_utc`, sans changer quelle date est comparée. `due_date` vs `occurred_at`.

## Questions humaines exactes

1. Quelle date fait foi transaction `occurred_at`, `created_at`, `sale_date`, `receivable.created_at`, `due_date`, `updated_at`, `last_verified_at`, `closed_at`, `declared_at`, `reversal.occurred_at` ?
2. Une date `hier`, `avant-hier`, `aujourd'hui`, `demain`, `le 5 décembre`, `5/12`, `4/12`, `5/12/2026`, `le 5`, `ce jour`, `cette semaine`, `la semaine passée`, `le mois dernier`, `ce mois`, `aujourdhui`, `aujourd’hui`, `ajd`, `pr` = date d'effet, date de saisie, date de paiement, date de livraison ?
3. Date invalide `32/13`, `29/02` année invalide, `1er`, mois accentués, dates futures : rejeter vs clarifier vs date du jour ? `_detect_occurred_at`, `_date_question`.
4. Fuseau `Africa/Lome`, UTC stockage, `business_timezone`, `business_now`, `start_of_day`, `end_of_day`, `_start_of_day` UTC existing `assistant_insights`, business-local vs UTC, report bounds.
5. Opération sans date : `occurred_at=now`, clarification, hériter `shared_occurred_at`, rejeter ? Message entier `Hier...` propagation aux fragments sans date propre ; date propre prioritaire.
6. `CREDIT_SALE` vente à crédit `occurred_at` vs `due_date` ; `due_date` explicite / inférée / absente / `sans échéance`. `CUSTOMER_REPAYMENT` `related_receivable_id`, remboursement `occurred_at`, `receivable.due_date`, outstanding.
7. Retard = `due_date < now`, `due_date <= start_of_day`, `due_date.date() == today`, business date, UTC date, `is_overdue`, `due_today`, `overdue`, `without_due_date`, `due_date` overlap. **D5 not resolved by `as_utc`.**
8. `due_today`, `overdue`, `due_date` legacy + canonical, reversal remboursement annulé, `repayments_after`, `receivable_history_inconsistent`.
9. Reversal `occurred_at=now` vs original `occurred_at`, insertion in période courante / clôture passée `close_date`, `period_start`, `period_end`, `DailyAccountClose`, `FinancialSnapshot`, reconstruction `repayments_after`.
10. Correction simple `TransactionCorrection`, `cancel_transaction`. `correct_transaction` peut changer montant/catégorie/description, pas `occurred_at`, pas type/compte. Date originale à conserver / corriger ; annulation `reversal.occurred_at=now` ; reversal + remplacement éventuel vs correction in place restent **options D5**, pas comportement `correct_transaction`.
11. Sale `sale_date`, stock `created_at`, transaction `occurred_at`, daily + weekly + monthly + `business_today`, clôture.

## Options à arbitrer

- Date d'effet `occurred_at` + `recorded_at` séparés + `due_date`.
- **Option D5, pas comportement actuel :** certaines corrections pourraient créer reversal + remplacement date originale / date correction / date du jour. `correct_transaction` actuel conserve `occurred_at` + audit + ajustement ; `cancel_transaction` crée reversal + reversal_at.
- Période close nécessite reversal en période courante pour reconstitution historique (projet le fait déjà en partie) vs période originale interdite clôture immuable.

Recommandation *non arbitrée* : conserver `occurred_at`, `recorded_at`, `due_date`, `reversal_at`, `corrected_at`, `closed_at`, `business timezone`. Pas convention silencieuse.

---

# Conditions de clôture

- Humain confirme D1, D4, D5 avec exemples + période + compte + source + impact reversal + test.
- Source financière précise + convention SYSCOHADA si nécessaire, pas `SYSCOHADA_PHASE1_FINAL` absent.
- Migration + reconciliation + historique + clôtures + backup + test synthétique + pilote avant extension rapports.
- Sans arbitrage, réponses `non mesuré`, `donnée manquante`, `à arbitrer`, pas chiffre inventé.
