# Financial Semantics V2 — Roadmap

**Date :** 2026-12-10  
**Verdict : `NEEDS HUMAN DECISIONS`.**  
**Field readiness : C.** **Closed-pilot readiness blocked.**  
**D1 applied per retained convention. D4/D5 not applied. No production. No push. No merge. No deploy. No migration. No real data.**  
**No test removed. No synthetic validation claimed as terrain.** 

---

## 1. Ce qui a été livré

### Source minimal
1. `backend/app/services/transaction_extraction.py`. 
2. `backend/app/services/confirmation_service.py`. 
3. `backend/app/services/sale_conversation_service.py`. 
4. **Carry Field** `backend/app/ai/sale_extraction.py`, `backend/app/services/assistant_insights.py`, `backend/app/services/message_processor.py`. 
5. Tests `backend/app/tests/test_financial_semantics_v2_regressions.py`, `backend/app/tests/test_field_intelligence_regressions.py`. 
6. Corpus `backend/app/tests/corpus/financial_ambiguity_v2/scenarios.json`. 
7. Runner existing `backend/scripts/run_field_benchmark.py`. 
8. Results `docs/validation/FINANCIAL_AMBIGUITY_V2_RESULTS.json`, `docs/validation/FIELD_BENCHMARK_RESULTS.json`. 

### Six Field docs preserved + Field output
- `docs/BIZSENSE_FIELD_READINESS_AUDIT.md`. 
- `docs/BIZSENSE_FIELD_CONVERSATIONAL.md`. 
- `docs/BIZSENSE_FIELD_FINANCIAL_INTEGRITY.md`. 
- `docs/BIZSENSE_FIELD_CHANNELS_UX.md`. 
- `docs/BIZSENSE_FIELD_BENCHMARK.md`. 
- `docs/BIZSENSE_FIELD_ROADMAP.md`. 
No Field scenario removed ; `106` + `69`. 

### Five V2 docs
- `docs/FINANCIAL_SEMANTICS_AUDIT.md`. 
- `docs/FINANCIAL_SEMANTICS_DECISIONS.md`. 
- `docs/FINANCIAL_AMBIGUITY_BENCHMARK.md`. 
- `docs/FINANCIAL_SEMANTICS_TEST_REPORT.md`. 
- `docs/FINANCIAL_SEMANTICS_ROADMAP.md`. 

---

## 2. Baseline / after mesurés

### Original Field 106
`before V2 passed=89 known_gap_failed=17 failed=0 not_evaluable=0`.  
`after V2 passed=89 known_gap_failed=17 failed=0 not_evaluable=0`. 

### V2 69 corrected corpus
`before passed=36 failed=19 known_gap_failed=8 not_evaluable=6`.  
`after passed=60 failed=0 known_gap_failed=3 not_evaluable=6`.  
`delta passed=+24 failed=-19 known_gap_failed=-5 not_evaluable=0`. 
`declared_known_gap_resolved` `3→8`, **narrow checks only**. 
**No artificial score** ; `partial`, `known`, `not_evaluable`. 
### Combined
`passed=149`, `known_gap_failed=20`, `failed=0`, `not_evaluable=6`, `total=175`. 
### Regression
`test_financial_semantics_v2_regressions` `14`. `test_field_intelligence_regressions` `21`. 
### Full backend
**`1742 passed`, `19 skipped`, `0 failed`, `EXIT=0`.** Field `1719 + V2 14 + D1 9`; base `1698 + Field 21 + V2 14 + D1 9`. Frontend `279 passed`. Build `EXIT=0`. Details `FINANCIAL_SEMANTICS_TEST_REPORT`. 

---

## 3. Ce qui est **Corrigé**, **Déjà supporté**, **Reste**, **Non testé**, **Non évaluable**

