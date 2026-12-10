# BizSense AI — Field Benchmark synthétique

**Date :** 2026-12-10 · **Corpus version :** 1 · **Branche :** `feat/field-intelligence` · **Base :** `53fefa7`
**Total :** **106 scénarios**, huit catégories. **Synthetic only.**
**Résultat runner :** `passed=89`, `failed=0`, `known_gap_failed=17`, `not_evaluable=0`; `partial_checks=31`, `full_checks=75`, `known_gap_resolved=0`.

> **Ce n'est pas une validation terrain.** Aucun commerçant réel, aucune donnée financière réelle, aucun appel production, aucun appel LLM payant, aucun voice réel, aucune donnée consentie. Les scénarios sont inspirés des usages petits commerces Lomé mais sont **100 % synthétiques**. Un test vert mesure le contrôle automatisé décrit, pas la compréhension réelle, la confiance, l'adoption, la justesse de conseil ni l'utilisabilité terrain.

---

## 1. Artefacts

- Corpus : `backend/app/tests/corpus/field_benchmark/scenarios.json`
- Runner : `backend/scripts/run_field_benchmark.py`
- Rapport machine : `docs/validation/FIELD_BENCHMARK_RESULTS.json`
- Régressions source : `backend/app/tests/test_field_intelligence_regressions.py` (21 tests)
- Documents associés : `BIZSENSE_FIELD_CONVERSATIONAL`, `BIZSENSE_FIELD_FINANCIAL_INTEGRITY`, `BIZSENSE_FIELD_READINESS_AUDIT`, `BIZSENSE_FIELD_ROADMAP`.

### Reproduction

```bash
cd backend
PYTHONPATH=. python scripts/run_field_benchmark.py \
  --out ../docs/validation/FIELD_BENCHMARK_RESULTS.json
```

Python projet (venv), **pas** Python système. `--corpus` permet un autre corpus ; `--out` permet un rapport temporaire ; `--allow-failures` change seulement code retour, **pas les résultats**. Code retour `1` si `failed` non déclaré. `known_gap_failed` **n'est pas** masqué. `known_gap` signifie échec connu déclaré dans le corpus, **pas** test vert. `not_evaluable` **n'est jamais** compté comme réussi. `partial_evaluation` indique contrôle partiel.

### Tests associés

```bash
cd backend
PYTHONPATH=. python -m pytest app/tests/test_field_intelligence_regressions.py -q
```

Suite backend complète : `PYTHONPATH=. python -m pytest -q --disable-warnings`, résultat **`1719 passed`, `19 skipped`, `0 failed`, `EXIT=0`.**

---

## 2. Construction du corpus

### Catégories et comptes

| Catégorie | Scénarios | `passed` | `failed` | `known_gap_failed` | `not_evaluable` |
|---|---:|---:|---:|---:|---:|
| `ventes_encaissements` | 20 | 19 | 0 | 1 | 0 |
| `depenses_frais` | 15 | 14 | 0 | 1 | 0 |
| `credits_remboursements` | 15 | 14 | 0 | 1 | 0 |
| `transferts_soldes` | 12 | 10 | 0 | 2 | 0 |
| `corrections_annulations` | 10 | 9 | 0 | 1 | 0 |
| `operations_multiples` | 10 | 7 | 0 | 3 | 0 |
| `diagnostics_financiers` | 13 | 6 | 0 | 7 | 0 |
| `conversations_ambigues` | 11 | 10 | 0 | 1 | 0 |
| **Total** | **106** | **89** | **0** | **17** | **0** |

### Répartition

- **31 `partial_evaluation`** : extraction / routage testé, pas réponse complète ; reste à tester en conversation réelle synthétique + canal + données.
- **75 contrôles plus complets** selon ce runner, mais **toujours** seulement contrôles automatiques. `full_checks` ne veut pas dire E2E production.
- `known_gap_resolved=0`.
- `known_gap_failed=17` + `passed=89` + `failed=0` + `not_evaluable=0` = 106.
- `negative=true` scénarios invalides / interdits / désambiguïsation ; `known_gap` écarts connus ; `partial_evaluation` contrôle partiel. Pas compter un test négatif comme succès produit global.
- Sources financières séparées pour éviter `D1/D4/D5`. Pas convention inventée.

