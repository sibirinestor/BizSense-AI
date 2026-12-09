# Rapport final — validation interne pré-pilote BizSense AI

**Date :** 2026-12-09
**Branche isolée :** `feat/prepilot-internal-validation`
**Commit de base :** `3280e131888cb4aa954289f3f3708329f5dc255b` (`3280e13`, « docs: nettoyage espaces de fin de ligne »)
**Origine vérifiée :** `origin/dev` `cb57aa2b88cea24308f9c5460e467b012f19b6d9` ; `origin/dev...HEAD` sera contrôlé après commit.
**Données :** exclusivement synthétiques, commerces, clients, produits, numéros et montants fictifs. Aucune donnée réelle. Aucun appel provider IA payant. Aucun commerçant contacté.
**Production / staging :** inchangés. Aucun déploiement. Aucune migration réelle. Aucun `render` / `render.whatsapp-test` modifié. Aucun secret lu, modifié, ajouté ou exposé. Aucun paiement. Aucune publication. **Rien pushed / mergé.**
**Modèle :** aucun changement de modèle, provider, `AI_GATEWAY_ALLOWED_MODELS`, `ai_prices`, `render`, environnement ou configuration. Choix principal + secondaire conservés.
**Migration :** aucune nouvelle migration. Head reste `0037_product_image_url`. PR36 reste non appliquée et non fusionnée.

---

# Statut final unique

## `READY FOR INTERNAL TESTING`

Ce statut signifie uniquement que le socle local + la validation synthétique sont verts, que les anomalies reproduites minimales sans arbitrage métier ont été corrigées, et que la revue interne + la préparation pilote sont cohérentes. **Il ne signifie pas `READY FOR CONTROLLED CLOSED PILOT`, `READY FOR EXPANDED PILOT`, `READY FOR CLOSED PILOT`, déploiement production, pilote Lomé lancé, coûts réels bornés en facture, sauvegarde opérationnelle prouvée, consentement/retention juridiques valides, ni acceptation PR36.**

Conditions restantes :

- **D1 / D4 / D5 non arbitrés.** Aucune convention comptable, nomenclature, commission, retour, date, `occurred_at`, `due_date`, `reversal`, `settled`, `partial`, `partially_paid`, `correct_transaction`, `cancel_transaction`, `DailyAccountClose`, SYSCOHADA ni convention silencieuse inventée.
- **Financier avant pilote :** reconciliation source + backend + `Transaction` + `FinancialAccount` + `CustomerReceivable.outstanding_amount` + `Sale` + `SaleLine` + `StockMovement` + `SupplierDebt`, scénarios accompagnés, anomalies P0 nulles, `business_id`, `CONFIRMED`, explicit confirmation, correction + annulation + reversal + replay + concurrence + reversal période + clôture, source période + confiance + limitations validés sur un pilote réel autorisé. Aucun écrit non confirmé, aucun montant inventé, aucune conclusion non sourcée.
- **Security + leaks :** tests locaux + tenant + prompt injection + secrets + permissions + `render` + PII + `memory` si PR36 + production review + pilot authorization. `linked=false` reste `linked=false`.
- **Backup :** test temporaire `pg_dump` / `pg_restore` + SHA256 + 45 tables + `match=true` local réussi, mais backup production chiffré hors site + retention + clé + restauration base réelle + roles/globals + monitoring + alertes + RPO + RTO + drill + responsable + `render` vérifiés non. Toute faiblesse backup bloquerait un pilote ; aucun `READY` pilote revendiqué.
- **PR36 Business Memory :** **rejeté en l'état ; acceptable sous conditions seulement après F1–F9 + `0038`, rebase complète + full regression + PostgreSQL + concurrency + sécurité + backup + retention + consent + `render` + autorisation humaine.** Non mergé. Pilote principal n'utilise pas cette PR.
- **Costs :** architecture + quotas + réservations + tests synthetic ; `non mesuré`. Prix provider vérifiés + appels réels + `estimated_cost` / `actual_cost` + `cost_kind` + `token_measurement` + latence + `AIUsageRecord` + `AIBudget` + `AIBudgetReservation` + caps globaux / merchant / feature + hard stop + `block_on_exceed` + monitoring + facture + autorisation paiement conditions restantes.
- **Channels :** web + WhatsApp + voice synthetic + simulated green ; WhatsApp réel `linked=false`, pas Meta / Baileys session + QR + allowlist + token + numéro + destinataire + session backup + `render`, pas send/receive/interactive/voice réels, pas consent + retention + `SUPPORT` + incident + rollback pilote.
- **Voice + language :** French synthetic + accents + corrections + confirmation + `1` / `2` / `3` + no-double-write tested. `MINA`, `EWE`, `UNAVAILABLE_LOCALES`, `VALIDATED_LOCALES == {fr}`, `RECOGNIZED_LOCALES`, `ENGLISH` fondation. **Mina (Gen), Éwé, accents régionaux Lomé, oral natif, locuteurs, `WER`, STT / TTS + provider + consent + retention `non testé`.** Aucun contenu Mina/Éwé inventé. `outcome_unknown`, `in_progress`, `rejected`, `replay`, retention + claim + expiration + no auto retry conditions vérifiées localement, production retention non.
- **Pilote :** kit `docs/pilot-lome-10-15`, protocole `docs/validation/PILOT_EXECUTION_PROTOCOL`, micro-pilote **2–3**, pilote **10–15 commerces Lomé volontaires**, accompagnement, questionnaire, onboarding, guide, support, `DATA_POLICY`, `INDICATEURS`, LinkedIn draft + video script. **Aucun lancement, recrutement, consentement, test terrain, résultat pilote, satisfaction, vidéo, publication LinkedIn.** Cibles synthétiques seulement : montants ≥95 %, multi-opération ≥90 %, scénarios ≥95 %, global ≥90 %, Advisor diagnostic 100 % traçabilité, corrections sans effet collatéral ≥95 %, Web / WhatsApp critiques 100 %, costs mesured + capped, backup + monitoring + incident + kill switch + stop. Cibles **non atteintes comme résultats pilote** ; contrôles locaux correspondants verts.
- **Operations + staging + rollback :** `test_migrations_chain`, `test_production_readiness`, `test_security_audit_regression`, `test_m4_backup_script`, PR36 + backup checks locaux ; CI inspection `.github/workflows/ci.yml`, `.github/workflows/backup`, PostgreSQL 16 CI ; CI distant non exécutée. Staging séparé + `render` + `render.whatsapp-test` + secrets + DB + backup + monitoring + consent + allowed models + real pilot non. Rollback app + DB + session + events + `forget` + incident + pause + kill switch conditions, production authorization restante.

---

# État initial + périmètre

Au départ `3280e13` committed. Branche créée depuis ce checkpoint, pas `fix-backup-script-versioning`, pas `origin/dev` comme base directe, pas worktree périmé. `git status` propre au départ ; aucune modification utilisateur préexistante. Worktree temporaire PR36 `/tmp/opencode/pr36-audit`, rebase `/tmp/opencode/pr36-rebase`, `audit/pr36-prepilot-rebase`, `/tmp/opencode/pr36-audit`, `/tmp/opencode/pr36-rebase`, PR36 `origin/audit/business-memory`, `ab28573`, base `2e6d83c`. **PR36 originale `ab28573` intacte + temp worktrees non modifiés + no push + no merge + no production. PR #36 must not be merged.**

