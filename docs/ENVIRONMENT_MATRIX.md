# BizSense AI - Matrice des environnements

**Date :** 30 novembre 2026  
**Mission :** Mission 1  
**Statut :** cible documentaire vs etat verifie. **Aucune valeur reelle, aucun secret.** Aucun service externe modifie. `.env`, `.env.example`, `backend/.env`, `backend/.env.example`, `render.yaml`, `wrangler.toml` non modifies dans cette mission. 

---

## 1. Noms de variables source de verite

`backend/app/core/config.py` (`Settings`, `APP_ENV`, `PRODUCTION_ENVS`, `LOCAL_ENVS`, strict production), `docs/ENVIRONMENT_VARIABLES.md`, `docs/ENVIRONMENT_CONFIGURATION.md`, `backend/.env.example`, `.env.example`, `render.yaml`, `wrangler.toml`. `APP_ENV=staging` ne déclenche pas tous les contrôles production. 

**Noms frontend :** `VITE_API_BASE_URL` et `VITE_API_URL`, `VITE_ADMIN_BASE_PATH`, `VITE_APP_NAME`, `VITE_PUBLIC_APP_URL`, `VITE_SUPPORT_PHONE`. `VITE_API_BASE_URL` prioritaire, `VITE_API_URL` fallback. `VITE_*` public. 

**Alias `META_*` WhatsApp :** `META_WHATSAPP_ACCESS_TOKEN`, `META_WHATSAPP_PHONE_NUMBER_ID`, `META_WHATSAPP_BUSINESS_ACCOUNT_ID`, `META_WHATSAPP_APP_SECRET`, `META_WHATSAPP_VERIFY_TOKEN`, `META_GRAPH_API_VERSION`, convertis vers `WHATSAPP_*`. 

**No `PHONE_VERIFICATION_PROVIDER`.** `WHATSAPP_PROVIDER=cloud/meta` -> OTP WhatsApp, else simulator. 

**No `TTS`.** 

## 2. Niveaux

| Niveau | But | Current verifie | Target |
|---|---|---|---|
| Local | dev/test | SQLite, `APP_ENV=local`, `EMAIL_PROVIDER=console`, `WHATSAPP_PROVIDER=simulated`, `FINANCIAL_ANALYSIS_PROVIDER=none`, no keys | not production |
| Cloudflare Preview `dev` | preview | `wrangler.toml` `VITE_API_BASE_URL=""`, `VITE_ADMIN_BASE_PATH`, no staging proof | preview -> Render staging + staging DB |
| Render staging | staging backend | **not verified**; `render.yaml` no staging, `branch:dev`, `APP_ENV=production` | `APP_ENV=staging`, staging `API_ORIGIN`, staging DB, separate secrets |
| Cloudflare Production `main` | prod frontend | **not verified**, no local main, no deploy | `main`, prod `API_ORIGIN`, prod secrets |
| Render production | prod backend | `render.yaml` `APP_ENV=production`, `branch:dev`, `autoDeployTrigger:off`, not external proof | `main`, `APP_ENV=production`, prod DB, no staging secrets |

**Never use prod secrets in preview/staging.** 

## 3. Matrice