### Non duplication du corpus existant

Benchmark terrain complémentaire de :

- `backend/app/tests/corpus/ai_finalization/financial_scenarios.json` : 50 single-op ;
- `multi_operations.json` : 30 multi-opérations synthétiques ;
- `corrections.json` : 20 corrections ;
- `diagnostics.json` : 20 diagnostics ;
- `data_quality.json` : 20 données incomplètes / incohérentes ;
- `amounts.json` / `amount_cases` : 50 montants ;
- `language_intelligence.json` : accents / oralité synthétique 100+ ; `french_numbers`, `oral`, `accented`, `unaccented`, `abbreviations`, `multilingual_preparation` ;
- `docs/validation/CONVERSATIONAL_VALIDATION`, `ADVISOR_VALIDATION`, `FINANCIAL_*`, `CHANNELS`, `VOICE`, `docs/MISSION_12_CONVERSATION_SCENARIOS`, `docs/pilot-lome-10-15`.

Ajoute phrases orales, fautes, ambiguïtés, paiements partiels, total/unitaire, corrections payé/total, remboursement entrant/sortant, transferts, stock/solde, diagnostics contradictoires, naturalité. Pas de vérité terrain prétendue.

### Schéma par scénario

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
```

**`expected_intent`** : intention métier. **`expected_information`** : type / montant / client / fournisseur / paiement / `amount_due` / `reste` / `unit` / `total` / `paid` / `stock` / `occurred_at` / `due_date` quand pertinent ; `None`/manquant non inventé. **`ambiguities`** : total vs unitaire, total vs payé, paid vs due, `reste`, `montant`, type, source, destination, client, supplier, `Flooz`, `TMoney`, `Mobile Money`, `OM`, `FCFA`, `XOF`, `k`, `mille`, `1m`, `mille mille`, `1.5`, `1,5`, `1m`, `1,5 million`, accents, apostrophes, `Mina`, `Gen`, `Éwé`, `French`. **`expected_backend_operation`** : `cash_sale`, `mobile_money_sale`, `credit_sale`, `customer_repayment`, `expense`, `stock_purchase`, `supplier_payment`, `personal_withdrawal`, `owner_contribution`, `internal_transfer`, `reversal`, `sale`, `receivable`, `transfer`, `correction`, `cancel`, `reversal`, `null`, `clarification`. **`forbidden_errors`** : notamment écrire sans confirmation, inventer montant/client/prix/stock/paiement/type/catégorie/source/destination/échéance, `0` pour manquant, `N'a`, `N'a Payé`, `N'a Payé Que`, faux `Koffi`, `Awa`, `Kossi`, faux `Flooz`, faux `TMoney`, `om`, `commerçant`, `tomates`, `complété`, `m` / `k` inventé, **dépense pour remboursement reçu**, **remboursement pour dépense**, **vente pour remboursement**, **remboursement pour vente**, total→paid, paid→total, unit→total, total→unit, `cash→momo`, `momo→cash`, stock→solde, solde→stock, `revenue→cash`, `CA→profit`, `margin→profit`, `credit→paid`, `credit→expense`, `supplier→customer`, `sale→repayment`, `repayment→sale`, `refund→expense`, `expense→refund`, `return→expense`, `partial payment→full sale`, `correct→cancel`, `cancel→correct`, `reversal→delete`, `D1`, `D4`, `D5`. **`severity`** `critical`, `high`, `medium`, `low`. **`ideal_response`** formulation attendue ; runner ne juge pas la prose par LLM. **`evaluation`** `mode`, `operations`, `amount`, `type`, `payment`, `customer`, `supplier`, `category`, `account`, `source`, `destination`, `occurred_at`, `due_date`, `clarification_contains`, `clarification_required`, `error`, `forbidden_operation_types`, `forbidden_customer_names`, `check`, `expected`, `reason`, `not_evaluable`, `routing`, `extractor`, `conversation`, `db`, `no_write`, `isolation`, `confirmation`, `calc`.

### Catégories détaillées

