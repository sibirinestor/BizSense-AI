# BizSense AI - Architecture decisions

**Date :** 30 novembre 2026  
**Mission :** Mission 1  
**Statut :** decisions de reference alignees sur le code ; production externe non verifiee.  
**Relation :** `docs/TECHNICAL_DECISIONS.md` reste le journal historique ; ce document est le format complet Mission 1. Ne pas modifier `docs/M5_*`.

Chaque decision indique contexte, decision, justification, consequences, risques, validation. **Statuts :** Decide ; Proposé ; Ouvert ; Non verifie.

---

## ADR-01 - Moteur financier deterministe, source de verite

- **Contexte :** les produits financiers ne peuvent pas etre calcules par un LLM ni modifies par l'IA. `docs/FINANCIAL_RULES.md`. 
- **Decision :** `financial_rules.py`, `financial_integrity.py`, services backend sont la seule source de verite. 
- **Justification :** exactitude XOF, audit, no invented amount. 
- **Consequences :** AI input/output borne ; no write without confirmation ; no net profit ; no auto correction. 
- **Risques :** bug metier ; double comptabilisation si nouveau chemin ; incomplete periods. 
- **Validation :** `test_phase2_financial_rules`, `test_lot2/3`, `test_phase3`, `test_phase4`, `test_phase5`, `test_phase16`, `test_pg_financial_concurrency`; **production non verifiee**. **Decide.**

## ADR-02 - Annulation par contrepassation, pas suppression, pas statut cancelled original

- **Contexte :** `docs/FINANCIAL_RULES.md` disait `cancelled`, code `cancel_transaction` garde original `confirmed`. 
- **Decision :** conserver comportement financier ; annulation = contre-écriture confirmée inverse reliée `reversal_of_id`, original `confirmed`, audit, no suppression, no original `cancelled` in current flow. `TransactionStatus.CANCELLED` exists but not set here. `PendingConfirmation` cancellation separate. `cancelled` ancienne doc remplacée. 
- **Justification :** historique, periods signed, idempotency, no double. 
- **Consequences :** no formula change ; `CANCELLED` not presented as observed ; `CORRECTED` not used ; no reversal cancellation. 
- **Risques :** older docs/tests expecting `cancelled`, external consumers. 
- **Validation :** `test_lot2_financial_corrections`, `test_lot3`, `test_phase5_p0_financial_snapshot`, code read; docs `FINANCIAL_RULES`, `ARCHITECTURE_REFERENCE`. **Decide, doc fixed; no code change.**

## ADR-03 - Correction distincte, pas annulation

- **Contexte :** montant/categorie/description errors. 
- **Decision :** `correct_transaction`, `transaction_corrections`, before/after, audit, balance adjust, confirmed; no reversal unless cancellation; linked sale/receivable refuse. 
- **Justification :** preserve no deletion + correct semantics. 
- **Consequences :** periods adjust; no net profit; no hidden correction. 
- **Risques :** correction + reversal double. 
- **Validation :** `test_phase6_transaction_correction`, `test_lot2`, `test_phase3_financial_audit`. **Decide.**

## ADR-04 - Confirmation explicite et idempotence

- **Contexte :** AI and user errors can create unintended financial writes. 
- **Decision :** draft -> validation -> preview -> explicit confirm -> atomic write; `PendingConfirmation`, `pending_id`, `1/2/3`, buttons, expiry, revalidate, `begin_nested`, idempotency. 
- **Justification :** no unauthorized financial action. 
- **Consequences :** no auto confirm; no write on expired/cancelled; corrections; no `CANCELLED` write without. 
- **Risques :** replay, concurrency, sale/credit linked. 
- **Validation :** `test_phase2`, `test_phase3`, `test_phase8`, `test_ai_gateway`, `test_phase16`, `test_pg`. **Decide.**

## ADR-05 - Frontend non securitaire, backend autorite