Mission approuvée `vas y` : Phase 0 + reproduction + correctifs minimaux reproduits + validation autorisée. Exclus : D1 / D4 / D5, PR36, production, staging, render, migration réelle, secrets, paid services, real data, commerce, publication, modèle, suppression, merge, push, pilote. **Toute mission read-only précédente est remplacée par validation reproduction + correctifs minimaux ; aucune modification non reproduite inventée.**

Références sources repo inspectées : `README.md`, `docs/ENVIRONMENT_CONFIGURATION.md`, `docs/ARCHITECTURE_DECISIONS.md`, `docs/BIZSENSE_*`, `docs/BIZSENSE_FINALIZATION*`, `docs/BIZSENSE_PREPILOT*`, `docs/BIZSENSE_LANGUAGE*`, `docs/BIZSENSE_FINANCIAL*`, `docs/BIZSENSE_ADVISOR*`, `docs/audit/BUSINESS_MEMORY_PR36*`, `docs/pilot-lome-10-15`, `backend/app/services`, `backend/app/ai`, `backend/app/models`, `backend/app/schemas`, `backend/app/tests`, `src`, `services/whatsapp-gateway`, `.github`, `render.yaml`. `docs/BIZSENSE_ADVISOR_AUDIT.md`, `docs/BIZSENSE_FINANCIAL_CONSISTENCY_PLAN.md`, `docs/BIZSENSE_FINANCIAL_DECISIONS.md`, `docs/SYSCOHADA*`, `docs/SYSCOHADA_PHASE1_FINAL.md`, `D1`, `D4`, `D5` source documents absent : **non inventés**.

---

# Historique committed + commits de cette session

## Base `3280e13`

- `260d9d8` intelligence + roadmap.
- `9913df8` montants / multi-opération + reversal signs.
- `d2ca463` diagnostics + Context + corpus + pilote.
- `9866f3d` Advisor routing + `cash_drop` + finalization.
- `a90ac68` references commits.
- `88f72a1` Language + PR36 audit + rebase verification.
- `3280e13` trailing whitespace.
- `bf4f12c` P0-1 `CustomerReceivable` corrections, intégrée ; origin `2e6d83c`.
- `3280e13` inclut baseline Finalization + Language + Pre-pilot + P0 + Advisor + Context + corrections + backup + pilot docs.
- Baseline `3280e13` **1693 passed, 19 skipped, 0 failed**, `2872 warnings`, `516.42s`; frontend **277 + build**; WA **37 + typecheck**; targeted + PR36 + backup + migration + security + costs + corpus evidence listée.

## Baseline committed vs mission uncommitted → committed

Au checkpoint `3280e13` lui-même était committed ; modifications validation mission étaient uncommitted ; désormais **commits indépendants** sur `feat/prepilot-internal-validation`, aucun push / merge :

1. **`37a11b9` — `fix(intelligence): clarifier crédit et annulation apport`**
   `backend/app/services/transaction_extraction.py`, `backend/app/services/message_processor.py`, `backend/app/tests/test_internal_validation_regressions.py`.
2. **`796f77f` — `docs: reconcilier validation, corrections et statuts`**
   corrections `docs/BIZSENSE_AI_FINALIZATION_REPORT.md`, `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING.md`, `docs/BIZSENSE_P0_1_RECEIVABLES_REPORT.md`, `docs/BIZSENSE_PILOT_READINESS_REPORT.md`, `docs/BIZSENSE_PREPILOT_COMPLETION_REPORT.md`, `docs/BIZSENSE_WHATSAPP_VALIDATION_REPORT.md`.
3. **`5026ae5` — `docs(validation): ajouter validation pré-pilote interne`**
   `docs/validation/FINANCIAL_DECISIONS_ARBITRATION.md`, `FINANCIAL_E2E_VALIDATION`, `CONVERSATIONAL_VALIDATION`, `ADVISOR_VALIDATION`, `BUSINESS_MEMORY_SECURITY_VALIDATION`, `CHANNELS_VALIDATION`, `VOICE_LANGUAGE_VALIDATION`, `AI_COST_VALIDATION`, `OPERATIONS_BACKUP_VALIDATION`, `PILOT_EXECUTION_PROTOCOL`.
4. **Commit rapport final séparé** — `docs/BIZSENSE_INTERNAL_VALIDATION_REPORT.md`, committé sans push. SHA du commit courant obtenir par `git log -1` ; pas inscrit dans lui-même pour éviter fausse attestation.

Le `git diff` complet inclura base `origin/dev`, historique `3280e13` et session ; `git diff 3280e13...HEAD` isole session. Aucun `dist`, `node_modules`, cache, dump, temp cluster, log ou artifact généré n'est suivi. `dist` ignoré n'est pas committé. `git diff --check`, scan print, scan secrets + trailing whitespace + scope migration + model + production + PR36 exécutés. **Aucun print dans code changed.** `print` provider repo préexistant non modifié.

---

# Anomalies reproduites + TDD

Méthode TDD stricte : test synthétique ajouté et **vu échouer avant correctif**, correctif **minimal reproduit**, test revu, targeted + regression + full verification. Aucun test supprimé, aucun test falsifié, aucun résultat fabriqué, aucun `xfail`, skip nouveau, contournement confirmation, écriture directe, LLM write. Conditions untested marquées `non testé`, `non mesuré`, `non arbitré`, `non validé`, `non déployé`, `non mesuré`, `non disponible`, `donnée manquante`, `conditionnel`.

## Anomalie A — faux nom `Encore`

**Reproduction exacte :** `Le client me doit encore 10 mille.`
**Avant :** faux `customer_name="Encore"` détecté. Aucun nom client n'était explicitement fourni ; `encore` ne peut pas identifier client.
**Cause :** `_detect_customer_name`, `_NAME_FILLER_WORDS`, mots de remplissage ; `encore` absent.
**Correction minimale :** ajout `encore`. `_CREDIT_SALE`, `CREDIT_SALE`, montant `10 000`, type + paiement + client + confirmation logic inchangés.
**Test :** `test_client_me_doit_encore_does_not_invent_customer_name`.
**Après :** `customer_name=None` / vide, clarification `Quel est le nom du client pour cette vente à crédit ?`, `needs_clarification=true`. **Aucun `Encore`, aucun nom inventé, aucun écrit.** Si nom réel explicite, `Koffi`, `Kossi`, `Ama`, `Adjo`, source nom + confirmation.

## Anomalie B — achat « à crédit » faussement vente client