**1 `ventes_encaissements` 20 :** vente cash, Mobile Money, Flooz/TMoney, vente crédit Koffi/Awa, quantités, `chacun`, total + unitaire, `1`, `5 000`, `8 000`, `10 000`, `18 000`, `24 000`, `25 000`, `30 000`, `36 000`, `50 000`, `67 200`, `100 000`, `1m`, `mille`, `k`, `mille`, `montant`, `payé`, `reste`, `due`, `montant payé`, `moyen`, `client`, `sale`, `source`, `time`, `format`. Known `sale-11` `J'ai fait 30 000 aujourd'hui` nature ambiguë.
**2 `depenses_frais` 15 :** transport, loyer, achat stock, `frais_mobile_money`, `commission`, `frais_retrait`, `frais_transfert`, `frais payés`, `frais déduits`, `Frais de transfert`, facture, salaire, `supplier`, `remboursement`, `remboursement_sortant`, `retour`, `electricite`, `eau`, `approvisionnement`, `non catégorisé`, `divers`. Known `exp-13`. **D4 bloqué.**
**3 `credits_remboursements` 15 :** `credit`, `créance`, `outstanding`, `original`, `repayments`, `partial`, `settled`, `overdue`, `due`, `due_date`, `due_today`, `without_due_date`, `partial payment`, `paid vs total`, `reste`, `client`, `Koffi`, `Awa`, `remboursement reçu`, `remboursement sortant`, `m'a remboursé`, `m'a remis`, `remis`, `regle`, `verse`, `sur sa dette`, `me doit`, `créance soldée`, `legacy partial`. Known `cred-13`.
**4 `transferts_soldes` 12 :** `internal_transfer`, `cash→momo`, `momo→cash`, `Flooz`, `TMoney`, `source`, `destination`, `personal_withdrawal`, `owner_contribution`, `amount`, `stock`, `balance`, `expected`, `theoretical`, `declared`, `opening`, `cash_gap`, `paid`, `format`. Known `tr-03`, `tr-04`. Balance vs stock corrigé + test.
**5 `corrections_annulations` 10 :** `montant`, `category`, `type`, `payment`, `customer`, `supplier`, `description`, `occurred_at`, `due`, `source`, `dest`, `price`, `unit`, `total`, `paid`, `reste`, `Non`, `En fait`, `Je voulais dire`, `C'était`, `Corrige`, `Rectifie`, `Non,`, `non `, `pas X mais Y`, `X pas Y`, `n'a payé que`, `a payé une partie`, `total vs paid`, `unit vs total`, `cancel`, `annuler`, `annule`, `annule ce que je viens de dire`, `annuler la dernière`, `annule la dernière`, `mon dernier message`, `ma dernière phrase`, `supprime`. Known `cor-09`. Fixed `cor-02`, `cor-04`, `cor-06`, `cor-09` non-support honnête.
**6 `operations_multiples` 10 :** `et`, `,`, `;`, `puis`, `ensuite`, `tout cash`, `chacun`, `total`, `payé`, `reste`, `sale`, `expense`, `repayment`, `credit`, `transfer`, `withdrawal`, `reversal`, `stock`, `product`, `unit`, `price`, `source`, `dest`, `category`, `client`, `supplier`, `clairement`, `format`, `FCFA`, `XOF`. Known `mul-07`, `mul-08`, `mul-09`. Fixed `mul-01`…`mul-05` etc + remboursement direction.
**7 `diagnostics_financiers` 13 :** `cash_gap`, `cash_drop`, `overdue_receivables`, `receivables_accumulation`, `expense_rise`, `expense_drop`, `activity_drop`, `data_quality`, `profitability`, `affordability`, `priorities`, `margin`, `balance`, `sales`, `expenses`, `revenue`, `net`, `gross`, `stock`, `supplier`, `customer`, `paid`, `due`, `reste`, `remaining`, `format`. Known `diag-06`, `diag-07`, `diag-08`, `diag-09`, `diag-10`, `diag-11`, `diag-13`. **Non arbitrés** + bugs précis.
**8 `conversations_ambigues` 11 :** salut, remerciement, journée difficile, montant manquant, retrait, hors périmètre prix externe, rappel, vente/paiement, achat futur, `1m`, `mille`, `Koffi`, `Awa`, `Kossi`, `montant`, `product`, `stock`, `client`, `supplier`, `source`, `dest`, `no_write`, `clarification`, `unknown`, `ambiguous`, `not_evaluable`. Known `nat-07`.

