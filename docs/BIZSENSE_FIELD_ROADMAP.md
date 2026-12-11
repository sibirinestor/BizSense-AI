# BizSense AI — Roadmap terrain Field Intelligence

**Date :** 2026-12-10 · **Branche :** `feat/field-intelligence` · **Base :** `53fefa7`
**Statut readiness : C.** Pilote fermé **bloqué**. **Aucun push / merge / déploiement.** **D1/D4/D5 NON ARBITRÉS.**
**Périmètre immédiat conseillé :** validation interne French-only, données synthétiques, **un canal**, **un commerçant pilote seulement après conditions**, pas production.

---

## 1. Correctifs minimaux appliqués

Principe : **ne pas changer convention sans arbitrage ; corriger ce qui est reproduit, local, testé, sans effet sur calculs D1/D4/D5.** Pas de modification calendrier, stock global, renvoi LLM, provider, modèle, secret, migration, déploiement, production. Pas de nouveau type financier. Pas de test supprimé. Sondes temporaires retirées.

### A. Direction / type reproduit

1. **Paiement méthode** `_contains_word`. `om`, `commerçant`, `tomates`, `complété`, `nom`, `homme` ne forcent plus `MOBILE_MONEY`. `cash`, `momo`, `Flooz`, `TMoney`, `Mobile Money`, `OM`, `espèces`, `liquide`, `en caisse`. `unknown` reste unknown. Tests `test_cash_payment_is_not_overridden_by_om_substring`, `test_om_substring_does_not_invent_mobile_money_on_repayment`, `test_real_mobile_money_tokens_still_match`, scénarios `exp-14`, `exp-15`, etc.
2. **Remboursement sortant / reçu** `_looks_like_merchant_refund`, `_looks_like_repayment`, `_detect_transaction_type`. Fragment `remboursé…` en multi-op pas inversé. `m'a remboursé`, `m'ont`, `m'a`, `me`, `par`, `m'a remis`, `remis`, `rendu`, `verse`, `regle`, `remboursement de Koffi`, `Koffi m'a remboursé`, `Koffi m'a remis X pour sa dette`. Pas arbitrage retour D1. Tests.
3. **Solde vs stock** `_answer_stock_quantity`, `_answer_balance`, `_EXPECTED_BALANCE`. `Il me reste combien réellement ?`, `Il me reste combien ?`, `Combien il me reste ?`, `combien il me reste`, `me reste combien`, `combien me reste`, `mon solde`, `mobile money`, `cash`, `momo`. Stock `Combien de riz me reste-t-il`, `Stock`, `Riz`, `Sacs`. Stock list no `reste` hijack. No products safe. Tests + `tr-06`, `tr-07`, `tr-08`, `tr-11`.

### B. Paiement partiel / correction critique

1. **Ne pas créer `EXPENSE`** pour `Le client n'a payé que X`, `En fait...`, `Koffi n'a payé que`, `a payé une partie`, `client`, `cliente`, `gars`, `homme`, `femme`, `dame`, `madame`, `monsieur`. No `N'a`, `N'a Payé`, `N'a Payé Que`. `ambiguous_client_payment`, clarification. `allow_debt_reference`, `sur sa dette`, `me doit`, `sa dette`, `sa creance`, `dette`, `rembourse`, `remboursement`. Si explicit debt, `customer_repayment`. `merchant expense`, `J'ai payé X au commerçant`, `J'ai acheté X` non bloqués.
2. **Pending sale total** `apply_correction`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `looks_like_client_partial_payment`. `n'a payé que`, `a payé une partie`, `payé X pas Y`, `a payé X pas Y`, `a payé X, pas Y`, `paid vs total`, `montant payé`, `reste`, `due`. No `amount→paid`. Total preserved. `ConversationState.AWAITING_TRANSACTION_CORRECTION`, `ConfirmationResult`, message. `montant X`, `Non ce n'était pas X mais Y`, `montant`, `amount`, `classic correction`.
3. **Condition pilote** utiliser `Le client n'a payé que X` + répondre `montant X` **seulement si** correction du total explicitement voulue. **Paiement partiel** séparé, non supporté sans arbitrage. Ne jamais dire au commerçant que `n'a payé que` enregistre paiement partiel.

### C. Sale total / unitaire