**Reproduction exacte :** `J'ai acheté des marchandises à crédit pour 10 000.`
**Avant :** `TransactionType.CREDIT_SALE`, montant `10000`, type + payment + customer clarifications, `raw_excerpt`, source `J'ai acheté...à crédit`, **faux positif**.
**Cause :** `_looks_like_credit_sale`, keyword `credit`, absence test `purchase` + `customer_sale`, ordre routage `_looks_like_credit_sale` avant `_looks_like_stock_purchase`, token paiement non direction.
**Correction minimale :** `_looks_like_ambiguous_credit_direction`, garde précoce `ambiguous_credit_direction`. Demande précisément `achat fournisseur` vs `vente client à crédit`, montant, paiement, `client` / `fournisseur`. **Aucune nouvelle convention D1 / D4.**
**Tests :**
- `test_achete_marchandises_a_credit_is_ambiguous_credit_direction`
- `test_achete_marchandises_a_credit_is_ambiguous_credit_direction` + montant `10 000`
- `test_achete_marchandises_a_credit_with_customer_payment_cannot_silently_be_cash_sale`, `J'ai acheté...à crédit cash`, no `CREDIT_SALE`, no `STOCK_PURCHASE`.
- `test_achete_marchandises_a_credit_is_ambiguous_credit_direction`, `J'ai acheté des marchandises à crédit`, `J'ai acheté...à crédit pour 10 000`, `J'ai acheté...à crédit pour 10 000 cash`.
**Preserved valid routes :** `Le client a pris...à crédit`, `J'ai vendu...à crédit`, `CREDIT_SALE` explicit customer sale, `STOCK_PURCHASE` + `SUPPLIER_PAYMENT`, `J'ai acheté` + payment **sans `à crédit`**, `INTERNAL_TRANSFER`, `EXPENSE`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `OWNER_CONTRIBUTION`, `PERSONAL_WITHDRAWAL`, `CUSTOMER_REPAYMENT`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`. `J'ai acheté des marchandises à crédit.` sans direction clarification. `J'ai reçu une partie de l'argent hier.` sans montant / total / paiement / `related_receivable` / client / période clarification, rien inféré.

## Anomalie C — paiement partiel `On m'a donné 15 000 sur les 25 000.`

**Reproduction `On m'a donné 15 000 sur les 25 000.` seul :** clarification, no invented total / `amount_paid` / `payment_received` / `amount_due`.
**Reproduction supportée testée :** `J'ai vendu 1 sac de riz à 25 000. On m'a donné 15 000 sur les 25 000.` + paiement `cash` + `client Koffi` + processus `1`.
**Avant reproduction interne initiale :** flux `SaleDraft`, `SaleConversation`, `apply_payment_semantics`, `apply_unit_price_semantics`, `compute_missing_fields`, `compute_ambiguity`, backend `SaleService`, `ConfirmationService`, `_handle_new_sale_attempt`, `_handle_extraction_result` testés.
**Après :** `total=25 000`, `Payé=15 000`, `Reste à payer=10 000`, `Reste à recouvrer` si `CUSTOMER_REPAYMENT`, `amount_paid`, `payment_received`, `paid_in_full=false`, `amount_due`, `original_amount`, `outstanding_amount`, `CustomerReceivable`, `related_receivable_id`, `customer=Koffi`, payment `cash`.
**Test :** `test_partial_payment_on_les_X_keeps_total_paid_and_due`. **Pas nouveau correctif production inventé** ; anomalie déjà supportée prouvée + régression ajoutée. `On m'a donné X sur les Y`, `Pas X mais Y`, `Non, c'était`, `Je voulais dire`, `montant`, `catégorie`, `opération N`, `operation_index`, `_extract_amounts`, `_extract_correction_amount`, `_split_operations`, `_first_amount_in_correction`.

## Anomalie D — `OWNER_CONTRIBUTION` annulation conversationnelle

**Reproduction :** opération `CONFIRMED` `OWNER_CONTRIBUTION`, `amount=5000`, `PaymentMethod.CASH`, account `cash`, `occurred_at` hier synthétique. `Annuler la dernière opération.` + `1`.
**Avant :** backend `_CANCELLABLE_TYPES` supporte `OWNER_CONTRIBUTION`, `_CORRECTABLE_TYPES` aussi, mais conversationnel `_CONFIRMED_CANCELLABLE_TYPES` ne le contient pas ; retour « écris ta vente... » / no reversal.
**Cause :** liste conversationnelle distincte `_CONFIRMED_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `_CORRECTABLE` ; label `_transaction_label`.
**Correction minimale :** ajouter `OWNER_CONTRIBUTION`, label `un apport`. `_CONFIRMED_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, backend `cancel_transaction`, `_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `_CORRECTABLE_TYPES`.
**Test :** `test_conversation_cancel_supports_owner_contribution_already_cancellable_by_backend`.
**Après :** reversal `reversal_of_id=original.id`, `reversal.amount=original.amount`, type `OWNER_CONTRIBUTION`, `CONFIRMED`, effets inversés account + `FinancialSnapshot` + `aggregate_activity`, original `CONFIRMED`, pas `CANCELLED`, pas supprimé. No sale_id + no related_receivable. No type expansion.

## Anomalie E — inexactitudes documentaires reproduites + reconciliation

- **Correction `correct_transaction` inexacte** dans anciens rapports / generated docs : supprimée toute affirmation `correct_transaction` crée `reversal + remplacement`, `reversal + replacement`, `correct_transaction creates reversal + replacement`, `correction reversal + remplacement`.
- Réel `correct_transaction`, `TransactionCorrection`, `TransactionCorrectionRecord`, `transaction_corrections`, `before_json`, `after_json`, `reason`, `actor`, `corrected_at`, `AuditLog`, `audit`, `business_id`, `transaction_id`, `_CORRECTABLE_TYPES`. Original `CONFIRMED`, `reversal_of_id` non accepté, `_existing_reversal_for`, déjà annulé rejeté. Original **n'est pas** reversal + remplacement.
- Réel champs `correct_transaction` **modifiables** : `amount`, `category`, `description`. `TransactionCorrection` schema `TransactionCorrection`, `TransactionCorrectionRead`. **Refusés** : `type`, `account`, `counter_account`, `occurred_at`, `payment_method`, `customer`, `sale_id`, `related_receivable_id`, `reversal`, type sale / receivable, sale linked, receivable linked. `occurred_at` source period preserved. Type + payment + client + type conversion + date conversion **n'existe pas** `correct_transaction`, seulement `apply_correction` pending ou flux sale / receivable dédié.
- `apply_correction`, `_handle_correction`, `_handle_clarification`, `_handle_awaiting_confirmation`, `_handle_cancellation_confirmation`, `_start_cancellation_confirmation`, `_handle_repeat_last_operation`. Réel correction confirmée `TransactionCorrection`, correction pending `PendingConfirmation`, `apply_correction`, `ConfirmationService`, `_is_confirmation`, `_is_correction`, `_is_cancellation`, `1`, `2`, `3`. Inexistent `apply_correction` duplicate shorthand removed.
- Réel `cancel_transaction`, `TransactionCancellation`, `_CANCELLABLE_TYPES`, `_CONFIRMED_CANCELLABLE_TYPES`, `_transaction_label`, `_existing_reversal_for`, `uq_transaction_reversal_of`, `uq_transaction_business_idempotency`. `reversal`, `reversal_of_id`, `reversal.amount`, `reversal.type`, `reversal.account_id`, `reversal.counter_account_id`, `reversal.payment_method`, `reversal.category`, `reversal.occurred_at`, `reversal.description`, `reversal.idempotency_key`, `original retained`.
- `reversal + remplacement` reste **option D5 non arbitrée** dans `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING`, pas comportement `correct_transaction`.
- Symbol hygiene : actual `find_word_amounts`, `shared_occurred_at`, `_transcribe_audio_message`, `_REPEAT_RE`, `_handle_repeat_last_operation`, `_CONFIRMED_CANCELLABLE_TYPES`, `_CANCELLABLE_TYPES`, `_CORRECTABLE_TYPES`, `_handle_turn`, `_handle_extraction_result`, `render_fallback`. Inexistent shorthand + wrong handler + printing + render + reversal + source + destination + transcription + repeat + cancellation entries removed.
- `render` generated `render_fallback`, no production. Canal `render` n'est pas production.
- `CustomerReceivable.outstanding_amount`, not `Sale.amount_due`, `original_amount`, `partial`, `partially_paid`, `settled`, `open`.
- Branch shorthand corrected to `feat/prepilot-internal-validation`.
- Committed status P0 corrected : `bf4f12c`, `3280e13`, historical P0 vs current commits ; no false `travail local non commité`.
- Current test counts corrected **1698 +19** ; baseline **1693 +19** preserved ; **277**, **37**, **141**, **271**, **103**, **167**, **135**, **190**, **73 +2**, PR36 **16 + relevant rebase outputs** ; no invented tests.
- `migration` corrected head `0037_product_image_url`, PR36 `0038`, no production.
- `backup` corrected `pg_dump`, `pg_restore`, SHA256, `tables_compared=45`, PG18 local, CI PG16 inspection, not production ; no `match` invented beyond output.
- `PR36` verdict corrected F1–F9, not acceptable in current form, no merge.
- No model name + maker in report. No `render`, production, print, secrets, generated artifacts, real data.
- `D1`, `D4`, `D5` no invention.

---

# Vérification mesurée

Toutes commandes locales, horloge repo `2026-12-09`, timezone `Africa/Lome`, FCFA `XOF`, synthetic DB. Source period + confiance + limitations dans reports, pas seulement conclusions.

## Backend complet

```bash
cd backend
"/home/nestor/Documents/Bizsense ai/backend/.venv/bin/python" -m pytest -o addopts='' -q app/tests
```

**Output réel :**
```text
1698 passed, 19 skipped, 2876 warnings in 559.28s (0:09:19)
EXIT_CODE=0
```
**Fails 0. Baseline `3280e13` :** `1693 passed, 19 skipped, 0 failed`, `2872 warnings`, `516.42s`. Current +5 tests `test_internal_validation_regressions`. Skips préexistants. Warnings préexistants + additionnels synthetic, pas failures cachées. Full `app/tests`, pas sous-ensemble.

**Required separate output réel :**
```bash
test_migrations_chain test_production_readiness test_security_audit_regression
test_ai_budgets test_ai_usage_service test_admin_ai_usage test_m4_backup_script
```
```text
92 passed, 2 skipped, 105 warnings in 33.37s
EXIT_CODE=0
```
Inclus `test_migrations_chain`, `test_production_readiness`, `test_security_audit_regression`, `test_ai_budgets`, `test_ai_usage_service`, `test_admin_ai_usage`, `test_m4_backup_script`, `migration`, `backup`, security, AI costs. Full backend inclut `test_business_memory` absent current repo ; `test_business_memory` PR36 testé worktree séparé.

**Tentative command error honnête :** checkpoint liste `test_ai_usage`, mais repo réel `test_ai_usage_service`. Une tentative explicit `test_business_memory` current repo exit 4 `file or directory not found`, aucun test exécuté ; corrected target `test_business_memory` PR36 worktree + current test selection ; **full backend + corrected required tests pass.** Une préliminaire backup `postgresql://` target erreur `ModuleNotFoundError: psycopg2`, corrected `postgresql+psycopg://`, backup verify output `status=ok`. No product test failure remains.