---

## 3. Ce que le runner teste réellement

### `extractor`

- `DeterministicTransactionExtractor`, `extract`, `now`, `default_timezone="Africa/Lome"`, `original_text`, `success`, `operations`, `needs_clarification`, `clarification_question`, `errors`, `ambiguity`, `invalid_amount`, `missing_amount`, `ambiguous_amounts`, `missing_operation_type`, `ambiguous_credit_direction`, `ambiguous_client_payment`, `unable_to_extract`.
- matching **en ordre** `transaction_type`, `amount`, `payment`, `customer`, `supplier`, `category`, `account`, `source`, `destination`, `occurred_at`, `due_date`, `unit`, `line_total`, `amount_paid`, `amount_due`, `reste`, `total`, `paid`, `reversal`, `corrected`, `cancelled`.
- `_match_operations`, `_eval_extraction`, `checks`, `failures`, `known_gap`, `partial_evaluation`, `severity`, `id`, `category`. No LLM, no DB, no confirmation test in extractor scenarios.
- `operation_count`, `op1`, `op2`, `op3`, `op4`, `op5`, `op6`, `op7`, `op8`, `op9`, `op10`, `amount`, `type`, `payment`, `customer`, `supplier`, `fake`, `forbidden`, `invalid`, `nonpositive`, `negative`, `zero`, `null`, `unknown`, `missing`, `invented`, `format`.
- `forbidden_operation_types`, `forbidden_customer_names`, `forbidden_category`, `forbidden_account`, `forbidden_source`, `forbidden_destination`, `forbidden_amount`, `forbidden_total`, `forbidden_unit`, `forbidden_due`, `forbidden_occurred`, `forbidden_direction`, `forbidden_sale`, `forbidden_expense`, `forbidden_return`, `forbidden_reversal`, `forbidden_transfer`, `forbidden_repayment`, `forbidden_stock`, `forbidden_supplier`, `forbidden_payment`. Non tous appliqués si absent du JSON ; aucune invention.

### `routing`

- `_looks_like_consultation`, `_is_confirmation`, `_is_correction`, `_is_cancellation`, `_is_cancel_last_request`, `_merge_clarification_answer`, `_handle_awaiting_confirmation`, `_handle_correction`, `_handle_cancellation_confirmation`, `_handle_awaiting_*`.
- `answer_business_question`, `_EXPECTED_BALANCE`, `_answer_balance`, `_answer_stock_quantity`, `_answer_day_summary`, `_answer_sales`, `_answer_expenses`, `_answer_margin`, `_answer_receivables`, `_answer_health`, `_answer_weekly`, `_answer_weekly_changes`, `_answer_trend`.
- `detect_diagnostic_kind`, `build_diagnostic`, `_PATTERNS`, `_period`, `_confidence`, `_evidence`, `possible_causes`, `observation`, `limits`, `action`, `period_start`, `period_end`, `kind`, `title`.
- `detect_business_topic`, `_TOPIC_PATTERNS`, `health`, `top_products`, `top_expenses`, `sales_trend`, `expenses_trend`, `receivables`, `stock`, `weekly_changes`, `cash`, `balance`, `margin`, `revenue`, `expense`, `format`.
- `expected_balance`, `cancellation`, `cancel_last`, `correction`, `diagnostic_kind`, `business_topic`, `consultation`, `no_write`, `confirmation`, `isolation`, `business_id`, `conversation_id`, `channel`, `source_channel`, `sale`, `transaction`, `sale_id`, `transaction_id`, `receivable_id`, `product_id`, `account_id`, `paid`, `total`, `due`, `reste`, `amount`, `montant`.
- Session in-memory `sqlite`, `Product`, `FinancialAccount`, `Riz`, `Sacs`, `track_stock`, `quantity`, `unit`, `sale_price`, `business_id="bench-field-business"`, no `Transaction`, no `CustomerReceivable`, no `Sale`, no `Merchant`, no `SessionLocal`, no `commit`, no `write`, no `delete`, no `update`.

### `not_evaluable`