- **Contexte :** frontend can be bypassed. 
- **Decision :** backend auth, RBAC, tenant, validation, no secret frontend. 
- **Justification :** security. 
- **Consequences :** API `extra=forbid`, server `business_id`, 403/404, no frontend trust. 
- **Risques :** UI misrepresentation; legacy docs. 
- **Validation :** `test_m4`, `test_security`, `test_phase16`; production not verified. **Decide.**

## ADR-06 - Roles reels

- **Contexte :** `docs/SECURITY_AND_ACCESS.md` obsolete. 
- **Decision :** `merchant_owner`, `admin`, `support`, `super_admin`; `MERCHANT_MEMBER` future; `ADMIN_PERMISSIONS`, `NON_DELEGABLE`; super_admin no merchant finance default. 
- **Justification :** least privilege, RBAC. 
- **Consequences :** no claims from stale docs; no production proof. 
- **Risques :** role naming uppercase in old docs, `MERCHANT_MEMBER` not implemented. 
- **Validation :** `rbac.py`, `test_admin_*`, `test_m4`, `test_phase16`; `SECURITY_AND_ACCESS` updated. **Decide.**

## ADR-07 - JWT + HttpOnly + CSRF + MFA, Bearer non-navigateur

- **Contexte :** `localStorage` legacy docs vs current `api.js`, `session_cookies`. 
- **Decision :** JWT HS256 server, bcrypt, version/pwd; browser `HttpOnly` session cookie `Secure` + `SameSite=lax` + CSRF + `X-BizSense-Session-Mode`, no JS token browser, no browser localStorage; Bearer for API tools; admin MFA TOTP + recovery. 
- **Justification :** XSS/session security. 
- **Consequences :** CORS credentials, `X-CSRF-Token`, no-store, production strict, `createTokenStore` non-navigateur. 
- **Risques :** legacy clients, `SameSite=lax`, production unverified, stale docs `localStorage`. 
- **Validation :** `session_cookies`, `api.js`, `m4`, `admin_mfa`, `test_phase12b`; docs updated. **Decide; production not verified.**

## ADR-08 - Cloudflare Pages + same-origin proxy + Render FastAPI

- **Contexte :** frontend + backend separate. 
- **Decision :** Pages `/api/*`, `/privacy` -> Functions `forwardToApi` -> `API_ORIGIN`, `PROXY_SHARED_SECRET`, `X-BizSense-Proxy-Secret`, no-store; backend `PROXY_SHARED_SECRET`, `CORS_ORIGINS`, `FRONTEND_APP_URL`, exemptions `/health`,`/health/ready`,`/privacy`, Meta webhook; production no direct backend. 
- **Justification :** secret not browser, X-Forwarded-For not spoofable, CORS, Meta. 
- **Consequences :** env per env, no production edit here; `FALLBACK_API_ORIGIN`, restrict Render origin. 
- **Risques :** direct Render access, missing secret, CORS, `API_ORIGIN`, `VITE_API_BASE_URL` vs `VITE_API_URL`, webhook `PROXY`. 
- **Validation :** `functions`, `apiProxy`, `main`, `render`, `wrangler`, `CLOUDFLARE`, `test_ai_language_and_proxy`, `test_m4`; external not verified. **Decide.**

## ADR-09 - Target dev preview staging / main production, not merge

- **Contexte :** current `dev` and `origin/main`, render branch. 
- **Decision :** target `dev`->Cloudflare Preview->Render staging->staging DB; `main`->Cloudflare Production->Render production->production DB; never merge dev/main in Mission 1; no push origin/main; no deploy; no external. 
- **Justification :** isolate production, stable promotion, reversibility. 
- **Consequences :** current `render.yaml branch:dev`, `APP_ENV=production`, `autoDeployTrigger:off`, no local main, `origin/main` only initial + divergence not corrected; Render dev not assumed staging. `docs/RENDER.md` absent. 
- **Risques :** current prod actually `dev`, `APP_ENV=production`, unclear staging, CORS/API_ORIGIN. 
- **Validation :** git read-only; `render.yaml`, `wrangler.toml`, CI read; **not external**. **Decide target; current not verified.**

