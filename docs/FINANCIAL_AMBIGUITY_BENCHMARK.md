# Financial Ambiguity Benchmark — Financial Semantics V2

**Date :** 2026-12-10  
**Corpus :** `backend/app/tests/corpus/financial_ambiguity_v2/scenarios.json`  
**Nouveaux scénarios :** **69**. **Corpus Field conservé : 106. Total combiné : 175.**  
**Tout est synthétique.** Aucune donnée réelle, aucun commerçant contacté, aucune validation production.  
**`known_gap_failed` n'est pas `passed`. `not_evaluable` n'est pas `passed`. `known_gap_resolved` signifie contrôle partiel, pas fermeture totale.**  
**Aucun test Field retiré.** **Corpus Field 89 + 17 + 0 + 0 stable.** 

---

## 1. Commandes

```bash
cd backend
PYTHONPATH=. python scripts/run_field_benchmark.py \
  --corpus app/tests/corpus/financial_ambiguity_v2/scenarios.json \
  --out ../docs/validation/FINANCIAL_AMBIGUITY_V2_RESULTS.json
```

Field :

```bash
cd backend
PYTHONPATH=. python scripts/run_field_benchmark.py \
  --out ../docs/validation/FIELD_BENCHMARK_RESULTS.json
```

Conversationnel V2 :

```bash
cd backend
PYTHONPATH=. python -m pytest app/tests/test_financial_semantics_v2_regressions.py -q
```

Full backend :

```bash
cd backend
PYTHONPATH=. python -m pytest -q --disable-warnings
```

---

## 2. Schéma

Schéma Field conservé + extra `voice_transcribed`. Par scénario :

```text
id
category
negative
business_situation
message
expected_intent
expected_information
ambiguities
expected_behavior
ideal_response
expected_backend_operation
forbidden_errors
severity
evaluation
known_gap
partial_evaluation
voice_transcribed
```

- `id` `fsv2-001`…`fsv2-069`. 
- `category`. 
- `message`. 
- `expected_intent`. 
- `expected_information`. 
- `ambiguities`. 
- `expected_behavior`. 
- `ideal_response`. 
- `expected_backend_operation`. 
- `forbidden_errors`. 
- `severity`. 
- `evaluation`. 
- `known_gap`. 
- `partial_evaluation`. 
- `synthetic_only`. 
- `disclaimer`. 

**`expected_information`.** `total`, `paid`, `reste`, `due`, `outstanding`, `original`, `amount`, `montant`, `unit`, `price`, `quantity`, `client`, `supplier`, `customer`, `Koffi`, `Kossi`, `Awa`, `Riz`, `Sacs`, `Pagnes`, `Flooz`, `TMoney`, `cash`, `momo`, `Mobile`, `FCFA`, `XOF`, `format`, `occurred_at`, `due_date`. No invented. 

**`evaluation`.** `mode=extractor`, `mode=routing`, `mode=not_evaluable`. `operations`, `amount`, `type`, `payment`, `customer`, `supplier`, `clarification`, `clarification_contains`, `clarification_required`, `error`, `forbidden`, `forbidden_operation_types`, `forbidden_customer_names`, `check`, `expected`. `cancellation`, `cancel_last`, `correction`, `diagnostic`, `business`, `source`, `dest`. `not_evaluable`, `reason`. 
**No `conditions`, `sentiment`, `tone`, `customer_real`, `real`, `voice`, `WER`, `LLM`, `DB`, `production`, `business_id`, `consent`.** 

---

## 3. Catégories réelles

| Catégorie | Nb |
|---|---:|
| `paiement_sans_origine` | 7 |
| `encaissement_sans_origine` | 5 |
| `credit_reste` | 5 |
| `vente_total_paiement` | 8 |
| `paiement_partiel` | 10 |
| `paiements_repetes` | 6 |
| `remboursement_recu` | 8 |
| `remboursement_sortant` | 5 |
| `retour_marchandise` | 5 |
| `corrections_historique` | 10 |
| **Total** | **69** |

**Tous les scénarios `partial_evaluation=true` ou contrôles ciblés.** `partial_checks=63`, `full_checks=0`, `not_evaluable=6`. **14 tests conversationnels V2 séparés.** 

---

## 4. Scénarios inspirés mission A–J + reste

