# BizSense AI - Render

**Date :** 1er decembre 2026  
**Statut :** preparation locale; aucune modification Render, aucun deploy, aucun secret.  
**Reference :** `render.yaml`, `docs/PRODUCTION_ARCHITECTURE.md`, `docs/STAGING_DEPLOYMENT_GUIDE.md`, `docs/STAGING_ENVIRONMENT_MATRIX.md`, `docs/ENVIRONMENT_MATRIX.md`, `docs/BACKUP_AND_RESTORE.md`.

---

## 1. Service

`render.yaml` definit `bizsense-backend`, `type: web`, `runtime: docker`, `plan: starter`, `region: frankfurt`, `branch: dev`, `dockerfilePath: ./backend/Dockerfile`, `dockerContext: ./backend`, `healthCheckPath: /health/ready`, `preDeployCommand: python -m scripts.migrate`, `autoDeployTrigger: off`.

**Production target proposed, not applied:** production `branch: main`, `APP_ENV=production`, `DEBUG=false`, `DB_AUTO_MIGRATE=false`, `autoDeployTrigger: off`, migrations explicit, `main` not modified. **No deploy.** 

**Staging proposed, not applied:** separate backend staging, `APP_ENV=staging`, separate `DATABASE_URL`, `AUTH_SECRET_KEY`, `PROXY_SHARED_SECRET`, `CORS_ORIGINS`, `FRONTEND_APP_URL`, `API_ORIGIN`, `AI_GATEWAY_ALLOWED_MODELS`, `RODIUM_*`, `WHATSAPP_*`, `SMTP_*`, `/health/ready`. No prod secrets. 

## 2. Backend Docker

`backend/Dockerfile python:3.11-slim`, non-root `uid=10001`, `EXPOSE 8000`, `PORT`, `uvicorn app.main:app --host 0.0.0.0`, `--proxy-headers`, `FORWARDED_ALLOW_IPS`. 

## 3. Variables (no values)

`APP_ENV`, `DEBUG`, `DATABASE_URL`, `DB_AUTO_MIGRATE`, `MAX_REQUEST_BODY_BYTES`, `AUTH_SECRET_KEY`, `AUTH_ALGORITHM=HS256`, `FORWARDED_ALLOW_IPS`, `PROXY_SHARED_SECRET`, `CORS_ORIGINS`, `FRONTEND_APP_URL`, `PRIVACY_CONTACT_EMAIL`, `SUPPORT_PHONE`, `EMAIL_PROVIDER`, `SMTP_*`, `WHATSAPP_PROVIDER`, `WHATSAPP_*`, `RODIUM_API_KEY`, `RODIUM_API_URL`, `RODIUM_MODEL`, `RODIUM_FALLBACK_MODELS`, `RODIUM_FAST_MODEL`, `RODIUM_STT_MODEL`, `RODIUM_*`, `FINANCIAL_ANALYSIS_PROVIDER`, `MESSAGE_UNDERSTANDING_PROVIDER`, `SALE_EXTRACTION_PROVIDER`, `AI_GATEWAY_ALLOWED_MODELS`, `TRANSCRIPTION_PROVIDER`, `TRANSCRIPTION_*`, `ADMIN_MFA_*`, `DEFAULT_*`, `CONFIRMATION_EXPIRY_MINUTES`. 

**JWT naming:** code uses `Settings.auth_algorithm`, env `AUTH_ALGORITHM`, production `HS256`, fallback `JWT_ALGORITHM` constant; not both. No `JWT_ALGORITHM` repo key. 

**`FORWARDED_ALLOW_IPS="*"`** in `render.yaml` relies on Render private proxy; do not expose container directly; restrict if possible. 

**Proxy:** `PROXY_SHARED_SECRET` must match Cloudflare `PROXY_SHARED_SECRET`; `API_ORIGIN` must point to Render origin; production rejects direct calls without `X-BizSense-Proxy-Secret`, except `/health`,`/health/ready`,`/privacy`, Meta webhooks. `functions/_lib/apiProxy.js` now requires `API_ORIGIN`, no production fallback. 

## 4. Migration

`DATABASE_URL` PostgreSQL/Neon `?sslmode=require`, `DB_AUTO_MIGRATE=false`, `preDeployCommand python -m scripts.migrate`, `alembic upgrade head`, `alembic_version` `0028_ai_usage_costs`, `schema_compat`, `/health/ready`. No real migration. 

## 5. Secrets

`render.yaml` `sync:false` / `generateValue`, no secret in repo/frontend/logs. `.env` not versioned. No production change. 

## 6. Health

`/health`, `/health/ready`, `/health/ready` checks `DATABASE_URL`, schema `0028`, `AUTH_SECRET_KEY`, `PROXY_SHARED_SECRET`, `SMTP`, `WHATSAPP`, `RODIUM`, `TRANSCRIPTION`, `FRONTEND_APP_URL`, `PRIVACY`, no secrets. `healthCheckPath /health/ready`. 

## 7. Backup

`scripts.backup_database`, `verify_backup`, `docs/BACKUP_AND_RESTORE.md`, RPO/RTO to validate, offsite. No production backup. 