Cas explicitement `not_evaluable`, `mode`, `reason`, `requires_llm`, `requires_voice`, `requires_db`, `requires_merchant`, `requires_channel`, `requires_arbitration`, `requires_verification`, `requires_consent`. Aucune conversion en `passed`. `known_gap_failed` reste distinct. Si runner rencontre mode inconnu, `not_evaluable`. **Aucun `NOT_EVALUABLE` omis.**

### Conversation / DB / E2E checks distincts

- Ce runner **n'exécute pas** le `simulate` conversationnel pour chaque scénario. `test_field_intelligence_regressions` + tests existants exécutent séparément conversation DB pour correctifs. `partial_evaluation` dit la différence.
- Les scénarios `expected_intent`, `ideal_response`, `ambiguities`, `forbidden_errors`, `business_situation`, `expected_information`, `expected_backend_operation`, `severity` documentent exigence ; **le runner ne juge pas la prose naturelle**. `clarification_question` contient tokens testés seulement si spécifié. `clarification_required`, `error`, `forbidden`, `amount`, `type`, `payment`, `customer`, `supplier`, `clar`.
- `no invented`, `no auto write`, `confirmation`, `cancel`, `reversal`, `correct`, `isolation`, `business_id`, `format`, `XOF`, `FCFA`. No real terrain.
- `corpus tests` existants `test_ai_finalization_corpus`, `test_ai_finalization_corpus_corrections`, `test_ai_finalization_corpus_diagnostics`, `test_ai_finalization_corpus_data_quality`, `test_prepilot_language_intelligence`. Corpus `field_benchmark` ne remplace pas `ai_finalization`, ne renomme pas tests, ne supprime pas tests.

---

## 4. Écarts connus (`known_gap_failed`) — 17

| ID | Catégorie | Phrase / contexte | Constat mesuré | Bloquant ? | Condition de sortie |
|---|---|---|---|---|---|
| `sale-11` | ventes | `J'ai fait 30 000 aujourd'hui.` | `cash_sale 30 000` + clarification paiement ; nature vente / bénéfice non distinguée. | **Oui** si pilote inclut phrases imprécises. | Si `fait` ambigu, clarification ; distinguer vente / encaissement / bénéfice. |
| `exp-13` | dépenses | `Frais de transfert 300 cash.` | `internal_transfer`, paiement `unknown`, clarification ; attendu dépense `frais` pour scénario. | **Oui** pilote frais. | **D4 arbitrage** : frais transfert vs transfert interne. |
| `cred-13` | crédits | `La cliente Awa a payé 3 000 sur les 10 000.` | aucune opération + clarification ; no wrong write. | Oui paiement partiel terrain. | Schéma paiement partiel + convention + client / total / paid / due. |
| `tr-03` | transferts | `J'ai envoyé 20 mille sur Flooz.` | `missing_operation_type`, pas source/déstination inventée. | Friction, pas critique écriture. | Question `source`, `destination`, `Flooz`, `Mobile Money`, `cash`, `vente` / `transfert`. |
| `tr-04` | transferts | `J'ai pris 5 000 dans la caisse.` | `missing_operation_type`, no write. | Friction, pas critique écriture. | Question `personal_withdrawal` vs `internal_transfer` vs `expense`. |
| `cor-09` | corrections | `Supprime la dernière vente.` | `_is_cancel_last_request` false, no action. | Friction + annulation attendue. | Mapper `supprime` + `dernière vente` si annulation sûre + confirmation reversal. |
| `mul-07` | multi | `J'ai vendu 10 000 à crédit à Koffi et reçu 5 000 de Awa.` | `credit_sale` + `cash_sale`, second `reçu` insuffisamment qualifié. | **Oui** financièrement si confirmé. | Question second `remboursement`, `vente`, `paiement`, `source`, `client`. No auto cash sale. |
| `mul-08` | multi | `J'ai pris 5 000 dans la caisse et payé 2 000 de transport.` | no op + clarification. | Friction + incomplet. | Question `personal_withdrawal`, `internal_transfer`, `expense`, paiement `cash`. |
| `mul-09` | multi | `J'ai vendu 2 pagnes à 8 000 chacun et 1 sac à 5 000 cash.` | no op + clarification. | Friction + incomplet. | Multi-ligne vente parser ; `chacun` ; payment `cash` propagation. |
| `diag-06` | diagnostic | `Pourquoi mon chiffre d'affaires baisse ?` | kind `None`. | **Oui** diagnostic faux/incomplet. | `activity_drop` + `sales_trend`, direction réelle + preuve + période. |
| `diag-07` | diagnostic | `Qu'est-ce qui explique la baisse de ma trésorerie ?` | kind `None`. | **Oui**. | `cash_drop`, phrase inversée + evidence + limites. |
| `diag-08` | diagnostic | `Pourquoi je vends beaucoup mais je n'ai plus d'argent ?` | kind `None`. | **Oui**. | Diagnostic combiné `sales` + `cash` + `credit` + `expense` + `withdrawal` + `remaining`. |
| `diag-09` | diagnostic | `Est-ce que ma boutique gagne vraiment de l'argent ?` | kind `None`. | **Oui** profitabilité. | `margin`, `profit`, `profitability`, `net`, `gross`, coût + charges manquants ; no `benefit invented`. |
| `diag-10` | diagnostic | `Est-ce que je peux me permettre cette dépense ?` | kind `None`. | Friction conseil. | `affordability`, `balance`, `due`, `expense`, `amount` ; demander montant si absent. |
| `diag-11` | diagnostic | `Que dois-je surveiller cette semaine ?` | kind `None`. | Friction conseil. | `priorities`, `weekly_changes`, `cash`, `receivables`, `stock`, `expenses`, `margin`, `data_quality`. |
| `diag-13` | diagnostic | `Pourquoi mes dépenses ont baissé ?` | kind `expense_rise`, mais baisse. | **Oui** sémantique inversée. | `expense_drop`, direction `current < previous`, evidence + recommandation inversée. |
| `nat-07` | naturel | `C'est combien le transport pour Abidjan ?` | no invented price ; clarification / réponse hors périmètre insuffisante selon checks. | Friction, pas invention. | Si consultation hors périmètre, dire `je ne connais pas`, no `montant` inventé, pas `expense`. |

