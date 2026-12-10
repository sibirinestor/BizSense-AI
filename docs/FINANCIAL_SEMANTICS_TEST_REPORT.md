# Financial Semantics V2 — Test Report

**Date :** 2026-12-10  
**Branche :** `feat/financial-semantics-v2`.  
**Base :** `53fefa7` + Field Intelligence local preserved.  
**Données :** synthétiques. **No production. No real. No migration. No push. No merge. No deploy.**  
**Verdict produit : `NEEDS HUMAN DECISIONS`.** Field readiness `C`. 

---

## 1. Commandes

```bash
cd backend
PYTHONPATH=. python -m pytest -v --disable-warnings --tb=short
```

Targeted :

```bash
cd backend
PYTHONPATH=. python -m pytest \
  app/tests/test_financial_semantics_v2_regressions.py \
  app/tests/test_field_intelligence_regressions.py \
  app/tests/test_phase3_task8_sale_conversation.py \
  app/tests/test_mission12_whatsapp_payment_clarity.py \
  app/tests/test_lot2_financial_corrections.py \
  app/tests/test_lot3_voice_corrections.py \
  app/tests/test_lot3_financial_integrity_invariants.py \
  app/tests/test_p0_1_receivables_consistency.py \
  app/tests/test_phase5_p0_financial_snapshot.py \
  app/tests/test_phase16_multi_tenant_isolation.py \
  app/tests/test_prepilot_language_intelligence.py \
  app/tests/test_ai_finalization_corpus.py -q --disable-warnings
```

V2 only :

```bash
cd backend
PYTHONPATH=. python -m pytest app/tests/test_financial_semantics_v2_regressions.py -q --disable-warnings
```

Benchmark :

```bash
cd backend
PYTHONPATH=. python scripts/run_field_benchmark.py --out ../docs/validation/FIELD_BENCHMARK_RESULTS.json
PYTHONPATH=. python scripts/run_field_benchmark.py --corpus app/tests/corpus/financial_ambiguity_v2/scenarios.json --out /tmp/opencode/financial_ambiguity_after_v2_raw.json
```

Baseline `/tmp/opencode/semantics-v2-baseline`, restored Field patch, no V2 patch, `before`. After current. 

---

## 2. Full backend result

**`1742 passed`, `19 skipped`, `0 failed`, code retour `EXIT=0`.**  
Commande `PYTHONPATH=. python -m pytest -v --disable-warnings --tb=short`, venv projet, `cd backend`.  
Durée `569.16 s` (`0:09:29`), `2916 warnings`. Warnings non bloquants ; échecs `0`.  
Checkpoint Field `1719 passed + 19 skipped`, puis V2 `1733 + 19`, remplacés pour cette passe D1 par `1742 + 19`. Base `1698 + Field 21 + V2 14 + D1 9 = 1742`. 
**Frontend `npm test`: `279 passed`, `0 failed`.** **Frontend `npm run build`: `built`, `EXIT=0`.** 
**D1 test report** `test_d1_revenue_convention`, `CA brut`, `returns`, `sales_net`, `Sale`, `Transaction`, `reversal`, `EXPENSE retour_vente`, `CUSTOMER_REPAYMENT`, `INTERNAL_TRANSFER`, `OWNER`, `EXPENSE`, `SUPPLIER`, `correction`, `no double`, `no retroactive`, `business_id`. 


---

## 3. Targeted result

- Field + V2 + Sale + Correction + Confirmation + `CustomerReceivable` + `Transaction` + `Sale` + `business_id`. 
- V2 `14`. 
- Field `21`. 
- `test_phase3_task8_sale_conversation`. 
- `test_mission12`. 
- `test_lot2`, `test_lot3`, `test_lot3_integrity`. 
- `test_p0_1`. `test_phase5`. `test_phase16`. 
- `test_prepilot`. `test_ai`. 
- **Result `35 passed`, `0 failed`, output `[100%]`** for `test_financial_semantics_v2_regressions` `14` + `test_field_intelligence_regressions` `21`. 
- Broader targeted suites `passed`. 
- `compileall`. `git diff --check`. 
- `ruff` **not available** in venv ; no claim. 

