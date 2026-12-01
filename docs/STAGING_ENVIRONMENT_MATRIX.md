# BizSense AI - Matrice staging

**Date :** 30 novembre 2026  
**Statut :** preparation locale; aucun service distant, aucun secret.  
**Reference :** `docs/ENVIRONMENT_MATRIX.md`, `docs/ENVIRONMENT_VARIABLES.md`, `docs/ENVIRONMENT_CONFIGURATION.md`.

---

## 1. Principe

- Preview `dev` utilise backend staging et base staging.
- Production `main` utilise backend production et base production.
- Jamais de secret ou base prod en preview/staging.
- `VITE_API_BASE_URL` vide en tous environnements non locaux.
- `API_ORIGIN` backend staging/prod.
- `PROXY_SHARED_SECRET` staging/prod distinct.
- `CORS_ORIGINS` frontend staging/prod.
- `FRONTEND_APP_URL` staging/prod.
- `DATABASE_URL` TLS.
- `DB_AUTO_MIGRATE=false`.
- `alembic_version` == `0028_ai_usage_costs`.
- `/health/ready` vert.

## 2. Matrice

| Variable / groupe | Local | Preview `dev` | Backend staging | Frontend prod | Backend prod | Notes |
|---|---|---|---|---|---|---|
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | vide | not relevant | vide | not relevant | same-origin `/api` |
| `VITE_ADMIN_BASE_PATH` | `/espace-pilotage` | `/espace-pilotage` | not relevant | `/espace-pilotage` | not relevant | `wrangler.toml` |
| `API_ORIGIN` | not relevant | staging backend origin | not relevant | prod backend origin | not relevant | Cloudflare Function |
| `PROXY_SHARED_SECRET` | not relevant | staging secret | staging secret | prod secret | prod secret | match Pages/Render, 32+, no browser |
| `APP_ENV` | local | staging | staging | production | production | production strict |
| `DATABASE_URL` | SQLite | not relevant | staging Neon/Postgres TLS | not relevant | prod Neon TLS | no prod in staging |
| `DB_AUTO_MIGRATE` | true local | false | false | not relevant | false | `scripts.migrate` |
| `AUTH_SECRET_KEY` | local | staging | staging | prod | prod | no reuse, no repo |
| `CORS_ORIGINS` | localhost | preview origin | staging API | prod origin | prod | explicit comma, no `*` |
| `FRONTEND_APP_URL` | localhost | preview URL | staging frontend | prod frontend | prod | links + CORS |
| `AI_GATEWAY_ALLOWED_MODELS` | empty/test | staging allowlist | staging allowlist | prod allowlist | prod allowlist | fail-closed |
| `RODIUM_*` | empty | staging or disabled | staging | prod or disabled | prod | no real call in mission |
| `TRANSCRIPTION_*` | empty | staging or none | staging or none | prod | prod | no TTS |
| `WHATSAPP_*` | simulated | staging or simulated | staging or simulated | prod or simulated | prod | no real Meta |
| `SMTP_*` | console | staging SMTP | staging SMTP | prod SMTP | prod SMTP | no real SMTP |
| `ADMIN_MFA_*` | true | true | true | true | true | MFA |
| `SUPPORT_PHONE` | empty | empty/no invented | empty/no invented | empty/no invented | empty/no invented | no invented |
| `DEFAULT_CURRENCY` | XOF | XOF | XOF | XOF | XOF | |
| `DEFAULT_TIMEZONE` | Africa/Lome | Africa/Lome | Africa/Lome | Africa/Lome | Africa/Lome | |

## 3. Regles

- Pas de secret dans le repo, frontend, logs, commits.
- Pas de base prod en staging.
- Pas de `APP_ENV=production` pour staging.
- Pas de `VITE_API_BASE_URL` absolue en prod.
- Pas de `CORS_ORIGINS=*` prod.
- `PROXY_SHARED_SECRET` match Pages/Render.
- `API_ORIGIN` staging distinct.
- `render.yaml branch` target `main` pour prod, pas deploy.
- `docs/RENDER.md` absent. <|end|><|start|>write to=assistant<|channel|>analysis<|message|>Created file successfully: docs/STAGING_ENVIRONMENT_MATRIX.md