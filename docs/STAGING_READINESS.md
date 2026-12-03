# BizSense AI — OTP security & staging readiness

**Date:** 2026-12-01
**Branch:** `dev`, local `HEAD` `2692b2cc42f736295dca47c0f7ae8e1669ac9b87`; all work is uncommitted.
**Scope:** OTP security remediation. No real Resend/Meta messages, no real secrets or PII, no remote migration/config change, no deploy, no `docs/M5_*` change. No `git reset/checkout/clean/stash/add/commit/push/merge`. Existing local/untracked work is preserved.

---

## Verdict

**Local code and tests are green; real staging is NOT verified.**

Decision: **do not declare staging-ready until** a reversible migration has been applied to a staging PostgreSQL database, `OTP_HASH_SECRET` and provider secrets are configured, the Meta authentication template is approved, the WhatsApp webhook `403` is resolved, and one explicitly authorized real test message per channel is checked. Real Render/Cloudflare/Neon/Resend/Meta/SMTP validation remains manual and was not performed. Financial behavior is unchanged.

The concise finding list below is the staging-readiness report. “Fixed/verified locally” means implemented and covered by local automated tests; it does not mean externally validated in staging.

---

## Finding-by-finding status

| Finding | Status | What changed | Files / migrations / endpoints | Verification |
|---|---|---|---|---|
| **F1 — Scattered / parallel OTP issuance** | Fixed/verified locally | `OtpService` is the sole durable OTP engine. Legacy endpoints and onboarding delegate issuance/validation; `login_otp_service.send_login_otp` is import-compatible but fully delegates. No weaker legacy path. | `backend/app/services/otp_service.py`; `backend/app/services/login_otp_service.py`; `backend/app/api/routes/auth.py`; `backend/app/api/routes/onboarding.py`; `backend/app/api/routes/verification.py`; `POST /api/onboarding/access/exchange`. | `test_otp_service.py`, `test_otp_security_review.py`, `test_phase5_p0_auth_verification.py`, `test_phase7_auth_email_reset.py`, `test_phase12_phone_verification.py`, `test_phone_otp_proves_number_and_unlocks_app`, `test_phase13_phone_auth.py`, `test_phase14*`, `test_security_audit_regression.py`. Full suite green. |
| **F2 — Weak codes / silent normalization** | Fixed/verified locally | Strict ASCII `[0-9]{6}` exactly six digits, no whitespace trimming/padding/digit stripping in service validation; CSPRNG `secrets.randbelow(10**6)`, zero-padded; strict Pydantic schemas. Codes are never persisted in clear or returned by production API. | `otp_service.py`; `backend/app/schemas/verification.py`; `backend/app/schemas/auth.py`. `normalize_code`; strict `OTP_CODE_PATTERN`. | `test_code_normalization_is_strictly_ascii_six_digits`, `test_otp_code_pattern_strict`, `test_strict_pydantic_extra_forbid`, `test_generate_otp_code_is_6_digits_csprng`, `test_no_clear_code_stored_in_db`, `test_otp_service`. Frontend `normalizeCode` + `isCodeComplete` tests. |
| **F3 — Purpose isolation** | Fixed/verified locally | Only `verify_channel`, `login`, `change_email`, `change_phone`. Hash binds purpose + channel + verification id + destination. `mark_channel_verified` only accepts a consumed `verify_channel` proof bound to current user/channel/destination. Login never verifies a channel. Change purposes require matching channel and pending destination. | `backend/app/models/verification_request.py`; `0030_otp_hardening`; `verification.py`; `auth.py`. `ck_verification_requests_purpose`, `ck_verification_requests_purpose_channel`, `uq_verification_requests_active_pending`. | `test_purpose_isolation_rejects_wrong_purpose_confirmation`, `test_login_code_never_marks_a_channel_verified`, `test_verified_proof_is_bound_to_the_current_destination`, `test_change_purposes_require_pending_destination_and_matching_channel`, `test_channel_isolation*`, `test_verification_id_isolation`, `test_proof_does_not_transfer_to_a_new_number`, `test_mark_channel_verified_only_after_success`, `test_mark_phone_verified`. |
| **F4 — HMAC context / destination binding** | Fixed/verified locally | HMAC-SHA256 `otp_hash`, constant-time compare, context `bizsense.otp.v1`, channel, purpose, verification id, `destination_hash`. Destination is hashed. Code issued for old destination cannot validate after destination changes. | `otp_service.hash_otp`, `hash_destination`, `_destination_for_user`. | `test_hash_binds_purpose_destination_and_verification_id`, `test_hash_otp_is_hmac_with_context_and_verification_id`, `test_code_issued_for_previous_number_cannot_verify_a_new_one`, `test_code_cannot_be_used_by_another_account`, `test_channel_isolation_email_cannot_verify_whatsapp`, `test_verified_proof_is_bound_to_the_current_destination`. |
| **F5 — TTL / attempts / resend / replay** | Fixed/verified locally | TTL hard cap 300 s; max attempts hard cap 5; resend floor 60 s (also initial `request_otp`); one-time; success invalidates; old pending codes cancelled; `locked` on attempt cap; concurrency-safe. No env can weaken hard caps; legacy `PHONE_VERIFICATION_*` cannot extend TTL/raise attempts/lower resend. | `otp_service._settings_limits`, `request_otp`, `resend_otp`, `confirm_otp`. `0030` checks. `OTP_TTL_SECONDS`, `OTP_MAX_ATTEMPTS`, `OTP_RESEND_DELAY_SECONDS`. | `test_invalid_code_generic_and_attempt_limit`, `test_expired_code`, `test_resend_delay_60_and_invalidates_old`, `test_correct_code_success_and_one_time_use`, `test_concurrent_confirm_only_one_success`, `test_otp_hard_caps_cannot_be_weakened_by_environment`, `test_database_rejects_invalid_verification_rows`, `test_verified_status_releases_the_unique_pending_slot`, `test_resend_after_60_and_invalidates_old`, `test_resend_after_60_and_invalidates_old`. |
| **F6 — Atomic replay / concurrency** | Fixed/verified locally | `SELECT ... FOR UPDATE`, `UPDATE ... WHERE status='pending'`, atomic `attempts = attempts + 1`, `rowcount` checks, `consumed.rowcount` check, unique partial pending index, shared DB rate limiting in same transaction. One success max under concurrent confirm. | `otp_service.py`; `rate_limit.py`; `0029`; `0030`. `SELECT FOR UPDATE`, `UPDATE WHERE`, `ON CONFLICT DO NOTHING`, `uq_verification_requests_active_pending`. | `test_concurrent_confirm_only_one_success`, `test_database_allows_only_one_pending_code_per_context`, `test_otp_security_review`, `test_pg_financial_concurrency.py`, **PG18 targeted 118 passed**. SQLite full suite green; one flaky SQLite concurrency observation in an intermediate run, final full suite + isolated PG18 re-run passed. |
| **F7 — Atomic durable rate limiting** | Fixed/verified locally | `SharedRateLimiter` uses PostgreSQL/SQLite `rate_limit_counters`, atomic row lock + increment; `consume_many` locks all keys before deciding and does not partial-count when blocked; no in-memory fallback. OTP request limits per user/destination/IP; confirm limits per user/destination/IP and purpose/channel; confirm-by-IP enforced; legacy route limits retained. Accurate `Retry-After`. | `backend/app/core/rate_limit.py`; `backend/app/models/rate_limit.py`; `0023`; `0030` `ck_rate_limit_counters_count_nonneg`. `consume_many`; `_check_request_rate_limits`; `_check_confirm_rate_limits`. `OTP_REQUESTS_PER_HOUR_*`, `OTP_CONFIRM_ATTEMPTS_PER_HOUR_*`. | `test_shared_rate_limiter_blocks_and_resets.py`, `test_rate_limit_by_user_destination_ip`, `test_confirm_rate_limit_is_enforced_per_ip`, `test_request_rate_limit_storage_failure_is_503_and_creates_nothing`, `test_hash_ip_never_stores_clear_ip`, `test_request_rate_limit_storage_failure_is_503_and_creates_nothing`, `test_request_is_rate_limited_by_cooldown`, `test_resend_after_60_and_invalidates_old`, **PG18 concurrency re-run**. |
| **F8 — DB unavailable fail-closed** | Fixed/verified locally | Rate-limit storage failure => controlled `503` `OtpProviderUnavailable`; no creation on request when limiter fails; confirm also fails closed; no memory fallback. Caller converts `RateLimitUnavailable`. No raw DB error leaked. | `otp_service.py`; `rate_limit.py`; `verification.py`; `auth.py`. HTTP 503. | `test_request_rate_limit_storage_failure_is_503_and_creates_nothing`, `test_confirm_rate_limit_is_enforced_per_ip`, `test_request_rate_limit_storage_failure_is_503_and_creates_nothing`, `test_request_rate_limit_storage_failure_is_503_and_creates_nothing`, `test_shared_rate_limiter_blocks_and_resets`, `test_api_responses_do_not_expose_secrets_or_other_tenant_data`. |
| **F9 — `Retry-After` accuracy** | Fixed/verified locally | `OtpRateLimitError.retry_after` set; resend cooldown computes remaining seconds; attempt lock retry-after; route emits `Retry-After` header; min 1; no fake window. | `OtpRateLimitError`; `retry_after`; `verification.py`; `auth.py`. | `test_resend_after_60_and_invalidates_old`, `test_resend_delay_60_and_invalidates_old`, `test_request_is_rate_limited_by_cooldown`, `test_wrong_code_is_generic_and_counts_attempts`, `test_resend_after_60_and_invalidates_old`, `test_confirm_rate_limit_is_enforced_per_ip`. |
| **F10 — No account enumeration** | Fixed/verified locally | Unknown user / inactive / wrong role / taken destination / generic invalid all produce same accepted/invalid shapes; no OTP issued for unknown account on login; change-email/change-phone always generic; no provider raw errors. | `verification.py`; `auth.py`; `otp_service.py`. Generic `Code de vérification invalide ou expiré.`; `OTP_REQUEST_ACCEPTED`. | `test_request_confirm_uniform_and_no_code_in_response`, `test_login_otp_request_never_reveals_account_existence`, `test_email_change_route_returns_generic_response_for_taken_address`, `test_phone_change_requires_proof_of_new_number`, `test_login_otp_request_never_reveals_account_existence`, `test_channel_isolation_api`, `test_no_clear_code_stored_in_db`, `test_api_responses_do_not_expose_secrets_or_other_tenant_data`. |
| **F11 — Two-phase email change** | Fixed/verified locally | Old `email` remains active until new destination is proven; `pending_email` stores new; confirm uses `purpose=change_email`, current pending match, atomic uniqueness; apply clears pending; race-safe. Password re-auth preserved for email change. No immediate mutation. | `users.pending_email` (`0030`); `apply_email_change`. `POST /api/auth/email/change`; `POST /api/auth/email/change/confirm`. | `test_email_change_keeps_old_address_until_new_code_is_proven`, `test_email_change_to_an_existing_address_is_rejected_atomically`, `test_email_change_route_returns_generic_response_for_taken_address`, test_phase7_auth_email_reset.py, `test_database_rejects_invalid_verification_rows`, `test_phone_change_requires_proof_of_new_number`. |
| **F12 — Two-phase phone change** | Fixed/verified locally | Old phone remains active; `pending_phone` stores new; confirm uses `purpose=change_phone`, `whatsapp`, pending match; `apply_phone_change` checks uniqueness atomically, clears pending; proof bound to new number. | `users.pending_phone` (`0030`); `apply_phone_change`. `POST /api/auth/phone/change/request`; `POST /api/auth/phone/change/confirm`. | `test_phone_change_requires_proof_of_new_number`, `test_phone_change_requires_proof_of_new_number`, `test_code_issued_for_previous_number_cannot_verify_a_new_one`, `test_proof_does_not_transfer_to_a_new_number`, test_phase12_phone_verification.py + test_phase13_phone_auth.py, PG18 `test_phase13_phone_auth.py`. |
| **F13 — Atomic uniqueness** | Fixed/verified locally | Real unique constraints/indexes for email/phone where schema allows; atomic re-check inside transaction before applying change; concurrent change resolves one winner; no account takeover. No local/untracked work reset. | `users.email`, `users.phone_e164`, `users.phone_number`, `uq_users_phone_e164`, `apply_email_change`, `apply_phone_change`. | `test_email_change_to_an_existing_address_is_rejected_atomically`, `test_phone_change_requires_proof_of_new_number`, `test_database_rejects_invalid_verification_rows`, `test_migrations_chain`, **PG18**. Manual staging check remains for pre-existing duplicate historical rows before adding unique indexes. |
| **F14 — OTP secret handling** | Fixed/verified locally | `OTP_HASH_SECRET` mandatory, strong ≥32 chars, distinct from `AUTH_SECRET_KEY` in production/staging. No known default; no `OTP_HASH_SECRET=AUTH_SECRET_KEY` in prod/staging; local/test-only fallback. No secrets in logs/audit/API. | `app/core/config.py`; `app/main.validate_runtime_security`; `_secret`. `OTP_HASH_SECRET`. | `test_staging_refuses_weak_or_simulated_configuration`, `test_staging_accepts_dedicated_secret_and_real_providers`, `test_production_rejects_missing_or_weak_auth_secret`, `test_no_clear_code_stored_in_db`, secret-redaction tests, updated production tests. |
| **F15 — Strict Resend** | Fixed/verified locally | Real Resend `httpx` transport, 2xx only, no redirects, timeout, 429/5xx/config normalized `OtpProviderUnavailable`/503, no raw provider body/token/code logging, no console fallback production/staging. No silent fallback to mock/SMTP for OTP unless explicitly configured provider. No real messages sent. | `backend/app/services/verification_delivery.py`; `ResendEmailProvider.send_otp_email`. `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `RESEND_REPLY_TO`, `RESEND_TIMEOUT_SECONDS`, `RESEND_API_BASE_URL`. | `test_resend_non_2xx_is_rejected_without_provider_leak`, `test_resend_timeout_is_normalized`, `test_resend_missing_configuration_is_rejected`, `test_resend_delay_60_and_invalidates_old`, `test_production_rejects_placeholder_smtp_sender`, phase9 tests, no-network mocked tests. **Real Resend blocked.** |
| **F16 — Strict WhatsApp Cloud API** | Fixed/verified locally; external blocked | Reuse existing `WhatsAppCloudProvider`, `send_template`, approved Meta authentication template, strict config, 2xx only, no redirects, timeout, normalized errors, no simulated fallback production/staging, no raw provider errors/token/code logging. No webhook behavior changed. | `backend/app/integrations/whatsapp_cloud.py`; `verification_delivery.send_otp_whatsapp`. `WHATSAPP_PROVIDER=cloud`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_API_VERSION`, `WHATSAPP_OTP_TEMPLATE_NAME`, `WHATSAPP_OTP_TEMPLATE_LANGUAGE`, `WHATSAPP_OTP_TEMPLATE_BUTTON_INDEX`, `WHATSAPP_GRAPH_BASE_URL`, `WHATSAPP_TIMEOUT_SECONDS`, `WHATSAPP_MAX_ATTEMPTS`. | `test_whatsapp_cloud_rejects_non_2xx_without_provider_body`, `test_whatsapp_simulated_is_refused_in_staging`, `test_whatsapp_missing_template_never_sends`, `test_staging_refuses_weak_or_simulated_configuration`, test_phase12_phone_verification.py + test_phase13_phone_auth.py + test_phase14_whatsapp_signup.py, `test_meta_whatsapp_integration.py`. **Meta real template + webhook blocked.** |
| **F17 — Legacy compatibility** | Fixed/verified locally | Existing JWT/cookie/CSRF/CORS/proxy/RBAC/multi-tenant auth unchanged. Legacy auth endpoints preserved and delegate to `OtpService`; `/api/auth/verification/*` added; no weaker legacy OTP. Local-only explicit OTP exposure `PHONE_VERIFICATION_EXPOSE_CODE=true`, never staging/production. | `auth.py`; `verification.py`; `login_otp_service.py`; `onboarding.py`. `POST /api/auth/register`, `/login`, `/verify`, `/resend-verification`, `/phone/verification/request`, `/phone/verification/confirm`, `/otp/request`, `/otp/verify`, `/phone/change/request`, `/phone/change/confirm`, `/email/change`, `/email/change/confirm`, `/api/auth/verification/request`, `/confirm`, `/resend`, `/auth/verification/*`. | full backend suite, `test_phase3_task2_auth_security`, `test_phase12b_security_hardening`, `test_phase16_multi_tenant_isolation`, CSRF/cookie/JWT/proxy tests, `test_security_audit_regression`. |
| **F18 — Frontend OTP** | Fixed/verified locally | `VerificationPanel` retains `verification_id`, sends it on confirm/resend, resets on channel change, offers only available channels, strict six-digit normalization, accessible responsive UI, no simulated channel. Logic extracted to `src/lib/verificationPanel.js`. | `src/components/VerificationPanel.jsx`; `src/lib/verificationPanel.js`; `src/lib/api.js`; `src/pages/Settings.jsx`. | `src/lib/__tests__/verificationPanel.test.js`, existing `merchantAuthFlow`, `apiClient`, admin tests; **`npm test`: 182 passed**; **`npm run build`: success**. |
| **F19 — Reversible migrations / DB constraints** | Fixed/verified locally | Additive reversible `0029_verification_requests`, `0030_otp_hardening`; head `0030_otp_hardening`. `verification_requests` constraints/indexes; pending columns; rate-limit nonnegative. Existing data preserved; no clear codes; no destructive migration. `0029` no-FK fallback only when `users` table is absent; `0030` guards absent `users`. | `backend/alembic/versions/0029_verification_requests.py`; `backend/alembic/versions/0030_otp_hardening.py`; `backend/app/models/verification_request.py`; `backend/app/models/merchant.py`. `ck_*`, `ix_*`, `uq_verification_requests_active_pending`, `ck_rate_limit_counters_count_nonneg`. | `test_otp_migration_0030.py` real `0028→0029→0030→0029→0028→head`; `test_migrations_chain`; `test_production_readiness`; `test_financial_mvp_finalization`; **PG18 migration cycle on isolated local cluster**; **PG18 118 passed**. |
| **F20 — Production config / no secrets** | Fixed/verified locally; staging blocked | Strict production/staging validation, no console OTP, no simulated WhatsApp, real provider credentials, approved template, HTTPS proxy/TLS DB, no real secrets in repo. No remote config changed. | `app/main.py`, `app/core/config.py`, `backend/.env.example`, `render.yaml` read-only. `OTP_HASH_SECRET`, `AUTH_SECRET_KEY`, `PROXY_SHARED_SECRET`, `APP_ENV`, `DB_AUTO_MIGRATE=false`, `DATABASE_URL`, `CORS_ORIGINS`. | `test_staging_refuses_weak_or_simulated_configuration`, `test_staging_accepts_dedicated_secret_and_real_providers`, `test_production_rejects_*`, `test_managed_postgres_urls_use_the_psycopg_driver`, production readiness tests. **Manual staging checklist below.** |
| **F21 — Financial / auth invariants** | Fixed/verified locally | No changes to XOF integer rules, `amount>0`, LLM totals/writes, `PendingConfirmation`, reversal via `reversal_of_id`, `can_compute_net_profit=false`, JWT/cookie/CSRF/CORS/proxy/RBAC/multi-tenant. OTP does not implicitly grant financial authorization. | full backend suite; `docs/FINANCIAL_RULES.md` read-only. | `test_phase3_financial_*`, `test_lot*`, `test_pg_financial_concurrency`, `test_phase16_multi_tenant_isolation`, `test_security_audit_regression`, `test_phase3_task21_security_hardening`. |
| **F22 — Real provider / real staging readiness** | Blocked externally; no remote validation | Local code + mocks green. Real Resend domain/key, real Meta Cloud credentials/approved auth template/webhook, staging DB migration, remote proxy/CORS/CSRF, and real staging message tests remain manual. Known remote `/webhooks/whatsapp` `403 {"detail":"Webhook verification failed"}` on `https://bizsense-backend.onrender.com` not re-tested locally; likely token mismatch. | See env vars below; `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_API_VERSION`, `RESEND_*`, `PROXY_*`, `CORS_ORIGINS`. | No real message sent; no remote migration; no deploy. **Staging decision conditional**. |