| Variable / groupe | Cloudflare Preview `dev` | Render staging | Cloudflare Production `main` | Render production | Notes |
|---|---|---|---|---|---|
| `VITE_API_BASE_URL` | `""` | not relevant | `""` | not relevant | same-origin `/api`; `VITE_API_URL` alias; no backend URL baked |
| `VITE_ADMIN_BASE_PATH` | `/espace-pilotage` | not relevant | `/espace-pilotage` | not relevant | `wrangler.toml` + `render.yaml` |
| `API_ORIGIN` | staging backend origin | not relevant | production backend origin | not relevant | Cloudflare Functions only; no trailing `/api`; `FALLBACK_API_ORIGIN` code; restrict |
| `PROXY_SHARED_SECRET` | same secret Pages staging | Render staging `X-BizSense-Proxy-Secret` | same secret Pages prod | Render prod | secret, generated, match, no browser, no repo; exempt Meta/health/privacy |
| `APP_ENV` | `staging` | `staging` | `production` | `production` | production strict; no `debug`; current render `branch:dev` + `APP_ENV=production` unverified |
| `DEBUG` | `false` | `false` | `false` | `false` | `render.yaml` `DEBUG=false` |
| `DATABASE_URL` | staging DB | `postgresql+psycopg://...@.../...?sslmode=require` | not relevant | prod Neon PostgreSQL | no prod copy; `sync:false`; no SQLite prod; no migration here |
| `DB_AUTO_MIGRATE` | `false` target | `false` | not relevant | `false` | `scripts.migrate`, `alembic upgrade head`, `0028`; production render `false` |
| `POSTGRES_*` | local compose | staging | local | prod compose | `POSTGRES_USER`,`PASSWORD`,`DB`,`HOST`,`PORT`, bind local; dev `bizsense`, no prod secrets |
| `AUTH_SECRET_KEY` | staging secret | staging | prod secret | prod | strong >=32, no repo, no reuse, prod strict; `JWT_ALGORITHM=HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | test value | staging | prod | prod | no required public; default per code |
| `ADMIN_ACCESS_TOKEN_EXPIRE_MINUTES` | test | staging | prod | prod | MFA restricted tokens separate |
| `ADMIN_MFA_REQUIRED_IN_PRODUCTION` | `true` target | `true` target | `true` | `true` | production MFA; verify |
| `ADMIN_MFA_ENROLLMENT_TTL_MINUTES` | `10` | `10` | `10` | `10` | no production change |
| `ADMIN_MFA_ACTIVATION_TTL_MINUTES` | `10` | `10` | `10` | `10` | no production change |
| `CORS_ORIGINS` | preview origin | preview + staging API | prod origin | prod | explicit, comma, no `*`, allow credentials; `FRONTEND_APP_URL`; code no auto Render origin; stale docs `bizsense-web` |
| `FRONTEND_APP_URL` | preview URL | staging frontend | prod frontend | prod | email links, CORS, `/?verify_token`, `/?reset_token` |
| `PRIVACY_CONTACT_EMAIL` | staging | staging | prod | prod | `/privacy`, Meta; no invented contact |
| `SUPPORT_PHONE` | empty/no invented | empty/no invented | empty/no invented | empty/no invented | human support, separate bot |
| `VITE_SUPPORT_PHONE` | empty | empty | empty | empty | no invented |
| `DEFAULT_CURRENCY` | XOF | XOF | XOF | XOF | |
| `DEFAULT_TIMEZONE` | `Africa/Lome` | `Africa/Lome` | `Africa/Lome` | `Africa/Lome` | financial calendar |
| `MAX_REQUEST_BODY_BYTES` | small test | staging | prod | prod | default body cap; webhook |
| `FORWARDED_ALLOW_IPS` | safe | safe | prod proxy | prod proxy | no blind X-Forwarded-For; proxy |
| `CONFIRMATION_EXPIRY_MINUTES` | `30` | `30` | `30` | `30` | pending |
| `CACHE_TTL_SECONDS` | test | staging | prod | prod | no `/api` cache |
| `PHONE_VERIFICATION_CODE_TTL_MINUTES` | `10` | `10` | `10` | `10` | OTP WhatsApp |
| `PHONE_VERIFICATION_MAX_ATTEMPTS` | `5` | `5` | `5` | `5` | |
| `PHONE_VERIFICATION_RESEND_COOLDOWN_SECONDS` | `60` | `60` | `60` | `60` | |
| `PHONE_VERIFICATION_MAX_PER_HOUR` | `5` | `5` | `5` | `5` | |
| `PHONE_VERIFICATION_EXPOSE_CODE` | local only | false | false | false | production never exposure |
| `EMAIL_PROVIDER` | `console` dev | `smtp` | not relevant | `smtp` prod | production strict no `console` |
| `SMTP_HOST` | no real prod | staging SMTP | not relevant | prod SMTP | required prod |
| `SMTP_PORT` | test | staging | not relevant | `587`/`465` | `587` starttls, `465` ssl |
| `SMTP_USERNAME` | secret | staging secret | not relevant | prod secret | no repo |
| `SMTP_PASSWORD` | secret | staging secret | not relevant | prod secret | no repo |
| `SMTP_FROM` | test no real prod | staging domain | not relevant | prod domain | required prod; SPF/DKIM; no `@bizsense.local` prod |
| `SMTP_STARTTLS` | test | staging | not relevant | `true` with `465` false | provider-specific verify |
| `SMTP_SSL` | test | staging | not relevant | `true` for `465` | provider-specific verify |
| `SMTP_TIMEOUT_SECONDS` | `10` | `10` | not relevant | `10` | |
| `VERIFICATION_TOKEN_TTL_HOURS` | `24` | `24` | not relevant | `24` | |
| `PASSWORD_RESET_TOKEN_TTL_MINUTES` | `30` | `30` | not relevant | `30` | usage unique |
| `WHATSAPP_PROVIDER` | `simulated` or staging cloud | `cloud` target | not relevant | `cloud` prod target | no real Meta verified; no scheduled proactive |
| `WHATSAPP_VERIFY_TOKEN` | staging secret | staging | not relevant | prod secret | Meta GET verify + `PROXY` exempt |
| `WHATSAPP_APP_SECRET` | staging secret | staging | not relevant | prod secret | HMAC `X-Hub-Signature-256`, no secret output; `META_WHATSAPP_APP_SECRET` alias |
| `WHATSAPP_ACCESS_TOKEN` | staging Meta secret | staging | not relevant | prod Meta secret | no repo; `META_*` alias |
| `WHATSAPP_PHONE_NUMBER_ID` | staging | staging | not relevant | prod | phone_number_id not display number; `META_*` alias |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | staging | staging | not relevant | prod | `META_*` alias |
| `WHATSAPP_API_VERSION` | `v26.0` | `v26.0` | not relevant | `v26.0` | `META_GRAPH_API_VERSION` alias |
| `WHATSAPP_GRAPH_BASE_URL` | Meta test/staging | Meta | not relevant | `https://graph.facebook.com` | no arbitrary media URLs |
| `WHATSAPP_CUSTOMER_SERVICE_WINDOW_HOURS` | `24` | `24` | not relevant | `24` | proactive/templates not implemented |
| `WHATSAPP_WEBHOOK_RATE_LIMIT_PER_MINUTE` | test | staging | not relevant | `600` | |
| `WHATSAPP_MAX_ATTEMPTS`, `WHATSAPP_RETRY_BACKOFF_SECONDS`, `WHATSAPP_RETRY_MAX_BACKOFF_SECONDS` | test | staging | not relevant | prod | retries not financial duplicate |
| `WHATSAPP_DISPLAY_PHONE_NUMBER`, `WHATSAPP_BUSINESS_PHONE_NUMBER` | no invented | no invented | not relevant | no invented | display vs id |
| `FINANCIAL_ANALYSIS_PROVIDER` | `none` | staging target `rodium` + key | not relevant | `rodium` target + key | no paid call; not prod verified |
| `MESSAGE_UNDERSTANDING_PROVIDER` | `none` | `rodium` target | not relevant | `rodium` target | C1 allowlist |
| `SALE_EXTRACTION_PROVIDER` | `simulated` | `rodium` target | not relevant | `rodium` target | `simulated` no real provider; fallback deterministic |
| `RODIUM_API_KEY` | no real | staging secret | not relevant | prod secret | no repo; `sync:false` |
| `RODIUM_API_URL` | `https://api.rodiumai.io/v1` | same | not relevant | same | no paid call; no production proof |
| `RODIUM_MODEL` | empty | staging model | not relevant | prod model | exact verified id + allowlist, no invented; render current value not prod proof |
| `RODIUM_FAST_MODEL` | `google/gemini-3.8-flash` code; no call | staging model | not relevant | prod model | exact verified + allowlist |
| `RODIUM_FALLBACK_MODELS` | empty | staging explicit | not relevant | prod explicit | no automatic bypass, no `rodium/*`; `_Fallback` only generic; no proof |
| `RODIUM_STT_MODEL` | `google/gemini-3.5-transcribe` | staging STT | not relevant | prod STT | STT verified id; not TTS; no prod proof |
| `RODIUM_TIMEOUT_SECONDS`, `RODIUM_FAST_TIMEOUT_SECONDS`, `RODIUM_MAX_OUTPUT_TOKENS`, `RODIUM_FAST_MAX_OUTPUT_TOKENS`, `RODIUM_JSON_MODE`, `RODIUM_TOKEN_PARAMETER`, `RODIUM_FAST_REASONING_EFFORT` | test | staging | not relevant | prod | no invented validated production; no `PHONE_VERIFICATION_PROVIDER` |
| `AI_GATEWAY_ALLOWED_MODELS` | empty or test verified pairs | `provider_access:model,...` | not relevant | prod allowlist | **C1 closed, required**; no `rodium/*`, no `rodiumai/smart`, no alias, no prod proof; render current value not activation |
| `AI_GATEWAY_MAX_INPUT_CHARS` | `0` test | staging | not relevant | prod | input bound if set |
| `AI_QUOTA_TIMEZONE` | `UTC` | staging | not relevant | `UTC` or named TZ | monthly quota; fallback UTC |
| AI quotas / prices | empty/unlimited + `set_quota_limit` | no numeric decision | empty/unlimited | no numeric decision | `ai_quotas`, `ai_prices`, Super Admin; **no invented tariff**; `SUPER_ADMIN` `ADMIN_SETTINGS_WRITE`; no `AI_MONTHLY_QUOTA_*` actual code name unless configured |
| `TRANSCRIPTION_PROVIDER` | `none` | staging | not relevant | prod | `none|simulated|rodium|openai`; `simulated` not real; no TTS |
| `TRANSCRIPTION_API_KEY`, `STT_API_KEY` fallback | no real | staging secret | not relevant | prod secret | no repo |
| `TRANSCRIPTION_API_URL`, `TRANSCRIPTION_MODEL`, `TRANSCRIPTION_MAX_BYTES`, `TRANSCRIPTION_MAX_DURATION_SECONDS`, `TRANSCRIPTION_TIMEOUT_SECONDS`, `TRANSCRIPTION_ALLOWED_MIME_TYPES` | test | staging | not relevant | prod | no real audio verified; 10MB/300s defaults; `gpt-4o-mini-transcribe` code default but C1 may block; no `PHONE_VERIFICATION_PROVIDER` |
| `PROXY`, `MAINTENANCE` | production proxy | staging | production proxy | production | `PROXY_SHARED_SECRET`, `APP_ENV`, maintenance; not public secret |