## ADR-10 - Secrets hors repo et production stricte

- **Contexte :** `.env`, `sync:false`, `AUTH_SECRET_KEY`, provider keys, DB. 
- **Decision :** no secret in repo/frontend/logs/audit; `.env.example`, placeholders; production `APP_ENV=production`, `validate_runtime_security`, `PROXY_SHARED_SECRET`, `DATABASE_URL` Neon TLS, `SMTP`, `WHATSAPP`, `RODIUM`, `AI_GATEWAY_ALLOWED_MODELS`, MFA; no production change. 
- **Justification :** no leak, no incomplete prod. 
- **Consequences :** no `*_API_KEY` output, no test real key, no commit `.env`. 
- **Risques :** exposed secret must revoke; staging secret reuse; preview. 
- **Validation :** `config`, `render`, `.env.example`, `logging_setup`, scans; production not verified. **Decide.**

## ADR-11 - PostgreSQL + Alembic additive

- **Contexte :** SQLite dev/test, PostgreSQL 16 prod, Neon. 
- **Decision :** `DATABASE_URL`, `alembic upgrade head`, `scripts.migrate`, `DB_AUTO_MIGRATE=false` prod, `APP_ENV`, schema check; no rewrite old migration; no real migration; no production. 
- **Justification :** safe schema. 
- **Consequences :** `0028` head; new revision only; backups. 
- **Risques :** `create_all`+stamp, SQLite vs PG, prod not at `0028`, backup not verified. 
- **Validation :** `schema_compat`, `test_migrations_chain`, `test_phase15`, `CI`, `POSTGRESQL`; no migration run. **Decide.**

## ADR-12 - AI Gateway + RodiumAI + C1-C9 + C13

- **Contexte :** no direct AI, cost/quota. 
- **Decision :** `execute_http_call`, one call no retry, timeouts, error taxonomy, no fallback bypass, C1 closed allowlist, C2 token extraction, C3 honest costs, C4 no network lock, C6 independent accounting, C7 reservation release, C8 monthly, C9 runtime, C13 pagination; RodiumAI `https://api.rodiumai.io/v1`, `RODIUM_API_KEY`, `AI_GATEWAY_ALLOWED_MODELS`, verified ids only, `rodium/*` banned; no real provider. 
- **Justification :** deterministic core, no paid bypass, observability. 
- **Consequences :** no direct AI outside gateway, no TTS, no generic tools, no provider secrets/PII; production config not verified. 
- **Risques :** `RODIUM_FALLBACK_MODELS`, `_Fallback`, provider actual cost missing, numeric quotas/prices not set, `access_provider`/`model_provider`, `audio_seconds`, legacy `cost_estimate=None`, `C5`. 
- **Validation :** `test_ai_gateway`, `test_ai_usage`, `test_admin_ai`, `test_phase5`, `test_phase10`, `test_migrations_chain`; no paid call. **Decide; values production not verified.**

## ADR-13 - Transcription STT, no TTS, languages

- **Contexte :** voice. 
- **Decision :** STT `none|simulated|rodium|openai`, `TRANSCRIPTION_*`, MIME, limits, SSRF, fr/en, audio deletion; **no TTS**, no simulated voice; `fr` available, `en` partial, `ewe` unavailable, `mina` unavailable, no aliases, language never changes financial rules. 
- **Justification :** honest capability, no paid unverified. 
- **Consequences :** production STT config not verified; no real audio test here. 
- **Risques :** no `PHONE_VERIFICATION_PROVIDER`, no `TRANSCRIPTION_PROVIDER=...` real, no native corpus. 
- **Validation :** `transcription`, `deps`, `message_processor`, `ASSISTANT_MULTILINGUAL_STATUS`, `test_phase3`, `test_phase5`, `test_ai`. **Decide; external not verified.**