---

## Exact test results (no real network, no real secrets)

1. **Full backend suite** (final passing run):
```bash
cd backend
env -u BIZ_TEST_USE_POSTGRES -u BIZSENSE_TEST_POSTGRES_URL \
  BIZ_TEST_DB_PATH=/tmp/opencode/test-bizsense3.db \
  .venv/bin/python -m pytest -o addopts='' -q
# 948 passed, 17 skipped, 2101 warnings in 360.19s (0:06:00)
```
An intermediate full-suite run observed one flaky SQLite concurrency `test_concurrent_confirm_only_one_success`; a re-run of the full suite passed and isolated PostgreSQL 18 re-run passed. No test was skipped to hide a failure.

2. **New OTP security/migration tests**:
```bash
cd backend
.venv/bin/pytest -o addopts='' -q app/tests/test_otp_security_review.py app/tests/test_otp_migration_0030.py
# test_otp_security_review.py: 38 passed; test_otp_migration_0030.py: passed
```

3. **Migration + readiness + OTP bundle**:
```bash
cd backend
.venv/bin/pytest -o addopts='' -q \
  app/tests/test_migrations_chain.py app/tests/test_production_readiness.py \
  app/tests/test_otp_security_review.py app/tests/test_otp_migration_0030.py
# 47 passed in earlier run; included in final 948-pass full suite
```

