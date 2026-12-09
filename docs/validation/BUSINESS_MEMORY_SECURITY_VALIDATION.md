# PR #36 Business Memory — sécurité + validation + revue intégration

**Date :** 2026-12-09
**Verdict :** **non acceptable en l'état ; acceptable sous conditions uniquement après F1–F9 + `0038`, rebase + sécurité + backup + autorisation humaine. Ne pas fusionner.** Pilote non autorisé.

**PR original** `origin/audit/business-memory` `ab28573`, base `2e6d83c`, ouverte, **non modifiée / non rebasée / non fusionnée**. Branche mission `feat/prepilot-internal-validation`, base `3280e13`. Production intacte.

**Worktree temporaire** `/tmp/opencode/pr36-audit` original read-only. **Worktree rebase temporaire** `/tmp/opencode/pr36-rebase`, branche `audit/pr36-prepilot-rebase`, not pushed + not merged.

Sources : `docs/audit/BUSINESS_MEMORY_PR36_AUDIT.md`, `docs/audit/BUSINESS_MEMORY_PR36_REBASE_VERIFICATION.md`, PR docs `BUSINESS_MEMORY_AUDIT`, `BUSINESS_MEMORY_FINAL_REVIEW`, `BUSINESS_MEMORY_IMPLEMENTATION`, `docs/BIZSENSE...`, `docs/ARCHITECTURE_DECISIONS`.

---

# Revue du diff, pas diff ancien

PR périmètre 13 fichiers +2660 / -9 :

- `0037_business_memory_facts`.
- `models/business_memory`.
- `business_memory_service`.
- `conversation_orchestrator`, `conversation_planner`.
- `message_processor`.
- `assistant_insights`.
- `sale_conversation_service`.
- `models/__init__`.
- `test_business_memory`.
- docs.

Diff brut `origin/dev..PR` contient reverts / régressions liés base `2e6d83c`. Ne pas appliquer. Rebase diff scope 13 + full.

---

# Contrôle point par point

## Isolation commerce

**Vérifié original + rebase test `test_business_memory` `test_correction_isolated` style + tenant tests** :

- `business_id` injecté serveur.
- `record_fact`, `get_fact`, `_get_scoped_fact`, `confirm_fact`, `verify_fact`, `expire_due_facts`, `forget_fact`, `forget_all_facts`, `list_active_facts`, `retrieve_memory_context`, `format_memory_block`, `retrieve_derived_hints`, `usual_sale_price`, `usual_purchase_cost`, `customer_payment_habits`, `supplier_habits`, `_resolve_product_by_name`, `_resolve_supplier_by_name`.
- `_check_subject_owner` product + customer + supplier `.business_id == business_id`.

**Reproductions requises F3 non encore prouvées** :

- `source_message_id`, `source_transaction_id`, `created_by_user_id`, `product_id`, `customer_id`, `supplier_id`, `product.preferred_supplier.value.supplier_id`, `source_type`.
- `Message.business_id`, `Transaction.business_id`, `User`, `Business`, `Supplier`, `Product`, `Customer`.
- Vérifier `source_message_id`, `source_transaction_id`, `created_by_user_id`, `product.preferred_supplier`, `product.preferred_supplier.value`, `supplier_id`, `supplier`, `product`, `customer`.
- `_check_source` non implémenté ; `_check_subject_owner` insuffisant. Tests négatifs inter-commerce pour chaque + valid caller immuable.

## Confirmation + données mémoire vs financières

**Séparation prouvée** : BusinessMemoryFact n'écrit pas tables financières. Confirmed transactions restent source. `FACT_REGISTRY`.

**Facts types `FACT_REGISTRY`** : `product.usual_purchase_price`, `product.usual_sale_price`, `product.preferred_supplier`, `product.note`, `customer.payment_terms`, `customer.note`, `supplier.lead_time_days`, `supplier.payment_terms`, `business.activity_description`, `business.goals`, `preference.contact_style`.