### `CORRIGÉ`
- `Kossi`, `Koffi`, `Le client`, `Kossi m'a payé`, `Kossi m a paye`. 
- `J'ai reçu du client`, `J'ai reçu de la cliente`, `J'ai reçu d'un client`, `J'ai reçu d'une cliente`, `J'ai recu`. 
- `J'ai reçu pour ancienne dette`. 
- `Le client n'a payé que`, `a payé une partie`, `a payé X pas Y`, `a payé X non Y`, `n'a payed que`, pending transaction + Sale. 
- `Il reste X à payer`. 
- `Rends-lui`, `Rends lui`. 
- `m a`. 
- Field `om`, `remboursement`, `solde`, `stock`, `annulation`, `total`, etc. 

### `DÉJÀ SUPPORTÉ`
- `Sale` partial `total + paid + reste`, `CREDIT_SALE`, `CASH` / `MOBILE`, `CustomerReceivable`. 
- `CUSTOMER_REPAYMENT`, `Remboursement`, `Rendu`, `Retour`, `Remboursement partial`, `Remboursement total`. 
- `Koffi me doit`, `Koffi me doit encore`, `Le client me doit encore`, `Koffi`, `Koffi`. 
- `montant payé`, `payé`, `Payé`, `montant`, `unit`, `price`, `quantity`, `client`. 
- `Correction`, `Cancel`, `Reversal`, `Correct`, `Restore`, `Audit`. 

### `RESTE`
- `fsv2-056`, `fsv2-057`, `fsv2-059`, original `known`. 
- `montant total`, `reste`, `reste dû`, `Le total X pas Y`, `montant payé`, etc `not_evaluable` or `not implemented`. 
- `Kossi a payé`, `J'ai reçu` no context solved **clarification**, not automatic correct financial event. 
- `La cliente Awa a payé X sur Y`. 
- multi-op. 
- `CUSTOMER_REPAYMENT`, `CREDIT_SALE`, `Sale`, `SaleLine`, `Retour`. 
- `MOBILE`, `FRAIS`, `COMMISSION`. 

### `NON TESTÉ`
- Real `PostgreSQL`, `Production`, `Render`, `Neon`, `Render`, `Docker`. 
- Real `WhatsApp`, `Voice`, `Web`, `Meta`, `Baileys`, `Cloud`, `24h`, `template`. 
- Frontend + gateway. 
- Real `LLM`, `STT`, `TTS`, `WER`. 
- `Mina`, `Gen`, `Éwé`. 
- Lomé field + consent. 

### `NON ÉVALUABLE`
- V2 `not_evaluable` `6`. 
- `full_checks=0`, `partial`. 
- `conditions humaines`, `D1`, `D4`, `D5`. 
- `Retour`, `Correction`, `Remboursement`. 

### `DÉCISIONS HUMAINES`
- D1 satisfied; D4/D5. 
- PR36. 
- `montant`, `montant payé`, `montant total`, `reste`, `due`, `paid`, `total`. 
- `Retour`, `Frais`, `Commission`, `Mobile`, `Remboursement`. 
- Source + convention + period + reversal + tests. 

---

## 4. Phase 0 — contrôle + human review

1. `git diff`, `git status`, test report. 
2. Review known `fsv2-056`, `fsv2-057`, `fsv2-059`, Field known `17`, V2 known `3`. 
3. Review no test removed ; corpus `106` + `69`. 
4. Review no source `D1`, `D4`, `D5`, `migration`, `schema`, `model`, `provider`, `secret`, `production`. 
5. Review **clarifications** not accidentally auto choose. 
6. Review **Confirmation** no pending leak. `_CLIENT_PARTIAL`, `_CLIENT_PAID`, `_CLIENT_PAID_CORRECTION`, `_partial`. 
7. Review **CustomerReceivable** `Sale.amount_due`. 
8. Review **Money** no `0`, no `-`, no invented. 
9. Review **Rends-lui** D1. 
10. Review **Returns** D1. 
11. Review **Format** `XOF`, `FCFA`, integer. 
12. Review **`m a`** only conservative normalization. 