4. **Real PostgreSQL 18 isolated local cluster** (not remote; no real secrets):
- Binaries `/usr/lib/postgresql/18/bin`; cluster `/tmp/opencode/pg18-otp`; port `55432`; trust local test user; test DB `bizsense_otp_tests`.
- `0029_verification_requests -> 0030_otp_hardening`, `0030 -> 0029`, `0029 -> 0028_ai_usage_costs`, `0028 -> 0029 -> 0030`, final head `0030_otp_hardening`.
- Pending `users.pending_email` + `users.pending_phone`, `verification_requests`, constraints, indexes, data preservation verified. No production DB.
```bash
cd backend
BIZ_TEST_USE_POSTGRES=1 \
BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://otp_test@127.0.0.1:55432/bizsense_otp_tests' \
.venv/bin/python -m pytest -o addopts='' -q \
  app/tests/test_shared_rate_limiter_blocks_and_resets.py app/tests/test_otp_service.py app/tests/test_verification_api.py \
  app/tests/test_otp_security_review.py app/tests/test_phase12_phone_verification.py \
  app/tests/test_phase13_phone_auth.py app/tests/test_pg_financial_concurrency.py
# 118 passed, 3 warnings in 48.32s
```

5. **`compileall`**: `cd backend && .venv/bin/python -m compileall -q app` — success. App import was previously verified.
6. **Frontend**: `npm test` — **182 passed, 0 failed**; `npm run build` — **Vite build success**. Existing 176 + new `verificationPanel` coverage; no real browser/provider check.
7. **`git diff --check`**:
   - Global `git diff --check` run; it reports **pre-existing trailing whitespace** in user-modified `docs/FINANCIAL_RULES.md` and `docs/SECURITY_AND_ACCESS.md`; not caused by OTP changes. Those files were not edited by this remediation.
   - Scoped check over changed OTP/frontend/migration/test paths: **no output / no whitespace errors**.