## 4. Branche / CI / Render / Cloudflare

- `render.yaml`: **`branch: dev`**, `autoDeployTrigger: off`, `APP_ENV=production`, `DB_AUTO_MIGRATE=false`, `preDeployCommand python -m scripts.migrate`, `healthCheckPath /health/ready`, no static site, no deploy. **No staging service.** 
- `wrangler.toml`: `bizsense-ai`, output `dist`, `VITE_API_BASE_URL=""`, `VITE_ADMIN_BASE_PATH=/espace-pilotage`, `[env.production]`, `[env.production.vars]`; no `branch`. 
- CI `.github/workflows/ci.yml` `push main,dev,integration/**`, `pull_request main,dev`, no production deploy, `ALEMBIC_HEAD`, `DATABASE_URL` test, PG16, `BIZSENSE_TEST_POSTGRES_URL`, `BIZ_TEST_USE_POSTGRES`, no secret output, `npm`, `pip-audit`, `npm audit`, Docker. 
- backup workflow separate; no real restore. 
- `docs/RENDER.md` **absent**. `docs/PRODUCTION_ARCHITECTURE.md`, `docs/CLOUDFLARE_PAGES.md`, `docs/GO_LIVE.md`, `docs/POSTGRESQL.md`, `docs/BACKUP_AND_RESTORE.md`. 
- **Production validation required externally after authorization, not in Mission 1.** 

## 5. Status categories

**Implementé dans le code** | **testé automatiquement** | **configuré dans l'environnement** (render/wrangler only, no secret values read) | **validé production** (not verified) | **non vérifié**. No production claim. 