## Targeted verified results session

- Financial reliability + correction + reversal + snapshot + receivables + sale + multi + `test_internal_validation_regressions` : **167 passed**.
- Conversation + Language + voice + proactive + Advisor + extraction + corrections + repeat + replay + `test_internal_validation_regressions` : **271 passed**.
- Advisor diagnostic + Finalization diagnostic + data quality + Business + weekly + P0 + correction : **103 passed**.
- Channels web + WA + proactivity + Context + diagnostic + voice + replay : **141 passed**.
- Internal validation currently : **5 passed**, included full **1698**.
- Correction / cancellation conversation + phase + `OWNER_CONTRIBUTION` : **29 passed**.
- `test_prepilot_language_intelligence` : **135 passed**.
- Finalization original + corrections + diagnostic + data quality + reliability + language + P0 + extra corpus : **190** baseline + extras ; full current includes.
- AI `test_ai_budgets`, `test_ai_usage_service`, `test_admin_ai_usage` : **73 passed + 2 skipped**.
- Production + security + migration checkpoint : **18 passed** ; current separate **92 +2**.
- `test_migrations_chain` + backup + production + security + AI + `test_business_memory` checkpoint + PR36 separate.

## Frontend + build

```bash
npm test
npm run build
```
```text
# tests 277
# pass 277
# fail 0
# cancelled 0
# skipped 0
# todo 0
✓ built in 3.57s
EXIT_CODE=0
```
Vite output generated `dist`, ignored + uncommitted.

## WhatsApp Gateway

```bash
cd services/whatsapp-gateway
npm test
npm run typecheck
```
```text
# tests 37
# pass 37
# fail 0
# cancelled 0
# skipped 0
# todo 0
typecheck tsc --noEmit
EXIT_CODE=0
```
**`linked=false`.** No real provider. `render.whatsapp-test` unchanged. Baileys + `services/whatsapp-gateway`, `_LANGUAGE`, `render`, print scans no.

## PR36 temporary verification no merge

```bash
cd /tmp/opencode/pr36-audit/backend
pytest app/tests/test_business_memory.py
```
```text
16 passed
```

```bash
cd /tmp/opencode/pr36-rebase/backend
pytest app/tests/test_business_memory.py app/tests/test_business_context_engine.py app/tests/test_migrations_chain.py
```
```text
26 passed
```
Checkpoint outputs **F1 temp rebase `test_business_memory` + `test_business_context_engine` + `test_migrations_chain` + diagnostic 59 passed**; **`test_business_memory` + `test_migrations_chain` 20 passed**; **production + security + migration 18 passed**; **F1 `0038`, conflicts `conversation_orchestrator`, `conversation_planner`, migration `0037`, `0038`, `memory_block`, `business_context`, `render`, `render_fallback`, `ConversationPlanner`, `_user_payload`, `plan`, `memory`, `context`, `_recent_context`, `ConversationPlannerError`, `format_memory_block`, `json`.** No PR36 `render`, `render`.

Original PR36 `13` files +2660 / -9. `0037_business_memory_facts` collision `0037_product_image_url`. Temp renumber `0038_business_memory_facts`, `down_revision=0037_product_image_url`, `revision`, `down_revision`, `Revises`. Temp rebase `4467cc6` checkpoint. Full PG + concurrency + backup + full rebase + security + numeric + render + retention + consent + D1 / D4 / D5 + human authorization not.

## Backup isolated re-test

Repo scripts `backend/scripts/backup_database.py`, `backend/scripts/verify_backup.py`. `pg_dump`, `pg_restore`, `.sha256`, `sha256`, `_sha256`, `_fingerprint`, `_tables`, `_match`, `_checksum`, `_restore`, `_schema`, `_migration`.