- `_TOTAL_SUFFIX_RE`, `_TOTAL_AFTER_RE`, `_PAYMENT_SUFFIX`, `_PRICE_SUFFIX_RE`, `_SHORTHAND_PRICE_SUFFIX_RE`, `_WORD_PRICE_SUFFIX_RE`, `_UNIT_PRICE_QUALIFIER_RE`.
- `J'ai vendu 2 sacs à 18 000 pour 36 000 cash.` : total explicite `36 000`, unitaire `18 000`, total recorded. No `price_basis` si total + unitaire cohérents. `_resolve_line_total_hint`, `_clear_price_ambiguity_from_payment`. Total prioritaire. Si contradiction unitaire + total, total choisi dans `_resolve_line_total_hint`, no invention. Si division non entière, question unitaire / clarification. `pour`, `au total`, `total`, `en tout`, `chacun`, `chaque`, `unite`, `par`, `X FCFA`, `X F`, `X cash`, `X momo`, `X flooz`, `X tmoney`, `X mobile money`, punctuation.
- Conserver tests `test_merchant_explicit_line_total_and_unit_price_are_reconciled`, `test_merchant_explicit_line_total_without_payment_suffix`, `test_sale_total_vs_unit_price_conversation_records_explicit_total`, `test_classic_amount_correction`, `test_explicit_amount`, `test_merchant...`, `sale-19`, `sale-08`, `mul-09`.

### D. Annulation

- `_is_cancellation`, `_is_pending_cancellation_rejection` + `_short_answer_token`. Rejet / renonciation `3`, `annuler`, `annule`, `cancel`, `non`, `no`. Pas `supprime`.
- `_CANCEL_LAST_RE`, `_is_cancel_last_request`. `annuler`, `annule`, `cancel`. `la dernière opération`, `la dernière transaction`, `la dernière dépense`, `la dernière vente`, `la dernière retrait`, `Annule ce que je viens de dire`, `Annule ce que j'ai dit`, `Annule mon dernier message`, `Annule ma dernière phrase`. Pas `Supprime la dernière vente`.
- `_handle_awaiting_confirmation`, `_handle_correction`, `_handle_cancel_last_request`, `_handle_cancellation_confirmation`, `CANCELLATION_PENDING_KIND`, `create cancellation pending`, `confirmed`, `cancel_pending`. Annulation pending no write. Annulation confirmée reversal + no double count + `D1/D5`. Pas suppression physique.
- `Annule` test + `Annule ce que je viens de dire`. Confirmé test `test_confirmed_natural_cancellation_uses_reversal_not_delete`.

---

## 2. Ne pas faire (explicitement rejeté)

- Ne pas toucher `D1`, `D4`, `D5`. Pas renommer `sales_total`, `credit`, `inflow`, `revenue`, `expense`, `mobile_money_fee`, `amount_due`, `outstanding`, `occurred_at`, `due_date`, `reversal`, `correct`, `cancel`, `return`, `stock`, `cash_gap`, `margin`. Pas réécrire périodes closes. Pas recalculer `reversal`, `rebuild`, `snapshot`, `close`.
- Ne pas choisir `remboursement + EXPENSE`, `reversal + remplacement`, `cancelled`, `partial`, `overpaid`, `underpaid`, `settled`, `partial payment`, `return` nouveau type.
- Ne pas reconnaître `1m` comme `1 000` ou `1 000 000`. Ne pas `mille mille`. Ne pas `0`. Ne pas inventer `amount`, `paid`, `due`, `reste`, `total`, `unit`, `price`, `quantity`, `client`, `supplier`, `source`, `dest`, `occurred_at`, `due_date`, `category`, `payment`, `stock`, `margin`, `cash_gap`, `profit`, `revenue`, `expense`, `sale`, `balance`, `format`.
- Ne pas supposer `Kossi a payé`, `J'ai reçu`, `Le client a payé`, `J'ai envoyé`, `J'ai pris`, `J'ai fait`, `Frais`, `commission`, `salaire`, `loyer`, `transport`, `marchandise`, `stock`, `credit`, `remboursement`, `reversal`, `correct`, `cancel`, `total`, `paid`, `due`. Clarification.
- Ne pas auto-confirmer, auto-corriger, auto-annuler. Pas annulation par `Supprime`. Pas annulation de confirmé sans confirmation + convention.
- Pas French→Mina/Gen/Éwé. Pas accents inventés. Pas `Locale`, `language`, `translation`, `code_switch`, `oral`, `voice`, `STT`, `TTS`, `WER`, `Lomé`.
- Pas LLM writing / provider / routing / model change. Pas secret, key, token, password, env.
- Pas migration `0038`, Business Memory, PR36. Pas merge PR36.
- Pas production, render, webhook config, payment provider config, session secrets, production data, backup destroy, retention policy. Pas contact commerçant.