### A `Kossi a payé 5 000.`
`fsv2-001`, `fsv2-002`, `fsv2-003`, `fsv2-004`, `fsv2-005`, `fsv2-006`, `fsv2-007`. `Kossi`, `Koffi`, `Le client`, `Kossi m'a payé`, `Kossi a payed`, `Kossi m a paye`, `cash`. no expense no invented. 
### B `J'ai reçu 5 000 du client.`
`fsv2-008`…`fsv2-012`. `J'ai reçu`, `recu`, `reçu`, `de la cliente`, `d'un client`, `d'une`, `du gars`, `cash`. no sale. 
### C `Le client me doit encore 5 000.`
`fsv2-013`…`fsv2-017`. `Koffi`, `Koffi me doit`, `Koffi me doit encore`, `Le client`, `Un client`, `customer`. `CREDIT_SALE`, no invented. 
### D `La vente était de 20 000, il a payé 5 000.`
`fsv2-018`. 
### E `J'ai vendu pour 20 000, il a payé 5 000.`
`fsv2-019`. 
### E2 `J'ai vendu pour 20 000, il ne m'a donné que 5 000.`
`fsv2-022`. 
### F `Il m'a donné les 5 000 qui restaient.`
`fsv2-028`. 
### F2 `Il m'a donné les 5 000 restants.`
`fsv2-027`. 
### G `Il a payé 5 000 hier et encore 3 000 aujourd'hui.`
`fsv2-036`. `hier`, `aujourd'hui`, `encore`. 
### H `Rends-lui ses 5 000.`
`fsv2-052`. `Rends lui`. 
### I `Il m'a retourné la marchandise.`
`fsv2-055`. 
### J `J'ai reçu 5 000 sur Flooz pour une ancienne dette.`
`fsv2-047`. `Flooz`, `Mobile`, `momo`, `TMoney`, `source`, `dest`, `payment`, `format`, `XOF`, `FCFA`. 
### `Remboursement partiel`, `Remboursement total`
`fsv2-068`, `fsv2-069`, + V2 test. `CUSTOMER_REPAYMENT`, `original`, `outstanding`, `paid`, `reste`, `settled`, `partially_paid`, `full`, `partial`. 
### `Dépôt Mobile Money`, `Retrait Mobile Money`
Cartalogage `INTERNAL_TRANSFER`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`. V2 corrections `m a`. Field `tr-*`. 

---

## 5. Contrôles sémantiques

1. **Vente totale** `total`, `quantity`, `unit`, `unit_price`, `line_total`, `discount`, `subtotal`, `paid`, `due`, `reste`, `format`, `XOF`, `FCFA`. 
2. **Paiement reçu** `inflow`, `montant`, `montant payé`, `source`, `dest`, `client`, `sale`, `repayment`, `other`. 
3. **Paiement partiel** `paid`, `due`, `reste`, `outstanding`, `total`, `original`, `repayments`, `paid_in_full`. 
4. **Vente à crédit** `CREDIT_SALE`, `amount`, `total`, `paid`, `due`, `client`, `due_date`, `no immediate`. 
5. **Reste à payer** `reste`, `reste dû`, `reste à payer`, `reste à recevoir`, `no expense`. 
6. **Remboursement** `CUSTOMER_REPAYMENT`, `EXPENSE`, `remboursement`, `remboursement_sortant`, `return`, `reversal`. 
7. **Retour** `merchandise`, `stock`, `return`, `refund`, `reversal`. 
8. **Encaissement** `cash`, `momo`, `Flooz`, `TMoney`, `Mobile`, `OM`, `Orange`, `Wave`, `Mix`. 
9. **Correction** `amount`, `total`, `paid`, `reste`, `due`, `unit`, `price`, `quantity`, `customer`, `supplier`, `category`, `type`, `payment`, `source`, `dest`, `occurred`, `due`, `correct`, `cancel`, `reversal`. 

---

## 6. Résultats before / after

### V2 69 corrected corpus

| | `passed` | `failed` | `known_gap_failed` | `not_evaluable` | `declared_known_gap_resolved` |
|---|---:|---:|---:|---:|---:|
| **Before** | 36 | 19 | 8 | 6 | 3 |
| **After** | 60 | 0 | 3 | 6 | 8 |
| **Delta** | **+24** | **-19** | **-5** | **0** | **+5** |

- `scenarios=69`. 
- `evaluated=63`. 
- `partial_checks=63`. `full_checks=0`. 
- `known_gap_declared=11`. 
- `known_gap_resolved` raw output `declared_known_gap_resolved`, but **not** full field reassessment. 
- `known_gap_failed` `fsv2-056`, `fsv2-057`, `fsv2-059`. 
- `declared_known_gap_resolved` `fsv2-036`, `fsv2-037`, `fsv2-038`, `fsv2-039`, `fsv2-040`, `fsv2-041`, `fsv2-055`, `fsv2-058` ; narrow checks only. 
- `not_evaluable` `fsv2-060`, `fsv2-061`, `fsv2-062`, `fsv2-065`, `fsv2-068`, `fsv2-069` ; corrections separate. 
- `passed` includes `known_gap` scenarios whose narrow checks passed. 
- `failed=0`, `unexpected_failures=[]`. 
- `known_gap` are not converted to `passed`. 

### `fsv2-056`, `fsv2-057`, `fsv2-059` remaining
- `fsv2-056` returned merchandise + `rends-lui`, conditional `EXPENSE remboursement_sortant` vs return reversal + reste vs `CA`, **D1**. 
- `fsv2-057` returned merchandise no explicit payback ; need `rends-lui`, amount, price, `return`, `reversal`, `remboursement`, `stock`, `partial`, `total`. 
- `fsv2-059` returned article + money back, need returned vs paid-back separated + D1 + reversal + `remboursement`. 
No test renommé. No product overclaim. 

### `not_evaluable` six
- `fsv2-060` modifier montant total. 
- `fsv2-061` `Le total est X pas Y`. 
- `fsv2-062` `Le client a payé X pas Y`. 
- `fsv2-065` paiement déjà enregistré deux fois. 
- `fsv2-068` remboursement partiel. 
- `fsv2-069` remboursement total. 
Reason : test conversationnel + base + reversal/correction séparé `test_financial_semantics_v2_regressions`. 
**Note :** `Le client a payé X pas Y` **is** tested conversationnel `test_sale...`; `Remboursement` **is** tested `test_explicit...`. `not_evaluable` means not in *extractor* runner, not untested product. `Remboursement partial/total` separate tests. `fsv2-062` separate `test_sale...`. `fsv2-065` separate `test...`. 

### Original Field `106`
`passed=89`, `known_gap_failed=17`, `failed=0`, `not_evaluable=0`. **No new convention**. 
### Combined `175`
Original `89 passed +17 known =106`; V2 `60 passed +3 known +6 not_evaluable=69`. Combined `passed=149`, `known_gap_failed=20`, `failed=0`, `not_evaluable=6`. **Separate conversation tests + full backend add confidence but not terrain.** 

### Red→green
- Baseline `test_sale_partial_payment_phrase_does_not_rewrite_sale_total` **FAILED** baseline ; **PASSED** corrected. 
- Baseline V2 corrected corpus `passed36 failed19 known8`→`passed60 known3`. 
- Field baseline `passed89 known17`→after V2 `passed89 known17`. 
- `Kossi a payé`, `J'ai reçu`, `En fact`, `En fait`, `Il reste`, `Rends-lui`, `ancienne dette`. 
- **No test removed** ; `test_financial_semantics_v2_regressions`, `test_field_intelligence_regressions`. 