## Phase 1 — corriger les reproductions critiques restantes

### Paiement sans contexte
- `Kossi`, `Koffi`, `Awa`. 
- `Kossi a payé`, `Kossi m'a payé`, `J'ai reçu`, `Le client a payé`, `Kossi`, `Le client`. 
- **Condition** `vente`, `remboursement`, `paiement partiel`, `dette`, `sa dette`, `me doit`, `ancienne dette`, `pour quoi`, `client`, `fournisseur`. 
- **Tests** no expense / no sale / no repayment ; forbidden `N'a`. 

### Paiement partiel
- `total`, `paid`, `reste`, `due`, `outstanding`. 
- `Le client n'a payé que`, `a payé une partie`, `a payé X pas Y`, `La vente X, paid Y`, `J'ai vendu X paid Y`, `Le client me doit`, `reste`. 
- `n'a payé que` protect + clarify ; `Sale` + `CREDIT`. 
- `CUSTOMER_REPAYMENT`, `CREDIT_SALE`. 
- `La cliente Awa`. 
- no `amount_paid`, `amount_due`, `outstanding`, `original`, `repayments`, `due_date`. 
- `Remboursement partial`, `Remboursement total`, `replay`, `overpay`, `overdue`, `due`. 

### Corrections
- `montant`, `montant total`, `montant payé`, `reste`, `reste dû`, `paid`, `due`, `total`, `unit`, `price`, `quantity`, `discount`. 
- `Le total est X pas Y`, `montant total X`, `total X`, `Le client a payé X pas Y`, `a payé X pas Y`. 
- `n'a payé que`, `a payé une partie`. 
- `Correction total vs paid`. 
- `CUSTOMER_REPAYMENT`, `CREDIT_SALE`. 
- `Confirmed`, `reversal`, `reversal + remplacement`, `audit`. 

### Multi-op
- `et`, `puis`, `ensuite`, `;`, `,`, `tout cash`, `chacun`, `total`, `paid`, `reste`, `client`, `product`. 
- `multi-line`. 
- `Kossi`, `Koffi`, `Awa`. 
- `sale`, `expense`, `repayment`, `return`, `transfer`. 

### Retour
- `Return`, `Retour`, `Reversal`, `Remboursement`. 
- `Returns`, `Retours`, `Partial`, `Total`, `Stock`, `Revenue`, `Expense`. 

### Mobile Money
- `Flooz`, `TMoney`, `Orange`, `Wave`, `OM`, `Mix`, `momo`, `cash`, `caisse`. 
- `Frais`, `Commission`, `Frais de transfert`, `Frais de retrait`, `Frais Mobile`, `Frais déduits`. 
- `Deposit`, `Withdrawal`. 

### Voice
- `m a`, `m'a`, accents, `recu`, `rembourse`, `remboursé`. 
- `mille`, `k`, `X`, `FCFA`, `XOF`. 

## Phase 2 — `CustomerReceivable` source + sale consistency **after D1**

- `CustomerReceivable`, `Sale`, `Sale.amount_due`, `Sale.amount_paid`, `Sale.total`, `Sale.total_amount`, `amount`, `reste`, `due`, `paid`, `format`. 
- `Sale.amount_due` not refreshed after `CUSTOMER_REPAYMENT`. `Sale.amount_paid`. 
- `CustomerReceivable` original = credit part. 
- `Sale` vs `Transaction` BI. 
- `amount_due`, `credit`, `new_credit`, `repayments`, `outstanding`. 
- `Sale`, `BI`, `Advisor`, `weekly`, `snapshot`. 
- No silent. 

## Phase 3 — human arbitration