8. **No real Resend/Meta/SMTP**, no `docs/M5_*`, no commit/push/merge/reset/checkout/clean/stash, no remote migration/deploy/config change. Existing local/untracked work preserved. Local tests rely on `PHONE_VERIFICATION_EXPOSE_CODE=true` only; production/staging rejects it.

---

## Endpoints touched / kept

Common OTP (CSRF preserved via `get_current_active_user`; no auth/CSRF/RBAC change):
- `POST /api/auth/verification/request` → body `{channel: email|whatsapp, destination?, purpose}`; `purpose` default `verify_channel`; strict `extra=forbid`.
- `POST /api/auth/verification/confirm` → `{channel, code:[0-9]{6}, verification_id?, purpose}`; generic invalid; 429 + `Retry-After`; 503 DB/provider.
- `POST /api/auth/verification/resend` → `{channel, destination?, purpose, verification_id?}`; after 60 s; invalidates old; 429 + `Retry-After`; 503.
- Same under `/auth/verification/*` where mounted. No code in responses in production/staging.
- `POST /api/onboarding/access/exchange` → central `purpose=login`, `deliver_whatsapp_otp`; no parallel OTP.

Legacy retained and delegating:
- `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/verify`, `POST /api/auth/resend-verification`.
- `POST /api/auth/phone/verification/request`, `POST /api/auth/phone/verification/confirm`.
- `POST /api/auth/otp/request`, `POST /api/auth/otp/verify`.
- `POST /api/auth/phone/change/request`, `POST /api/auth/phone/change/confirm`.
- `POST /api/auth/email/change`, `POST /api/auth/email/change/confirm`.
- Existing login/logout/password reset/CSRF/session behavior unchanged. `/api/auth/email/change/confirm` added for two-phase email change; no immediate email mutation.
- `login_otp_service.send_login_otp` remains import-compatible but delegates entirely to `OtpService`.