```bash
# PostgreSQL 18.7 temporary, source + target separate, no production
alembic upgrade head
backend/scripts/backup_database.py ...
backend/scripts/verify_backup.py \
  --dump SYNTHETIC.dump \
  --source-url "postgresql+psycopg://bizsense@127.0.0.1:55439/bizsense" \
  --target-url "postgresql+psycopg://bizsense@127.0.0.1:55439/bizsense_restore"
```
**Current output** `sha256: ok`, `alembic_version: 0037_product_image_url`, `status=ok`, `tables_compared=45`, **every table `match=true`, rows=0 synthetic empty DB**. Checksum + pg_restore + alembic + source / target fingerprints. Source + target disjoint + empty + no source overwrite. Created + restored separate temp cluster `/tmp/opencode`, cluster stopped. **Baseline checkpoint** `3280e13` PG18.7 `tables_compared=45`, checksum + content `match=true`, `users`, `businesses`, synthetic rows.
**Output requirement `python backend/scripts/verify_backup.py` bare cannot run:** actual CLI `--help`, required `--dump` + `--target-url`, optional `--source-url` / `--skip-compare`. Not claim bare output.

**CI inspection** `.github/workflows/ci.yml`, `.github/workflows/backup`, `backup.yml`, `render`, `render.yaml`, `docs/BACKUP_AND_RESTORE`, `docs/BIZSENSE_BACKUP_MONITORING_REPORT`. Backup scheduled `backup.yml`, artifact `.dump*`, retention 30 in repo not production validated.

## Final hygiene

```bash
git diff --check
git diff
git diff origin/dev...HEAD
git diff 3280e13...HEAD
git diff --name-only
git status --porcelain=v1 -b
git ls-files 'dist/*' 'dist/**' '*.pyc' 'node_modules/*'
```
`git diff --check`, trailing whitespace scanner, secret scanner + print scanner + no generated artifacts + no `.env` + no `real data`. Secret scan patterns private keys, `sk-`, GitHub tokens, Slack tokens, `AKIA`, nonempty sensitive env assignments, `api_key`, `secret`, `password`, `token` value patterns. **No match.** No `.orig`, `.rej`, `.tmp`, generated dumps, `dist` commits. No `print`. `render`, `render`.
**No source `.py`, service, frontend, config, `render`, `.env`, `alembic`, migration, model, secret, financial table, `CustomerReceivable`, `Transaction`, `Sale`, `StockMovement`, `DailyAccountClose`, `Customer`, `Supplier`, `Product` diff except `backend/app/services/transaction_extraction.py`, `message_processor.py`, tests.** Backend `render`, `render`. `CustomerReceivable.outstanding_amount`. No financial convention.

---

# Scénario matrice A–J