### D1
`options` `CA`, `CA gross`, `return`, `reversal`, `net`, `credit`, `receipt`, `source`, `period`, `correction`, `cancel`. 
### D4
`options` `EXPENSE`, `FRAIS`, `COMMISSION`, `SUPPLIER`, `TRANSFER`, `PERSONAL`, `REMBOURSEMENT`, `RETURN`, `UNKNOWN`. `Frais`. 
### D5
`options` `occurred_at`, `recorded_at`, `due`, `reversal`, `corrected`, `closed`, `period`, `timezone`. 
### Schema
only after human + `migration`, `backup`, `retention`, `restore`, `reconstruction`, `closes`, `test`, `audit`. 

## Phase 4 — Full verification

**Targeted** `test_financial`, `test_field`, `test_phase`, `test_lot`, `test_p0`, `test_mission`, `test_prepilot`. 
**Full backend** `pytest`. 
**Field benchmark** `106`. **V2** `69`. 
**Frontend** if touched. **Gateway** if touched. **WhatsApp** if real + consent. 
**Voice** if real + consent + `WER`. 
**PostgreSQL**. 
**Security `business_id`.** 
**No claim** unrun. 

## Phase 5 — `READY FOR FIELD REASSESSMENT` conditions

1. `BLOCKED`, `NEEDS HUMAN DECISIONS` closed. 
2. `D1`, `D4`, `D5`. 
3. `fsv2-056`, `fsv2-057`, `fsv2-059`, Field known relevant. 
4. `not_evaluable`, `partial`. 
5. full backend + Field + V2. 
6. no critical financial / isolation / unconfirmed write. 

## Phase 6 — `READY FOR INTERNAL VALIDATION`, not field

Requires full synthetic + test + human review ; **not** `READY FOR FIELD`. 

## Phase 7 — `READY FOR FIELD REASSESSMENT`

Requires `READY FOR INTERNAL VALIDATION`, terrain conditions. 

## Phase 8 — Conditions first closed pilot

1. `READY FOR FIELD REASSESSMENT`. 
2. `French`, `Lomé`, `accents`, `oral`, `voice`, `Mina`, `Gen`, `Éwé`. 
3. `Merchant`, `Consent`, `Pilot`, `Data`, `Retention`, `PII`. 
4. `WhatsApp`, `Voice`, `Web`, `Dashboard`. 
5. `business_id`. 
6. `PostgreSQL`, `Backup`, `Restore`, `Monitoring`, `Rate`, `Cost`. 
7. `Production`, `Deploy`, `Rollback`, `Audit`, `Human`. 
8. `No production` this mission. 
9. `PR36`. 
10. `F1-F9`, `0038`. 

## Phase 9 — Business Memory PR36

**No merge.** Requires `origin/audit/business-memory`, `audit/pr36-prepilot-rebase`, `F1`, `F2`, `F3`, `F4`, `F5`, `F6`, `F7`, `F8`, `F9`, `0038_business_memory_facts`, `migration`, `PostgreSQL`, `backup`, `retention`, `consent`, `retrieval`, `business_id`, `security`, `tests`, `human`. 

## Phase 10 — Traceability

**`Financial Semantics V2`** `FINANCIAL_SEMANTICS_AUDIT`, `FINANCIAL_SEMANTICS_DECISIONS`, `FINANCIAL_AMBIGUITY_BENCHMARK`, `FINANCIAL_SEMANTICS_TEST_REPORT`, `FINANCIAL_SEMANTICS_ROADMAP`. 
**Corpus** `field_benchmark` `106`, `financial_ambiguity_v2` `69`. 
**Tests** `test_financial`, `test_field`, `test_*`. 
**Source** `transaction_extraction`, `confirmation_service`, `sale_conversation_service`. 
**Unchanged** `D1`, `D4`, `D5`. 
**Final** `NEEDS HUMAN DECISIONS`. 
**No real**. 
**No push / merge / deploy.** 
**No secrets.** 
**No invented.** 
**Conditions.** 
**Roadmap.** 
**Synthetic.** 
**Honest.** 