Purpose semantics:
- `verify_channel`: verify current email/whatsapp destination; only path to `mark_channel_verified`.
- `login`: login OTP; never marks channel verified.
- `change_email`: pending new email; old email active until applied; channel `email`.
- `change_phone`: pending new phone; old phone active until applied; channel `whatsapp`.
- Change purposes are DB-constrained to correct channel. `purpose=login` cannot be replayed as `verify_channel` etc.

---

## Migrations

- `backend/alembic/versions/0029_verification_requests.py` (`0029_verification_requests`, revises `0028_ai_usage_costs`): create `verification_requests`; hashed otp/destination/IP; pending/verified/expired/locked/cancelled; attempts/max caps; indexes; unique partial `uq_verification_requests_active_pending`; no clear codes; no existing data mutation; reversible. `user_id` FK when `users` exists; no-FK fallback if `users` absent.
- `backend/alembic/versions/0030_otp_hardening.py` (`0030_otp_hardening`, head, revises `0029_verification_requests`): add `users.pending_email`, `users.pending_phone`; add `ck_verification_requests_purpose`, `ck_verification_requests_purpose_channel`, `ck_verification_requests_max_attempts_cap`, `ck_verification_requests_expiry_order`, `ck_verification_requests_sent_order`, `ck_verification_requests_resend_order`; add `ck_rate_limit_counters_count_nonneg`; downgrade drops added constraints/columns only; no destructive data migration. `users` guards when table absent.
- Existing `0023_rate_limit_counters` provides `rate_limit_counters`.
- **Staging apply manually:** `DB_AUTO_MIGRATE=false`, backup first, `alembic upgrade head`; verify no duplicate emails/phones before uniqueness; then app rollout. Do not run concurrent migrations. No remote migration was run.