## ADR-14 - WhatsApp Cloud + simulator separate + Meta HMAC

- **Contexte :** WhatsApp. 
- **Decision :** `WHATSAPP_PROVIDER=cloud`, Meta secrets, webhook `GET/POST`, HMAC, dedup, `phone_number_id`, `WebhookEvent`, recovery, status, 24h, no proxy bypass, no simulated production; `/api/simulate/whatsapp` only simulated. Phone OTP uses `get_phone_verification_provider` `cloud` else simulator. 
- **Justification :** integrity, no false production. 
- **Consequences :** no `PHONE_VERIFICATION_PROVIDER`, no `send_audio` assistant, no scheduled proactive, no multi-instance guarantee. 
- **Risques :** Meta real not tested, `PROXY`, `CORS`, webhook secret, in-process lock. 
- **Validation :** `whatsapp_*`, `test_meta`, `test_phase6`, `test_phase14`, `test_phase16`, `test_ai_language_and_proxy`; no Meta. **Decide; external not verified.**

## ADR-15 - SMTP e-mail separate, production required

- **Contexte :** verification/reset. 
- **Decision :** `EMAIL_PROVIDER=smtp`, `SMTP_HOST`,`SMTP_FROM`,`SMTP_*`, `FRONTEND_APP_URL`, verification token + password reset, no pretend email; `EMAIL_PROVIDER=console` dev; no "email verification = phone OTP". 
- **Justification :** user account security. 
- **Consequences :** production startup strict, `checks.email`, `SMTP_HOST/FROM`; SPF/DKIM. 
- **Risques :** no external SMTP verified, `SMTP`, account enumeration on change. 
- **Validation :** `email_service`, `auth`, `config`, `test_phase7`, `test_phase13`, `/health` previously `email=false` in session not production proof. **Decide; external not verified.**

## ADR-16 - Multi-instance limitations

- **Contexte :** scale. 
- **Decision :** don't claim multi-instance ready; DB idempotency/rate limits, not in-process locks. 
- **Justification :** avoid duplicate financial effects. 
- **Consequences :** future queue/shared coordination; no new infra. 
- **Risques :** per-sender in-process lock, `SharedRateLimiter` memory fallback, no durable queue. 
- **Validation :** code review; `test_shared_rate_limiter`, `test_pg`, `test_meta`; not tested multi-worker. **Ouvert/Propose.**

## ADR-17 - Backups and restore

- **Contexte :** disaster. 
- **Decision :** backup script + verify + workflow + docs; no production backup change; no real restore in mission. 
- **Justification :** data safety. 
- **Consequences :** must test restore, offsite, encryption, RPO/RTO. 
- **Risques :** backup not verified, `backup.yml`, artifact. 
- **Validation :** `test_m4_backup_script`, scripts; **not production verified**. **Decide implemented; restore Ouvert.**

## ADR-18 - Stock/fournisseurs isolated

- **Contexte :** `0026`. 
- **Decision :** preserve migration, not expose, no new development MVP. 
- **Justification :** MVP perimeter. 
- **Consequences :** no M5 change, no stock claim. 
- **Risques :** scope creep. 
- **Validation :** `DECISION_PERIMETRE`, `0026`, `test_mvp_perimeter_realignment`, `test_migrations_chain`. **Decide.**

## ADR-19 - M5 proteges

- **Contexte :** 14 `docs/M5_*`. 
- **Decision :** read-only, no modification, no frozen corpus reopen, no M5 status rewriting, no provider activation. 
- **Justification :** mission + protected decisions. 
- **Consequences :** docs reconciliation outside M5 only; no secret. 
- **Risques :** contradictory legacy inside M5 not corrected here. 
- **Validation :** `ls docs/M5_*`, no git change, `git status`. **Decide.**