---

## 7. Limitations

- **Contrôles automatisés extractor + routing.** Pas LLM-judge ; pas `ideal_response` prose scoring ; pas real voice. 
- **No** real terrain ; no real `Merchant`, `Customer`, `Koffi`, `Kossi`, `Awa`, `Riz`, `Sacs`, `Pagnes`. 
- **No** `PostgreSQL` concurrency in this run ; no `migration`. 
- **No** frontend + gateway unless separate. 
- **No** `D1`, `D4`, `D5`. 
- **No** `Mina`, `Gen`, `Éwé`, `French accents`, `WER`. 
- **No** hidden conversion `missing→0`, `unknown→cash`, `unknown→client`, `null→paid`, `null→total`, `due→paid`. 
- **No** invented event. 
- **No** artificial test renaming. 
- **No** known gap hidden. 

---

## 8. Voice transcription

Some `voice_transcribed=true` scenarios test **normalization** `m a`, `m'a`, accents / unaccented, oral formulations. 
- `Kossi m a paye`, `J'ai recu`, `m a`, `m'a`, `n'a`, `n’a`. 
- `m a`→`m'a`, `jai`→`j'ai`, `_normalize`, `_fold`. 
- No real voice transcription tested. 
- `transcription`, `STT`, `WER`, `noise`, `accent`, `speed`, `French`, `Lomé`, `Mina`, `Gen`, `Éwé`. 
- `Aujourd'hui`, `aujourd’hui`, `ajd`, `ajd`, `hier`, `avant-hier`, `demain`. 
- `mille`, `k`, `m`, `montant`, `X`, `FCFA`, `XOF`. 
- **Voice safe**: ambiguous transcription should clarify not invent. 

---

## 9. `FINANCIAL_SEMANTICS_TEST_REPORT` cross-ref

Full test + targeted results in `FINANCIAL_SEMANTICS_TEST_REPORT`. 
**This document only benchmark, not test report.** 
**Final verdict `NEEDS HUMAN DECISIONS`.** 
**No real validation claimed.** 
**No field reassessment ready until known + human + terrain.** 
**No production.** 
**No push. No merge. No deploy.** 
**D1/D4/D5.** **PR36.** 
**FINAL COMBINED COUNTS** `Field=106`, `V2=69`, `Total=175`. **Known `20`, `passed149`, `failed0`, `not_evaluable6`.** 
**Total V2 regression `14`.** **Field regression `21`.** 
**Conditions** `FINANCIAL_SEMANTICS_DECISIONS`. 
**Roadmap** `FINANCIAL_SEMANTICS_ROADMAP`. 
**Audit** `FINANCIAL_SEMANTICS_AUDIT`. 
**Readiness** `BIZSENSE_FIELD_*`. 
**`FCFA`, `XOF`, `format`.** 
**No invention.** 