---

## Environment variables (names only; no real values)

**OTP core** `OTP_HASH_SECRET`, `OTP_TTL_SECONDS=300`, `OTP_MAX_ATTEMPTS=5`, `OTP_RESEND_DELAY_SECONDS=60`, `OTP_REQUESTS_PER_HOUR_PER_USER`, `OTP_REQUESTS_PER_HOUR_PER_DESTINATION`, `OTP_REQUESTS_PER_HOUR_PER_IP`, `OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_IP`, `OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_DESTINATION`, `PHONE_VERIFICATION_*` legacy non-weakening, `PHONE_VERIFICATION_EXPOSE_CODE` local-only. **No `PHONE_VERIFICATION_PROVIDER`.**
**Production/staging OTP secret** `OTP_HASH_SECRET` ≥32 chars, not default, distinct from `AUTH_SECRET_KEY`. `APP_ENV=production|staging`.
**Auth/proxy/DB** `AUTH_SECRET_KEY`, `AUTH_ALGORITHM=HS256`, `PROXY_SHARED_SECRET`, `CORS_ORIGINS`, `DATABASE_URL`, `DATABASE_URL` PostgreSQL TLS `sslmode=require|verify-ca|verify-full`, `DB_AUTO_MIGRATE=false`, `PRIVACY_CONTACT_EMAIL`, `ADMIN_MFA_REQUIRED_IN_PRODUCTION=true`.
**Resend** `EMAIL_PROVIDER=resend` or explicitly `smtp` in staging/production; `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `RESEND_REPLY_TO`, `RESEND_TIMEOUT_SECONDS`, `RESEND_API_BASE_URL=https://api.resend.com`. No console in production/staging.
**WhatsApp Cloud** `WHATSAPP_PROVIDER=cloud`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_API_VERSION`, `WHATSAPP_GRAPH_BASE_URL`, `WHATSAPP_TIMEOUT_SECONDS`, `WHATSAPP_MAX_ATTEMPTS`, `WHATSAPP_OTP_TEMPLATE_NAME`, `WHATSAPP_OTP_TEMPLATE_LANGUAGE`, `WHATSAPP_OTP_TEMPLATE_BUTTON_INDEX`; aliases `META_*`. `WHATSAPP_PROVIDER=simulated` forbidden production/staging; approved Meta auth template required. No real values are stored in repo.

---

## Remaining risks / manual staging steps

1. **Not externally validated.** No staging/production DB, Render, Cloudflare, Neon, Resend, Meta, SMTP, or real HTTPS callback was contacted. Real provider behavior, quotas, latency, deliverability, retries, and Meta template payloads need one authorized staging test per channel. No real messages were sent.
2. **Apply migrations manually** to a backup-protected staging PostgreSQL 18 DB; verify `alembic current = 0030_otp_hardening`; test downgrade `0030→0029→0028` on a copy; check duplicate identities before unique indexes; run full backend suite + targeted PG18 concurrency in CI on staging DB.
3. **Set secrets** in staging secret manager: `OTP_HASH_SECRET`, `AUTH_SECRET_KEY`, `PROXY_SHARED_SECRET`, `DATABASE_URL`, `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`. Do not put in frontend, logs, commits, docs. Use placeholders only.
4. **Resend** authorized `RESEND_API_KEY` + verified `RESEND_FROM_EMAIL` domain; DNS SPF/DKIM/DMARC; sender alignment; test 2xx; confirm no redirects; monitor 429/5xx/timeouts; no raw provider logs.
5. **Meta** `WHATSAPP_PROVIDER=cloud`, real Cloud credentials, `WHATSAPP_API_VERSION`, approved **authentication** template named in `WHATSAPP_OTP_TEMPLATE_NAME`, correct language/button policy, HTTPS callback, verify `X-Hub-Signature-256`.
6. **Known webhook issue** from prior check: `https://bizsense-backend.onrender.com/webhooks/whatsapp` returned `403 {"detail":"Webhook verification failed"}`. Rotate/set matching `WHATSAPP_VERIFY_TOKEN`, re-apply Meta verify token, confirm `WHATSAPP_APP_SECRET`, re-run webhook verification. No remote change made.
7. **Retry-After / 503** verify accurate `Retry-After`, no bypass on DB outage. If SQLite-only test flake appears, production verdict still depends on PostgreSQL 18; no memory fallback.
8. **Frontend staging** verify real staging same-origin/proxy, CSRF cookie mode, mobile, keyboard/screen-reader, no simulated channel; no `PHONE_VERIFICATION_EXPOSE_CODE`.
9. **Pre-existing repo issues** preserved: uncommitted user work; no M5 docs; `docs/STAGING_READINESS.md` previously stale; global `git diff --check` trailing-whitespace hits in pre-existing `docs/FINANCIAL_RULES.md` / `docs/SECURITY_AND_ACCESS.md`; not part of OTP changes. `LoginRateLimiter` (non-OTP) is documented single-process; **OTP uses `SharedRateLimiter`, not it**.

## Final staging verdict

**LOCAL CODE VERIFIED + REVERSIBLE MIGRATIONS VERIFIED + PG18 LOCAL CONCURRENCY VERIFIED. REAL STAGING NOT VERIFIED. NOT YET STAGING-READY.** After manual migration/secrets/provider/webhook checks and a single authorized test per channel on staging, re-evaluate. No production claim.