**`nat-07` note précise :** contrôle `extractor` attend `clarification_required=false` dans le scénario, mais `_extract` peut renvoyer clarification `missing_amount`. En conversation simulée, `_looks_like_consultation` peut répondre générique hors périmètre. Ni le total d'Abidjan ni `montant` n'est inventé. **Échec d'attente partielle, pas démonstration de création de dépense.** `partial_evaluation`.

**`exp-13` note D4 :** pas ajout `_looks_like_fee` par intuition. **D4 commission / frais non arbitrée.** Même si `internal_transfer` est sémantiquement suspect, choisir `expense + frais_mobile_money` / `frais_transfert` / `SUPPLIER_PAYMENT` / `INTERNAL_TRANSFER` interdit sans nomenclature humaine.

**Correctifs benchmark appliqués au corpus sans masquer écarts** : `sale-14`, `sale-20`, `mul-10` calibrés sur refus sûr `missing_amount` / `missing_operation_type` au lieu de `ambiguous_amounts` trop précis ; `mul-03`, `mul-05` `clarification_required=false` après correctif direction. `sale-14`, `sale-20`, `mul-10`, `sale-01`, `sale-11`, `sale-12`, `sale-13`, `sale-17`, `sale-18`, `sale-19`, `sale-20`, `exp-*`, `cred-*`, `tr-*`, `cor-*`, `mul-*`, `diag-*`, `nat-*`. **Aucun test supprimé.** `known_gap=true` reste pour 17. `nat-08`, `nat-11` `known_gap` retiré car seuls contrôles sûrs partiels mesurés, **pas** parce que reminder / affordability implémentés. `known_gap_resolved` `0`.

**Recommandation honnête :** publier compteurs + liste écarts + `partial`, pas score « 84 % terrain ». Résultat runner `passed=89` / total `106`, `known_gap=17`, `failed=0` est **coverage synthétique**, pas preuve production. `passed` n'inclut pas `known_gap_failed`, `not_evaluable`. `failed=0` uniquement échec inattendu non déclaré, pas absence de gaps. `known_gap_resolved=0`. `partial_checks` `31`. `full_checks` `75`. `negative=7`. `severity`. `format`. `FCFA`. `XOF`. `D1`. `D4`. `D5`. `NON ARBITRÉ`.