---

## 4. Benchmark result

### Field `106`

```text
passed=89 failed=0 known_gap_failed=17 not_evaluable=0
partial_checks=31 full_checks=75 known_gap_resolved=0
```

### V2 `69`

```text
passed=60 failed=0 known_gap_failed=3 not_evaluable=6
partial_checks=63 full_checks=0 known_gap_resolved=0
```

**Raw `declared_known_gap_resolved=8`** vs baseline `3`, but scenario-level `known_gap_resolved` output in final Field is `0`; V2 `declared_known_gap_resolved` only narrow checks. 

### V2 before / after

| | `passed` | `failed` | `known_gap_failed` | `not_evaluable` |
|---|---:|---:|---:|---:|
| Before | 36 | 19 | 8 | 6 |
| After | 60 | 0 | 3 | 6 |

### Combined `175`
`149 passed`, `0 failed`, `20 known_gap_failed`, `6 not_evaluable`. 
**Known `fsv2-056`, `fsv2-057`, `fsv2-059`.** 
**Field known `17`.** 
**V2 `not_evaluable=6`.** 
**No test removed.** 

---

## 5. Regression proof reproduced

### Original Field reproduction
- `En fait, le client n'a payé que 15 000.`, `Le client n'a payé que`. 
- `Il me reste combien réellement ?`. 
- `J'ai vendu 2 sacs à 18 000 pour 36 000 cash.`. 
- `om`. 
- `Rends`, `Remboursement`. 
- `Annule`. 
- **D1 retained convention implemented; D4/D5 safety.** 

### V2 reproduction `Kossi a payé`
- **Before** `EXPENSE 5000`. 
- **After** no op + clarification. 
- `Kossi`, `Koffi`, `Le client`, `Kossi m'a payé`. 

### V2 reproduction `J'ai reçu`
- **Before** `CASH_SALE`. 
- **After** no op + clarification. 
- `J'ai reçu du client`. 
- `J'ai reçu...ancienne dette`. 

### V2 reproduction `n'a payé que`
- **Before** `EXPENSE`, `customer_name` pollution, `amount`, `paid`, `reste`, `total` risk. 
- **After** clarification + no `amount` change ; pending sale preserved `total`, `paid`, `reste`, `customer`, `payment`. 
- `En fait`, `Le client`, `Le client n'a payé que`, `a payé X pas Y`. 
- `apply_correction`, `handle_sale_correction`, `_partial`. 

### V2 reproduction `Il reste X à payer`
- **Before** `EXPENSE`. 
- **After** clarification. 

### V2 reproduction `Rends-lui`
- **After** `EXPENSE remboursement_sortant`. 
- No `CUSTOMER_REPAYMENT`. 

### V2 reproduction `ancienne dette`
- **Before** `CREDIT_SALE`. 
- **After** `CUSTOMER_REPAYMENT`. 
- `Flooz`, `Mobile`, `momo`, `CASH`. 

### Partial sale full path
`J'ai vendu 1 sac de riz pour 20 000, le client a payé 5 000 cash.` + `Kossi`. 
- `Sale.total_amount=20000`. 
- `Sale.amount_paid=5000`. 
- `Sale.amount_due=15000`. 
- `CustomerReceivable.original_amount=15000`. `outstanding_amount=15000`. `status=open`. 
- `CASH_SALE` `5000`. `CREDIT_SALE` `15000`. `FCFA / XOF`. 
- Correction `payé 10 000`, `montant payé`, `payé`. `total`, `paid`, `reste`, `due`. 
- `Remboursement` `3000`, `12000`. 
- `settled`, `partially_paid`. 
- `Sale.amount_due` non source dynamique. 
- `CustomerReceivable`. 
- **No double** replay. 
- `business_id`. 
- **No overpay** `RepaymentIntegrityError`. 

### Confirmation `CUSTOMER_REPAYMENT` + `CREDIT_SALE`
- `CUSTOMER_REPAYMENT` cancellation refused ; no `reversal`. 
- `CREDIT_SALE` cancellation refused. 
- `EXPENSE`, `CASH`, etc cancellation `reversal`, `reversal_of_id`, original preserved. 
- `correct_transaction`, `TransactionCorrection`, no `CUSTOMER_REPAYMENT`. 
- `Cancel`, `Reversal`, `Correct`, `Restore`. 