| Scénario | Evidence source + test | Résultat mesuré | Limites / conditions |
|---|---|---|---|
| **A — Financier exact + confirmation** `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `OWNER_CONTRIBUTION`, `PERSONAL_WITHDRAWAL`, `INTERNAL_TRANSFER`, `CASH_BALANCE_DECLARATION`, `MOBILE_MONEY_BALANCE_DECLARATION`, `CASH`, `MOBILE`, FCFA `XOF`, montants French + accents + typo, `30 mille`, `50 mille`, `1,5k`, `2,5k`, `30k`, `1,5 million`, `1 million`, `2 millions`, `1 250 000`, `1 250 000`, `1,25`, `1m` reject, `mille mille`, invalid `0`, negative, `demain`, `aujourd'hui`, `hier`, `pr`, `ajd`. | `test_amount_and_multi_operation_reliability`, `test_prepilot_language_intelligence`, `test_internal_validation_regressions`, `test_phase2_extraction`, `test_phase3_task3`, `test_lot*`, `test_sale*`, `test_conversation*`, `test_transaction_service`, `test_financial_snapshot`, Finalization `fin-*`, `multi-*`, Confirmation `_handle_extraction_result`. | PASS synthetic automated; targeted **167 +271 +135 +190** + full **1698**. Amount exact + multi-op targets are measured on synthetic corpus, **not pilote accuracy**. No invented amounts. `On m'a donné...`, `J'ai acheté...à crédit`, `Le client...`, `J'ai transféré...` scenarios. | No real source reconciliation, Lomé oral, pilote measurement, `D1`, `D4`, `D5`. `1m` no auto million. `mille`, `k`, `F`, `FCFA`, `XOF`. |
| **B — Correction + annulation + reversal + idempotence** `apply_correction`, `correct_transaction`, `cancel_transaction`, `cancel_pending`, `TransactionCorrection`, `TransactionCancellation`, `reversal`, `reversal_of_id`, `_existing_reversal_for`, `uq_transaction_reversal_of`, `_REPEAT_RE`, `_handle_repeat_last_operation`, `1`, `2`, `3`, `montant`, `catégorie`, `type`, `moyen`, `client`, `opération N`, `Non`, `Pas X mais Y`, `Je voulais dire`, `En fait`. | `test_phase6_transaction_correction`, `test_lot2_financial_corrections`, `test_lot3_financial_integrity_invariants`, `test_p0_2_reversal_signs`, `test_pg_financial_concurrency`, `test_repeated_confirmation_is_idempotent`, `test_voice_multi_turn`, `test_conversation_cancel_supports_owner_contribution_already_cancellable_by_backend`, sale + receivable cancellation. | PASS local + PG tested baseline + `29 +167 +271`. `correct_transaction` only `amount` / `category` / `description`, `reason`, `TransactionCorrection`, `AuditLog`, delta balance, `occurred_at` preserved. `cancel_transaction` reversal + inverse + `reversal_of_id`, `_CANCELLABLE_TYPES`, original retained, `OWNER_CONTRIBUTION`. No reversal + remplacement for correction. `_CORRECTABLE_TYPES`. Replay returns existing, no double. | No cancellation type expansion. `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, sale-linked, receivable-linked, `reversal`, `CASH_BALANCE`, `MOBILE_BALANCE`, clôture dédié. Correction date not `correct_transaction`. D5. Real concurrent clients pilot not. |
| **C — Créances + remboursement + source** `CustomerReceivable`, `original_amount`, `outstanding_amount`, `settled`, `partially_paid`, `partial`, `open`, `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `related_receivable_id`, `customer_id`, `source_message_id`, `receivable_rules`, `is_open_receivable`, `receivable_remaining`, `sum_open_receivables`, `assess_receivable`, `has_inconsistent_receivable_state`. `Sale.amount_due` is **not** source. | P0-1 `test_p0_1_receivables_consistency`, P0-2 `test_p0_2_reversal_signs`, `test_phase4_p0_receivables`, `test_phase4_p0_reconciliation`, `test_phase5_p0_financial_snapshot`, `test_lot8_repayment_preview`, `test_ai_finalization_corpus`. | PASS **167 +103 +190 + full**. Partial `25 000`, paid `15 000`, `10 000`. Total + remboursement reversal + correction + repayments after + reversal remboursement + `repayments_total`, `repayments_count`, `unlinked_repayment_count`, `receivable_history_inconsistent`, `_receivables_summary`, `as_utc`. `partial` read alias not written. `settled`, `partially_paid`. `reversal` sale + remboursement no double. | Conditions source période, paiement `due_date`, `occurred_at`, `settled`, `partial`, `partially_paid`, `D5`. No invented total / paid / `reste`. `CustomerReceivable` incohérent excluded + diagnostic. Real reconciliation not. |
| **D — Advisor diagnostic** `BusinessReasoningService`, `BusinessDiagnostic`, `detect_diagnostic_kind`, `build_diagnostic`, `answer_business_intelligence`, `_handle_turn`. Kinds `cash_drop`, `cash_gap`, `overdue_receivables`, `receivables_accumulation`, `expense_rise`, `activity_drop`, `data_quality`. Structure `Diagnostic`, `Période`, `Observation`, `Preuves`, `Causes possibles (à vérifier)`, `Confiance`, `Limites`, `Action recommandée`, `fact`, `hypothesis`, `conditionnel`, source `CONFIRMED`. | `test_advisor_structured_diagnostics`, `test_ai_finalization_corpus_diagnostic*`, `test_ai_finalization_corpus_diagnostics`, `test_ai_finalization_corpus_data_quality`, `test_diagnostic_bypasses_llm_planner`, `test_business_reasoning`, synthetic scenarios cash + sales + receivables + expenses + margin + periods + inconsistent. | PASS **103 +141 +190 + full**. Deterministic diagnostic checked **before optional Conversation Planner**. No LLM invented numbers. `_expense_categories`, `_receivables`, `_cash_movement`, `_negative_accounts`, `_period_totals`. `format_fcfa`. Source `business_id`. Conversation read-only `TOOL_SPECS`, `render_fallback`, `answer_is_grounded`, no writes. `Décaissements` added `cash_drop`. | No invented `margin` diagnostic kind / `pricing` / `customer` / `supplier` / `stock` / `return` / `prediction`. Separate `_MARGIN`, `gross_margin_estimate`, `gross_margin_note`, `_gross_margin`, `margin_note`, `cost_price_snapshot`, source coût manquant. Gross margin not net profit. No proof causes. D1 / D4 / D5 + real diagnostic accuracy not. Context `ConversationContext`, `_recent_context`, `_FOLLOWUP`, `m9` proactivity. |
| **E — Language intelligence** French accents / unaccented, typo `vandu`, `remboursment`, `rembourssement`, `jai`, `ajd`, `aujourdhui`, `pr`, `svp`, `stp`, `bjr`, `slt`, `FCFA`, `F`, `XOF`, `Lomé`, `Africa/Lome`, `Koffi`, `Flooz`, `TMoney`, `MoMo`, `Orange Money`, `mix by yas`, `cash`, `momo`, `flooz`, `tmoney`, `wave`, `om`. French amounts + date + payment + type + category + client + source + source period. | `test_prepilot_language_intelligence` **135**, `test_ai_finalization_corpus`, `test_conversational_intelligence`, `test_phase`, `test_lot`, `test_amount`, `test_mission`, original vs corrected accents, `_normalize`, `_normalize_for_match`, `_collapse_repeated_words`. | PASS synthetic. `MINA`, `EWE`, `UNAVAILABLE`, `VALIDATED_LOCALES={fr}`, `RECOGNIZED_LOCALES`, `ENGLISH`. `FRENCH`. No real Lomé accent + regional speech claim. | Mina (Gen), Éwé + accents Lomé + real native + real transcription + pilot `non testé`. No `SYSCOHADA`. No invented `mille`, `million`, `milliard`, `cent`, `k`, `m`, `F`, `FCFA`. `1m`, `mille mille`, `million million`, `milliard milliard`, `cent cent`, invalid, future `demain`. `occurred_at`. |
| **F — Voice** web `MediaRecorder`, `Speech`, WAV + `_transcribe_audio_message`, `_validate_media_url`, `_get_audio_bytes`, `_handle_turn`, `VOICE_CHANNEL`, `WA`, `render`, `_transcribe_audio_message`, `audio`. Scenarios `J'ai vendu`, `J'ai payé`, `Non`, `montant`, `catégorie`, `moyen`, `client`, `1`, `2`, `3`, `Annuler`, `_handle_correction`. `_collapse_repeated_words`. | `test_voice*`, `test_lot3_voice_corrections`, `test_voice_channel`, `test_voice_pending_decisions`, `test_voice_sale_decisions`, `test_voice_intelligence_integration`, `test_phase3_task4`, `test_phase_h`, `test_mission11`, `test_mission13`, WA `sendAudioTurn`, frontend. | PASS synthetic `141 +271 + full` + WA `37`. Confirmation + correction + cancellation + no accidental + `claim_turn`, `complete_turn`, `reject_turn`, `mark_outcome_unknown`, `replay`, `in_progress`, `outcome_unknown`, `rejected`, `IDEMPOTENCY_KEY_PATTERN`, no auto retry. | `non mesuré`, real voice `non testé`, real accents + `WER` + `native_reviewer`. Real provider + consent + retention + session + cloud + production + pilot `non`. No silent fallback auto retry. |
| **G — Canaux + proactivité + replay** web + `_handle_turn` + `process_inbound_message`, WA `services/whatsapp-gateway`, Baileys `linked`, interactive, `source_message_id`, `external_message_id`, `_REPEAT_RE`, `_handle_repeat_last_operation`, `conversation_serialized`, `_lock_transaction_row`, `_lock_transaction_accounts`. | `test_mission11`, `test_mission13`, `test_internal_whatsapp`, `test_phase6_whatsapp`, `test_phase10`, `test_proactive`, `test_phase3`, `test_multiple_pending`, `test_voice`, `test_phase`, WA `interactive`, `voice`. | PASS local `141 +37 +271 + full`. Web + WA same `_handle_turn`. Duplicate / conversation in progress / `outcome_unknown` / retry / replay / correction / cancel / `1`,`2`,`3`. Proactivity `m9`, `dedup`, `scheduled`, `whatsapp_consent`, `quiet`, `pause`, `fact`, `estimate`, `hypothesis`, no-write. Pilot kit. | `linked=false`. No real WA + QR + phone + session + send/receive + interactive + voice + render + retention + consent + `SUPPORT`. Proactivity no proof `D1`,`D4`,`D5`. `CANCELLATION_PENDING_KIND`. No auto retry after `outcome_unknown`. |
| **H — Business Memory PR36** Original + temp rebase review F1–F9. `BusinessMemoryFact`, `record_fact`, `confirm_fact`, `verify_fact`, `forget`, `forget_all`, `forget_all_facts`, `provisional`, `confirmed`, `superseded`, `expired`, `active_key`, `supersedes_id`, `idempotency`, `source`, `retention`, `business_id`, `_check_subject_owner`, `_check_source`, `_assert_not_sensitive`, `_validate_value`, `_value_text`, `format_memory_block`. | `test_business_memory` original **16** + rebase `test_business_memory` + `test_business_context_engine` + `test_migrations_chain` **26** + checkpoint **59 +20 +18**, docs `docs/audit/BUSINESS_MEMORY_PR36*`. | **Not acceptable in current form.** Tests prove partial mechanics not full acceptance. F1 `0037` collision `0038`; F2 base + reverts; F3 `source_message_id`, `source_transaction_id`, `created_by_user_id`, `product_id`, `customer_id`, `supplier_id`, `product.preferred_supplier`, `_check_source`, source scope; F4 `_SENSITIVE_SUBSTRINGS`, PII + secrets + `_assert_not_sensitive`, `_validate_value`, subject; F5 injection + format + `[confirmé]`, `\n`, `render`, `format_memory_block`; F6 numeric + `_reply_numbers_are_grounded`, `memory_text`, `memory_block`, `fact`, `hypothesis`, `estimate`, `provisional` / `confirmed`, `render_fallback`; F7 retention + expire + `forget`, consent + backup + legal; F8 `ConversationPlanner`, `_user_payload`, `render`, `rendered_context_chars`, `max_input_chars`, `memory_block`, `business_context`, `ConversationContext`, context + budget + injection + conflict; F9 `capture_stated_facts`, `_SUPPLIER_STATEMENT_RE`, `_PURCHASE_PRICE_RE`, `_SALE_PRICE_RE`, `_handle_turn`, `_handle_new_sale_attempt`, `sale`, `Sale`, explicit confirmation. | No memory financial write + no unconfirmed + no leak + backup etc. No F1–F9 silently accepted. No PR36 merge / `render`. `business_id`, `Transaction`, `CustomerReceivable`, `Sale`, `StockMovement`, `Supplier`, `SupplierDebt`, `SupplierDebtPayment`, `Product`, `Customer`, `User`, `Message`, `Business`. D1/D4/D5 retention not. |
| **I — Coûts + modèles + budgets + security + backup + operations** `AIUsageRecord`, `AIPrice`, `AIQuota`, `AIBudget`, `AIBudgetReservation`, `AI_GATEWAY_ALLOWED_MODELS`, `ai_prices`, `cost_kind`, `actual_cost`, `estimated_cost`, `token_measurement`, `latency_ms`, `render`. | AI **73 +2 +92 +full**, `test_ai_budgets`, `test_ai_usage_service`, `test_admin_ai_usage`, `test_migrations_chain`, `test_production_readiness`, `test_security_audit_regression`, `test_m4_backup_script`, backup temp. | PASS synthetic budget + backup + security. **AI costs `non mesuré`.** Model config unchanged. Migration `0037`. Backup `45`. RPO/RTO `non mesuré`. Secrets no changes. `render` no. No production. | Real provider + official pricing + facture + hard caps + actual `AIUsageRecord` + latency + Lomé + voice + real pilot. Backup production + monitoring + offsite + key + retention + restore + responsible + `render`. Staging + rollback. CI PG16 inspection no actual PG16 production. |
| **J — Pilote contrôlé Lomé** kit `docs/pilot-lome-10-15`. 10–15 volontaires ; micro-pilote 2–3 accompagnés ; Lomé ; FCFA ; source reconciliation ; synthetic first ; consent ; `DATA_POLICY`; retention + `forget`, export, deletion, withdrawal, support, `SUPPORT`, incident, `kill switch`, stop, `rollback`, `business_id`, `micro-pilote`, `satisfaction`. Onboarding + `USER_GUIDE`, `QUESTIONNAIRE`, `SELECTION_CRITERIA`, `INDICATEURS`, `LINKEDIN_POST`, `VIDEO_SCRIPT`. | `docs/BIZSENSE_PILOT_READINESS_REPORT`, `docs/BIZSENSE_PREPILOT_COMPLETION_REPORT`, `docs/validation/PILOT_EXECUTION_PROTOCOL`, `docs/pilot-lome-10-15`. | `READY FOR INTERNAL TESTING` ; pilot kit prepared, **not launched**. D1/D4/D5 + PR36 + backup + costs + security + production + WhatsApp + voice + language + real reconciliation + human gates. No LinkedIn published + no video shot + no real sample. | Requires explicit separate authorization, commerce consent, contract `DPA`, retention, data legal, monitoring, support, backup restore, caps, production env, session `render`, native Lomé + Mina/Éwé if offered, real accuracy + pilot results. `READY FOR CONTROLLED CLOSED PILOT` not claimed. |

---

# Analyse financière

## Ce qui est prouvé sans inventer convention

- **Confirmation unique :** `PendingConfirmation`, `Conversation`, `ConversationState`, `TransactionOperationDraft`, `PendingConfirmationPayload`, `_handle_extraction_result`, `create_pending_confirmation`, `get_active_pending_confirmation`, `_handle_awaiting_confirmation`, `_handle_correction`, `_handle_clarification`, `_handle_cancellation_confirmation`, `apply_correction`, `confirm_pending`, `ConfirmationService`, `TransactionService`, `SaleService`, `SaleConversationService`, `ReceivableService`.
- Financial writes backend validated + calculated. LLMs never write financial tables. No LLM amount/name/category/payment/type/client/supplier/source/date invention.
- `_extract_amounts`, `find_word_amounts`, `_validate`, `_validate`, `_recalc`, `_detect_occurred_at`, `_has_explicit_date`, `shared_occurred_at`, `_detect_occurred_at`, `_find`, `_detect_occurred`. `occurred_at`, source period, `_period`, `_comparison_pair`, `_period_activity`, `_period_totals`, `_answer_day_summary`, `_answer_month_summary`, `_answer_top_expenses`, `_answer_receivables`, `_answer_stock`, `_answer_weekly_changes`, `_answer_data_quality`.
- Type `_looks_like_sale`, `_looks_like_expense`, `_looks_like_stock_purchase`, `_looks_like_supplier_payment`, `_looks_like_credit_sale`, `_looks_like_ambiguous_credit_direction`, `_looks_like_merchant_refund`, `_looks_like_owner_contribution`, `_looks_like_transfer`, `_looks_like_repayment`, `_detect_transfer_accounts`.
- Reversal `_transaction_impact` ; effets inversés + counted once. No wrong shorthand.
- **Reversal signs + corrections + snapshots + `render`.** `cancel_transaction`, `_CANCELLABLE_TYPES`, `_INFLOW_TYPES`, `_OUTFLOW_TYPES`, reversal `INTERNAL_TRANSFER`, `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, `CUSTOMER_REPAYMENT`, `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `PERSONAL_WITHDRAWAL`, `OWNER_CONTRIBUTION`, `reversal`, `repayments_after`, `_repayments`, `reversal`.
- `cash`, `mobile`, `cash_sale`, `mobile_money_sale`, `_cash`, `_mobile`, `_inflow`, `_outflow`, `_cash_gap`, `cash_gap`, `inflow`, `outflow`, `revenue`, `expenses`, `mobile_money_fee_total`, `MOBILE_MONEY_FEE_CATEGORIES`, `is_mobile_money_fee`.
- `original_amount`, `outstanding_amount`.
- `DailyAccountClose`, `close_date`, `period_start`, `period_end`, `_start_of_day`, `_end_of_day`, `business_today`, `business_now`, `Africa/Lome`, `XOF`, `FCFA`.

## Confidentialité + `business_id`

`business_id`, `user_id`, `account_id`, `customer_id`, `supplier_id`, `product_id`, `related_receivable_id`, `sale_id`, `transaction_id`, `source_message_id`, `external_message_id`, `conversation_id`, `reversal_of_id`. Server injects scope. No tenant crossing. No secret in prompts / logs / notes / commits / messages. No raw pilot data in repo. No `.env`. No production read.

# Langue + corpus exact

`docs/BIZSENSE_LANGUAGE_INTELLIGENCE_REPORT`, `docs/validation/CONVERSATIONAL_VALIDATION`, `docs/validation/VOICE_LANGUAGE_VALIDATION`.
Corpus `backend/app/tests/corpus/ai_finalization`, `test_ai_finalization_corpus`, `test_ai_finalization_corpus_corrections`, `test_ai_finalization_corpus_diagnostics`, `test_ai_finalization_corpus_data_quality`, `test_amount_and_multi_operation_reliability`, `test_prepilot_language_intelligence`, `test_internal_validation_regressions`.
**`3280e13`; branch `feat/prepilot-internal-validation`.**
`correct_transaction`, `cancel_transaction`, `reversal`, `apply_correction`.
**No accented originals destroyed.** `_normalize`, `_normalize_for_match`, Unicode NFKD + conservative accented / unaccented matching. No `mille`, `million`, `milliard`, `cent`, `k`, `F`, `XOF`, `FCFA`, `m`, `1m`, `mille mille`, `million million`, `milliard milliard`, `cent cent`. No type / number invention. `_split_operations`, `_merge`, `render`.

# Advisor + P0 + Financial + Language + Voice + Channels + Memory + Costs + Backup + Pilot

Detailed links, not replacing evidence :

- `docs/validation/FINANCIAL_DECISIONS_ARBITRATION.md`, `docs/BIZSENSE_FINANCIAL_DECISIONS_PENDING.md`, `docs/ARCHITECTURE_DECISIONS.md`.
- `docs/validation/FINANCIAL_E2E_VALIDATION.md`.
- `docs/validation/CONVERSATIONAL_VALIDATION.md`.
- `docs/validation/ADVISOR_VALIDATION.md`, `docs/BIZSENSE_ADVISOR*` if committed + `docs/audit`.
- `docs/validation/BUSINESS_MEMORY_SECURITY_VALIDATION.md`, `docs/audit/BUSINESS_MEMORY_PR36_AUDIT.md`, `docs/audit/BUSINESS_MEMORY_PR36_REBASE_VERIFICATION.md`, `docs/BIZSENSE_MEMORY*` if committed.
- `docs/validation/CHANNELS_VALIDATION.md`, `docs/BIZSENSE_WHATSAPP_VALIDATION_REPORT.md`.
- `docs/validation/VOICE_LANGUAGE_VALIDATION.md`, `docs/BIZSENSE_LANGUAGE_INTELLIGENCE_REPORT.md`.
- `docs/validation/AI_COST_VALIDATION.md`, `docs/BIZSENSE_AI_FINALIZATION_REPORT.md`.
- `docs/validation/OPERATIONS_BACKUP_VALIDATION.md`, `docs/BIZSENSE_BACKUP_MONITORING_REPORT.md`, `docs/BACKUP_AND_RESTORE.md`.
- `docs/validation/PILOT_EXECUTION_PROTOCOL.md`, `docs/pilot-lome-10-15`.

# Anomalies connues + risques

1. D1 / D4 / D5 + source absente + retention + convention légale / comptable + `render`.
2. Real pilot accuracy / correction / reconciliation / satisfaction `non mesuré`. No fabricated pilot.
3. PR36 F1–F9 `0038`, migration + conflicts + security + numeric + `memory_block` + `render`, retention + source + consent + confirmation + F2 + F3 + F4 + F5 + F6 + F7 + F8 + F9.
4. Production + staging + `render` + CI remote + CDN + monitoring + `render` + `Sentry` + `Grafana`, secrets + responsible + process + rollback.
5. Backup offsite + encryption + key + `retention`, `RPO`, `RTO`, monitoring + restore real + `render`, `PG16`, `PG18`, `pg_dump` server match, `Roles/globals`, `Baileys`, `WHATSAPP`, `session`. No backup-critical issue considered resolved production.
6. WhatsApp `linked=false`, real `Meta`, `Baileys`, QR, `render`, real accounts + phone + session + allowlist + consent + test + `render`.
7. Voice + language real transcription + `WER`, native `Lomé`, `Mina`, `EWE`, `UNAVAILABLE`, no real accent, no provider + retention.
8. Cost `non mesuré`, no `ai_prices`, `AIPrice`, facture, caps hard stop + global + merchant + feature + `AIBudget`, `AIBudgetReservation`, `render`, no `model`, no paid.
9. No `render`, no `render`.
10. Source documents `docs/BIZSENSE_ADVISOR_AUDIT`, `docs/BIZSENSE_FINANCIAL_CONSISTENCY_PLAN`, `docs/BIZSENSE_FINANCIAL_DECISIONS`, `docs/SYSCOHADA_PHASE1_FINAL`, `docs/SYSCOHADA`, `docs/BIZSENSE_FINALIZATION` absent not invented.

# Questions humaines indispensables

## Financier D1/D4/D5 + cancellation/correction

1. D1 CA brut / net / encaissé ; retour ; reversal ; return partiel ; return remboursé ; `CASH_SALE`, `MOBILE_MONEY_SALE`, `CREDIT_SALE`, reversal + remboursement, `CUSTOMER_REPAYMENT`, original + reversal.
2. D4 `EXPENSE`, `STOCK_PURCHASE`, `SUPPLIER_PAYMENT`, `frais_mobile_money`, `mobile_money_fee_total`, `mobile_money_fees_total`, `MOBILE_MONEY_FEE_CATEGORIES`, `is_mobile_money_fee`, `_CATEGORY_HINTS`, `Flooz`, `TMoney`, `MoMo`, `cash`, `momo`, `wave`, `orange money`, `mix by yas`, `om`, `Frais`, `commission`.
3. D5 `occurred_at`, `created_at`, `sale_date`, `due_date`, `reversal_at`, `corrected_at`, `closed_at`, `period_start`, `period_end`, `_detect_occurred_at`, `_has_explicit_date`, `_period`, `_start_of_day`, `_end_of_day`, `settled`, `partial`, `partially_paid`, `open`, `_is_overdue`, `due_today`, `overdue`, `without_due_date`.
4. Correction simple vs reversal + remplacement D5 ; `correct_transaction`, `cancel_transaction`, `occurred_at`, date originale / correction / période courante / période originale + clôture `DailyAccountClose`, `repayments_after`.
5. Retention + `D1`, `D4`, `D5` + `render`.

## PR36 + memory human authorization

F1 migration `0037`, `0038`, `0037_product_image_url`, `0037_business_memory_facts`, `0038_business_memory_facts`. F2 base + reverts + PR source. F3 source scope `_check_source`. F4 sensitive data. F5 injection. F6 numeric + provisional + `render`. F7 retention + consent + forget + expiry + backup + audit + legal. F8 rendered context + max input + output + truncation + `render`. F9 confirmation + `capture_stated_facts`. No `render`. Separate PR update + full verification + explicit merge authorization. No production.

## Ops + pilot human authorization

Backup destination + `render` + encryption + key + retention + `RPO` + `RTO` + monitoring + restore + responsible + `DPA`, secrets + `render` + PG version + migration + `render` + rollback. Production + staging + render + deploy + production migration + pilot + recruitment + real data + consent + retention + micro-pilote + commerce + `SUPPORT` + incident + kill switch + provider + `AI` + `AIPrice` + `AIUsageRecord` + `AIBudget` + hard caps + `render`. Separate explicit human + commerce + legal + security + accounting + métier + field test + provider authorization.

# Recommendation livraison

**Keeping branch `feat/prepilot-internal-validation`. Worktree preserved. Changes committed independently. No push. No merge. No PR. No discard.**

Final status : **`READY FOR INTERNAL TESTING`, not `READY FOR CONTROLLED CLOSED PILOT`, not `READY FOR EXPANDED PILOT`, not `READY FOR CLOSED PILOT`, not `READY FOR EXPANDED PILOT`.** Unless human + commerce + technical + operations + financial arbitration + real reconciliation + pilot + legal + backup + costs + production gates are explicitly satisfied, no higher status. No `READY FOR CLOSED PILOT`. No anomaly financier critique reproduit non corrigé parmi tested scope ; **D1/D4/D5, PR36, backup production, pilot réel, security + leak + unconfirmed production proof restent bloquants pilote**.