**Price suggestions** `usual_sale_price`, `usual_purchase_cost`, `product`, `preferred_supplier`, `sale`, `SaleLine`, `CustomerReceivable`, `StockMovement`, `Supplier`, `SupplierDebt`, `SupplierDebtPayment`, `Transaction`. No price auto applied.

**Sale integration** `sale_conversation_service`, `usual_sale_price`, `_refresh_questions`, prix habituel *suggestion* + confirmation ; no price invention. **Conflict** with current `Conversation Context`, `render_fallback`, `numeric`.

**Confirmation F9** `capture_stated_facts`, called `_handle_turn`. Facts `provisional`. Patterns `_SUPPLIER_STATEMENT_RE`, `_PURCHASE_PRICE_RE`, `_SALE_PRICE_RE`, `_PURCHASE_PRICE_RE`, `_SALE_PRICE_RE`. Fourms `fournisseur habituel`, `prix d'achat habituel`, `prix de vente habituel`.

Questions humaines : **tout confirmé auto écriture = interdit pour financier** ; mémoire provisionnelle automatique permise seulement si explicitement consentie. Tests no `Transaction`, `Sale`, `CustomerReceivable`, `StockMovement`, `SupplierDebt`, `FinancialAccount`, no amount writes + rollback. Confirmation `confirm_fact` explicite. `capture_stated_facts` called before `_handle_new_sale_attempt`, no financial write itself but global commit/rollback.

**`capture_stated_facts`** can supersede existing `active_key`, e.g. `product.preferred_supplier`, `usual_sale_price`, etc. Consent + user authorization conditions.

## Faits provisionnels / confirmés / corrections / expiration / suppression

- `provisional`, `confirmed`, `superseded`, `expired`.
- `valid_from`, `expires_at`, `last_verified_at`, `source`, `confidence_level`, `source_type`, `source_message_id`, `source_transaction_id`.
- `record_fact`, `_validate_value`, `_assert_not_sensitive`.
- `record_fact` `active_key`, `supersedes_id`, `superseded`, `active_key=None`, retry.
- `confirm_fact`, `verify_fact`, `expire_due_facts`, `forget_fact`, `forget_all`, `forget_all_facts`.
- `format_memory_block`, `retrieve_memory_context`, `retrieve`, `expire_due`.
- `subject_label`, `value_json`, `value_text`, `source`, `source_message`, `source_transaction`, `created_by`, `product`, `customer`, `supplier`.

**Conditions retention** : TTL `90`, `180`, `30`, `None` registre non pilote production. `docs/pilot` retention `non validé`. Human legal + consent + `forget` + expiry + backup + audit + `ondelete=SET NULL`, purge `subject_label`, `value*`, `source*`, `subject`, `label`, `source`, downgrade.

**No invented `retention`, `consent`, `correct`, `date`, `amount`, `status`.**

## Concurrence + idempotence

- `ACTIVE_STATUSES`.
- Unique `uq_bmf_business_active_key`, `uq_bmf_business_idempotency`, `UNIQUE(business_id, active_key)`, `UNIQUE(business_id, idempotency_key)`.
- `record_fact`, `db.begin_nested`, `IntegrityError`, retry, `idempotency_key`, `scope business`, concurrent + retry.
- `_lock`, `db`, `_utcnow`, `_as_utc`, `SQLite`, `PostgreSQL`.
- `_as_utc`, `order_by updated_at`.
- PostgreSQL concurrency + independent connections + full test rebase required.

## Sensitive + injection

**Prouvé `_assert_not_sensitive` basic** : secrets + token + password + OTP + `IBAN`, `RIB`, santé + carte etc + key / value + `subject_label`. Rejected sensitive.

**F4 non résolu** : phone, email, address, identity, `customer` name, mineurs, `contact`. `_SENSITIVE_SUBSTRINGS`, `_validate_value`, `_re_phone`, `_email`. `customer.note`, `product.note`, `business.activity_description`, `business.goals`, `preference.contact_style`, `terms.note`, `subject_label`, `source`, `value_text`. No data personal without consent.

**F5 non résolu** : `_validate_value`, `_value_text`, `_fold`. `format_memory_block`. Raw `label`, `value_text`, `source`, `source_type`. Injection `\n`, `\n-`, `[confirmé]`, `Mémoire...`, `Système`, `Ignore`, `override`, `business_id`, `confirm`, `transaction`.