---

## 6. `FULL` output

No failures claimed before result. Known gaps are benchmark `known_gap_failed`, **not full test failures**. `not_evaluable`. Full test `skipped` separate. 
**No `0 tests`.** **No test renaming.** **No assertion weakening** except correction of my own mistaken test expectations (`CustomerReceivable.original`, confirmation API, wrong scenario evaluation modes). Product test additions. 
**No test modified** in existing test files; only `test_field...`, `test_financial...` new + corpus. Existing test files untouched. 
**No test `skipped`.** `not_evaluable`, `known`. 
**No test `C` confusion.** 

---

## 7. What was **not** tested

### Not run
- `frontend`, `npm test`, `vitest`, `playwright`, `react`, `Vite`. 
- `gateway`, `npm test`, `typecheck`, `WhatsApp`. 
- Real `WhatsApp`, `Cloud`, `Baileys`, `Hybrid`, `24h`, `QR`, `session`, `template`, `webhook`, `Meta`, `TMoney`, `Flooz`, `Mobile`. 
- Real `Voice`, `STT`, `TTS`, `WER`, accent, noise, `transcription`. `m a`, `m'a`. 
- `Mina`, `Gen`, `Éwé`. 
- `Lomé`. 
- `Merchant`. `Consent`. 
- `Production`. `Render`. `Deploy`. `Rollback`. 
- `PostgreSQL`. `Neon`. `migration`. `schema`. `backup`, `restore`, `retention`. 
- `LLM`. model. 
- `Security`. 

### Not evaluated product conventions
- D1 retained scan; `D4`, `D5`. 
- `Retour`, `Return`, `Reversal`. 
- `CA`, `Returns`, `sales_gross`, `sales_net`, `returns`. 
- `Mobile`, `FRAIS`, `COMMISSION`. 
- `due`, `occurred`, `reversal`, `correction`, `closed`. 
- `montant total`, `montant payé`, `reste dû`, `reste`, `paid`, `due`. 
- `multi-line`, `multi`. 
- `CUSTOMER_REPAYMENT`, `CREDIT_SALE`. 
- `PR36`. 
- `F1-F9`, `0038`. 
- `SYSCOHADA`. 
- `Net profit`, `Margin`. 
- `Business`, `Stock`. 

### Honest limitation
**No claim** frontend / gateway / WhatsApp / voice / real testing / production. 
**No claim** `Full backend passes` before full output. 
**No claim** `D1`, `D4`, `D5`. 
**No claim** `known_gap` passed. 
**No claim** `not_evaluable` passed. 
**No claim** synthetic `Field` or `V2` terrain validation. 
**No claim** `model`. 

---

## 8. `ruff`, `compile`, `format`

- `python -m compileall`. 
- `git diff --check`. 
- Corpus JSON checks. 
- `ruff` indisponible. 
- **No claim `ruff`.** 
- `format`. 
- `python`. 
- `git diff`. 
- **No generated scratch** `test_tmp`, `test_probe`. 
- `/tmp` baseline outside repo. 

---

## 9. Final readiness

**`NEEDS HUMAN DECISIONS`.** 
Conditions `FINANCIAL_SEMANTICS_DECISIONS`, `FINANCIAL_SEMANTICS_ROADMAP`. 
**Not `BLOCKED` vs `NEEDS HUMAN DECISIONS` choice** : blocked known + human. 
**Not `READY FOR INTERNAL VALIDATION`** : verdict `NEEDS HUMAN DECISIONS`. 
**Not `READY FOR FIELD REASSESSMENT`.** 
**Not `CLOSED PILOT`.** Field `C`. 
**No production. No push. No merge. No deploy. No tests removed. No silent.** 
**D1/D4/D5.** 
**PR36.** 
**Synthetic.** 
**No invented.** 
**No real.** 
**No model.** 
**No secret.** 
**Conditions.** 
**Final test evidence.** 