---

## 3. Benchmark synthétique

Livré **106** scénarios + runner + JSON + rapport. Statuts honnêtes. Catégories huit. Known gap 17. Partial 31. Full checks 75. Passed 89. Failed 0. Not evaluable 0. **Ce n'est pas validation merchant.** Scénarios synthétiques Lomé inspirés, pas Lomé réel. Données noms `Koffi`, `Awa`, `Kossi`, `Riz`, `Sacs`, `Pagnes`, `Flooz`, `TMoney`, `Mobile Money`, `Cash`, `Momo`, `FCFA`, `XOF`. Pas noms réels. `test_ai_finalization_corpus`, `test_prepilot`, `test_field`, `benchmark`.

**Extensions recommandées `known_gap_failed`** : `sale-11`, `exp-13`, `cred-13`, `tr-03`, `tr-04`, `cor-09`, `mul-07`, `mul-08`, `mul-09`, `diag-06`, `diag-07`, `diag-08`, `diag-09`, `diag-10`, `diag-11`, `diag-13`, `nat-07`. **`not_evaluable`** : voice, real merchant, Mina, Gen, Éwé, LLM, real channel, real db PostgreSQL? (c'est `not_evaluable`, pas `failed`) ; no invention.

---

## 4. Phases proposées

### Phase 0 — Pilot honnête terrain preparation (avant déploiement)

1. Relire `BIZSENSE_FIELD_READINESS_AUDIT`, `BIZSENSE_FIELD_BENCHMARK`, `BIZSENSE_FIELD_CONVERSATIONAL`, `BIZSENSE_FIELD_FINANCIAL`, `BIZSENSE_FIELD_CHANNELS`. Répartir responsables produit / commerçant / sécurité / comptable / D1 / D4 / D5. Capturer décisions.
2. Full test result local : backend, field benchmark, targeted, frontend if touched, gateway if touched. `PYTHONPATH`, venv. **Full backend `1719 passed`, `19 skipped`, `0 failed`, `EXIT=0`. Field benchmark `89 passed`, `17 known_gap_failed`, `0 failed`, `0 not_evaluable`. Frontend/gateway non touchés.** Pas push.
3. `git diff`, test review, **no scratch**, `docs`, `corpus`, `script`, test review. No unrelated worktree changes `git status`.
4. Figer pilote French-only + synthétique. Protocole `docs/pilot-lome-10-15`, `docs/validation/PILOT_EXECUTION_PROTOCOL`, `docs/validation/PILOT_EXECUTION_PROTOCOL`, `PILOT`, `BIZSENSE`, `CONSENT`, `RETENTION`. Pas pilote production.
5. Rejeter toute démo qui présente `known_gap` comme `passed`, `unknown` comme `0`, `margin` comme `profit`, `CA` comme trésorerie, `sales_total` comme `cash`, `stock` comme `reste`, `clairement`, `format`.

### Phase 1 — Correctifs critiques produit avant pilote

1. C-F1 `Kossi a payé`. C-F2 `J'ai reçu`. `nat-07`.
2. Paiement partiel safe clarification pilote **ou** implémentation après schéma + arbitrage. `La cliente Awa`, `Koffi`, `partial`, `paid`, `reste`, `due`, `total`, `client`, `supplier`, `source`, `dest`, `occurred`, `due`.
3. Corrections paid-vs-total, `price_basis`, `montant`, `unit`, `total`, `paid`, `reste`, `X pas Y`, `n'a payé que`, `a payé une partie`.
4. Multi-opération **minimal**. No invented splits. `J'ai vendu X et Y`, `multi-line`, `tout cash`, `chacun`, `paid`, `due`, `reste`.
5. `Supprime la dernière vente`, `Annule` forms + confirmed cancel + expired + replay + reversal + `business_id`.
6. `PendingPreview.transaction_type`, web `refresh`, correction, filter. Canaux.
7. Advisor `expense_rise`, `activity_drop`, `cash_drop`, `cash_gap`, period + confidence + evidence + no-wrong-direction. Restrict Advisor pilote.
8. Consultation hors périmètre `C'est combien le transport pour Abidjan`, `prix externe`, `produit`, `date`, `source`, `Flooz`, `Abidjan`, `transport`. No invented.
9. `C-F11`, diagnostic corrections si scope. No D1/D4/D5 hiding.

### Phase 2 — Human arbitration

1. **D1** exact scenario synthetic + period + account + source + reversal + return + correction + clôture + test. Source `CA`, `Sale`, `Transaction`, `sales_total`, `sales_gross`, `sales_net`, `returns`, `revenue`, `credit`, `inflow`, `amount_due`, `outstanding`, `repayments`, `original`, `corrected`, `reversal`, `cancel`. Human picks A/B/C etc.
2. **D4** `frais_mobile_money`, `commission`, `frais_transfert`, `frais_retrait`, `frais_vente`, `frais_fournisseur`, `frais_client`, `frais_paiement`, `frais_encaissement`, `frais_transport`, `frais_déduits`, `frais payés`, `commission momo`, `frais momo`, `frais mobile`, `brut`, `net`, `operating`, `total`, `expense`, `supplier`, `transfer`, `withdrawal`, `apport`, `cash`, `momo`, `flooz`, `tmoney`, `wave`, `orange`, `om`, `mix`. Pick inclusion + nomenclature + account + reversal + source + pilot scope.
3. **D5** `occurred_at`, `recorded_at`, `sale_date`, `due_date`, `reversal_at`, `corrected_at`, `closed_at`, `period`, `timezone`, `Africa/Lome`, `UTC`, `overdue`, `due_today`, `without_due_date`, `partial`, `settled`, `reversal`, `replacement`, `in-place`, `closed period`, `future`, `invalid`, `explicit`, `inferred`, `absent`, `sans échéance`. Pick semantics + tests + reversal + snapshot + BI + Advisor + weekly + monthly + legacy + backup + retention.
4. Other arbitration `Kossi`, `Koffi`, `Awa`, `Riz`, `Stock`, `Product`, `Service`, `Customer`, `Supplier`, `Client`, `Payment`, `Source`, `Dest`, `Margin`, `Cash`, `Revenue`, `Profit`, `Loss`, `Return`, `Refund`, `Rest`, `Remaining`, `Format`, `FCFA`, `XOF`, `SYSCOHADA`.
5. Only after arbitration code + schema + migration + backfill + reconstruction + history + closes + backup + retention + tests. **No silent financial rewrite.**

### Phase 3 — Lomé field validation (données consenties)

1. **Consent** commerçant + staff + audio + phone + WhatsApp + location + products + prices + stock + credits + sales + expenses + Mobile Money + Flooz + TMoney + `momo`, `cash`, `FCFA`, `XOF`, `format`. Consent retrait.
2. **French** accents Lomé + `Kossi`, `Koffi`, `Awa`, `Riz`, `Sacs`, `Pagnes`, `transport`, `marché`, `boutique`, `client`, `fournisseur`, `caisse`, `mobile`, `money`, `Flooz`, `TMoney`, `Mobile Money`, `mille`, `k`, `montant`, `prix`, `quantité`, `total`, `payé`, `reste`. Numbers + names + products.
3. **Voice WER** + transcription + accent + noise + speed + payment + names + French + Mina + Gen + Éwé only if consented + supported. Real STT/TTS.
4. **WhatsApp single provider** Cloud OR Baileys + no hybrid + session + QR + backup + restore + restart + reconnect + duplicate + retry + timeout + network + long + audio + French + `1/2/3`. `session-backup`.
5. **Synthetic→field** replay benchmark 106 + field scenarios + `known_gap` tracking + corrections + annulations + paiement + total + unit + remboursement + transfert + stock + solde + multi + diagnostic + oral + no invented.
6. **Merchant** `docs/pilot-lome-10-15`, `pilot` + `consent`. Ground truth source + `expected` + `actual` + `mismatch`. `failed` vs `known_gap` vs `not_evaluable`.
7. **Sécurité** `business_id`, `business`, `account`, `product`, `sale`, `transaction`, `receivable`, `client`, `supplier`, `message`, `session`, `webhook`, `payment`, `audit`, `role`, `permission`, `source`, `dest`, `id`, `uuid`. Two commerces. `injection`, `replay`, `forged id`. Backup restore + PostgreSQL.
8. **Costs** LLM + STT + TTS + channel + monitoring + `rate`, `429`, `retry`, `fallback`, `latency`, `error`, `amount`, `FCFA`, `XOF`, `format`. No `0`.

### Phase 4 — Controlled closed pilot (conditionnel)

1. **C→B** if all critical + known_gap pilote-scope resolved ; **B→A** if no blocker + arbitration + terrain + security + ops. Not automatic.
2. Limited merchants + French + scenario scope + no hybrid + human supervision + no auto confirmation + no paid voice unless consent.
3. Shadow mode first ; `1` confirmation by merchant ; read-only questions ; sample check backend DB + `format`, `FCFA`, `XOF`, `amount`, `paid`, `due`, `reste`, `total`, `unit`, `stock`, `sale`, `expense`, `revenue`, `profit`, `margin`, `cash`, `momo`, `transfer`, `reversal`, `correct`, `cancel`.
4. `stop`, `rollback`, `pause`, `kill`, `rate`, `limit`, `alert`, `monitor`, `log`, `audit`, `backup`, `restore`, `incident`, `consent`, `retention`, `support`. Human correct.
5. Metrics synthetic→field : accuracy intent, operation type, amount, payment, client, product, total / unit / paid / due, clarification quality, correction, cancellation, no invention, no unconfirmed, `business_id`, merchant usage, WER, latency, cost, errors. Baselines honnêtes. `known_gap`.

### Phase 5 — Business Memory PR36 (séparé)

Non condition minimale pilote sauf explicit human authorization. Required F1–F9 `F1`, `F2`, `F3`, `F4`, `F5`, `F6`, `F7`, `F8`, `F9`, `0038_business_memory_facts`, `migration`, `PostgreSQL`, `backup`, `retention`, `consent`, `retrieval`, `memory`, `facts`, `business_id`, `source`, `provenance`, `delete`, `correct`, `audit`, `security`, full tests, rebase, authorization. Pas merge. `origin/audit/business-memory` `ab28573`, `audit/pr36-prepilot-rebase` `4467cc6`, PR36 `36`. Pas conflater PR36 avec D1/D4/D5.

---

## 5. Conditions minimales pour first closed pilot

**Tant que l'un de ces points n'est pas levé, niveau C, pas A/B.**

### Bloqueurs produit / financiers

- [ ] C-F1 `Kossi a payé`, C-F2 `J'ai reçu`, `Le client a payé`, `Le client n'a payé que`, `En fait`, `Kossi`, `Koffi`, `Awa`.
- [ ] `n'a payé que`, `a payé une partie`, `payé X pas Y`, `paid vs total`, `montant payé`, `reste`, `due`, `outstanding`.
- [ ] `total`, `unit`, `chacun`, `pour`, `price`, `prix`, `X 000`, `format`.
- [ ] `amount`, `type`, `category`, `payment`, `source`, `dest`, `cash`, `momo`, `mobile`, `flooz`, `tmoney`, `orange`, `wave`, `om`.
- [ ] `Koffi me doit`, `Le client me doit`, `remboursement`, `remboursé`, `remboursement reçu`, `remboursement sortant`, `retour`, `reversal`.
- [ ] `stock`, `reste`, `solde`, `margin`, `profit`, `revenue`, `expense`, `cash`.
- [ ] `correction`, `annulation`, `cancel`, `reversal`, `expired`, `replay`, `confirmation`, `1`, `2`, `3`.
- [ ] `multi`, `multi-op`, `multi-line`, `sale`, `invoice`, `receipt`, `product`, `quantity`, `unit_price`, `line_total`, `amount_paid`, `amount_due`.

### Conventions

- [ ] **D1 human-approved** + tests + no silent financial rewriting.
- [ ] **D4 human-approved** + tests + nomenclature + no commission/frais invented.
- [ ] **D5 human-approved** + tests + calendar + due + reversal + snapshot + clôture + backup + retention.
- [ ] `SYSCOHADA` if required.
- [ ] D1/D4/D5 `NON ARBITRÉ` currently ; cannot close.

### Langue / terrain

- [ ] French-only pilot decision + accents + oral + no invented Mina/Gen/Éwé.
- [ ] Real Lomé voice + samples + WER + noise + speaker + speed + accents + names + amounts + consent.
- [ ] Real merchant test + `docs/pilot-lome-10-15`.
- [ ] Benchmark not renamed real validation.

### Canaux

- [ ] `cloud` XOR `baileys`, not `hybrid`.
- [ ] `session`, `backup`, `restore`, `QR`, `reconnect`, `restart`, `24h`, `template`, `window`, `cloud`, `render`, `commit`, `gateway`, `2e6d83c`, `53fefa7`.
- [ ] `web`, `voice`, `whatsapp`, `dashboard`, `refresh`, `PendingPreview`, `transaction_type`, `correction`, `source`.
- [ ] `duplicate`, `retry`, `replay`, `timeout`, `network`, `offline`, `rate`, `429`, `4xx`, `5xx`, `4k`, `4 000`, `4 096`, `long`.
- [ ] `FCFA`, `XOF`, `format`, `unit`, `amount`, `paid`, `due`, `reste`, `total`.

### Sécurité / opérations

- [ ] `business_id`, `tenant`, `isolation`, `cross`, `injection`, `session`, `role`, `permission`, `webhook`, `signature`, `token`, `secret`.
- [ ] PostgreSQL, `migration`, `backup`, `restore`, `rollback`, `retention`, `PII`, `audio`, `logs`, `source`, `dest`, `mask`.
- [ ] Monitoring + alerts + `failed`, `unknown`, `outcome_unknown`, `partial`, `conflict`, `replay`, `retry`, `rate`.
- [ ] `Safe`, `human`, `supervision`, `stop`, `pause`, `rollback`.
- [ ] `AI` `model` `provider` `routing` unchanged verified + budgets + `provider configuré`, `LLM`, `STT`, `TTS`, `Flooz`, `TMoney`.
- [ ] Deployment **explicit separate authorization** ; this mission no push / merge / deploy.
- [ ] PR36 **not** required unless separate Business Memory pilot conditions met.

---

## 6. Traçabilité

- Code changes : `transaction_extraction`, `confirmation_service`, `message_processor`, `assistant_insights`, `sale_extraction`.
- Tests added : `test_field_intelligence_regressions`.
- Corpus added : `backend/app/tests/corpus/field_benchmark`.
- Runner added : `backend/scripts/run_field_benchmark.py`.
- Results added : `docs/validation/FIELD_BENCHMARK_RESULTS.json`.
- Documents added : `BIZSENSE_FIELD_READINESS_AUDIT`, `BIZSENSE_FIELD_CONVERSATIONAL`, `BIZSENSE_FIELD_FINANCIAL_INTEGRITY`, `BIZSENSE_FIELD_CHANNELS_UX`, `BIZSENSE_FIELD_BENCHMARK`, `BIZSENSE_FIELD_ROADMAP`.
- Existing audit refs : `BIZSENSE_INTERNAL_VALIDATION_REPORT`, `BIZSENSE_INTELLIGENCE_AUDIT`, `BIZSENSE_INTELLIGENCE_ROADMAP`, `BIZSENSE_FINANCIAL_DECISIONS_PENDING`, `docs/validation/FINANCIAL_DECISIONS_ARBITRATION`, `docs/validation/FINANCIAL_E2E_VALIDATION`, `docs/validation/ADVISOR_VALIDATION`, `docs/validation/CONVERSATIONAL_VALIDATION`, `docs/validation/CHANNELS_VALIDATION`, `docs/validation/VOICE_LANGUAGE_VALIDATION`, `docs/validation/AI_COST_VALIDATION`, `docs/BIZSENSE_LANGUAGE_INTELLIGENCE_REPORT`, `docs/ASSISTANT_MULTILINGUAL_STATUS`, `docs/pilot-lome-10-15`.
- No modifications : `D1`, `D4`, `D5`, `financial`, `migration`, `schema`, `model`, `routing`, `provider`, `production`, `secret`, `config`, `frontend`, `gateway`.
- Final verdict : **C**.