**Conditions** sanitize control / whitespace + truncate + JSON encapsulate + separator + source type allowlist + test payload.

## Numérique + source + statut pour LLM

**Contexte planner** `_user_payload`, `memory_block`, `business_context`. System says data not instruction.

**F6** `memory_text`, `_reply_numbers_are_grounded`, `context`, `memory`, `memory_block`. `memory_text` in PR would extend accepted numbers. We haven't applied PR. Required verification `_reply_numbers_are_grounded`, `source`, `status`, `period`, `confirmed`, `provisional`, `déclaré non confirmé`, `fact`, `hypothesis`, `estimate`, `backend`, `render_fallback`.

Memory fact may contain `price_fcfa`, `source`, `date`, `value_text`. Provisional can't be presented as confirmed/fact.

## Context + budget

**Current mission Context Engine** `business_context`, `name`, `city`, `sector`, `currency`, `timezone`, `products`, max. PR memory separate `memory_block`.

**Temporary rebase** merge `business_context`, `memory_block`, `_user_payload`, `plan`. Shared `available_chars`, `conversation_planner_max_input_chars`, `rendered_context_chars`, `format_memory_block max_chars`, `_recent_context`, `source_chars`.

**F8 not fully verified** : payload total `ConversationPlannerError`, full catalog + history + context + memory + user + `_SYSTEM_PROMPT`, token counts, truncation safe, `max_chars`. Requirement re-test noise / injection / tenant / conflict `usual_sale_price`.

## Migration

**F1 collision confirmed.** `0037_product_image_url`, `0037_business_memory_facts`. `0038_business_memory_facts`, `down_revision=0037_product_image_url`, `revision`, `down_revision`, `Revises`.

Current `migration head = 0037_product_image_url`. PR migration additive table. `uq` + `sa.Column`, `sa.ForeignKey`, `sa.CheckConstraint`, `sa.Text`, `sa.DateTime`, `server_default`, `ondelete`. `downgrade` drops. PR says no production. `backup` + restore before merge.

**Rebase test** two content conflicts `conversation_orchestrator`, `conversation_planner`, no conflict migration after renumber. Temp **F1 + F8 partial resolved**, F2-F7 + F9 unresolved.

**Tests F1 temp** `test_business_memory` + `test_business_context_engine` + `test_migrations_chain` + diagnostic **59 passed**. Fresh current `test_business_memory` + `test_migrations_chain` **20 passed**. Original **16 passed**.

**Current session relevant rebase :** original `test_business_memory` **16** ; rebased `test_business_memory` + `test_business_context_engine` + `test_migrations_chain` **26** ; checkpoint evidence rebase + context + diagnostic **59** + `test_business_memory` + `test_migrations_chain` **20**. **Not run on PR36 :** full rebase suite + PostgreSQL + concurrency + backup + actual PG `alembic upgrade`; no PG real.

---

# D1/D4/D5 + retention

No silently arbitrated conventions. `business.activity_description`, `price_fcfa`, `occurred_at`, `due_date`, `expires_at`, `valid_from`, `last_verified_at`, `superseded`, `expired`, `reversal`, `correction`, `source`, `sale`.

Conditions humaines retention + consent + `D1`, `D4`, `D5`, source truth + source scope + no invented.

# Recommendation

**Not acceptable in current form ; acceptable under conditions only after F1–F9 + `0038` + full rebase + security + backup + authorization; no merge.** Conditions :

1. Rebase + full regression + migration `0038`.
2. F3 + F4 + F5 + F6.
3. F1 + F8 complete.
4. F7 retention + consent + deletion + backup + D1/D4/D5.
5. F9 confirmation + `capture_stated_facts`.
6. F2 unrelated diff removed + source PR updated.
7. Security + legal + numeric + LLM injection + tenant + concurrency + backup + pilot review.
8. Explicit human authorization + no production until separate.

**Final condition pilote** no unconfirmed write + no invented + no leak + backup + other stop.
