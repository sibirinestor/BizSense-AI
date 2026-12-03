# BizSense AI - Guide staging

**Date :** 30 novembre 2026  
**Statut :** preparation locale; aucun service distant cree, aucune modification Render/Cloudflare, aucun deploy.  
**Branche cible :** `dev` preview. Production `main` non modifiee. `render.yaml branch: dev`, `APP_ENV=production`, `autoDeployTrigger: off`.

---

## 1. Principe

- `dev` -> Cloudflare Preview -> backend staging -> base PostgreSQL staging.
- `main` -> Cloudflare Production -> backend production -> base production.
- Ne jamais fusionner `dev` et `main` sans plan et validation.
- Ne jamais utiliser les secrets ou bases de production en preview/staging.

## 2. Frontend staging

- Cloudflare Pages project `bizsense-ai`.
- Build `npm ci && npm run build`, output `dist`, root repo, Node 20/22.
- `VITE_API_BASE_URL` vide.
- `VITE_ADMIN_BASE_PATH=/espace-pilotage`.
- `API_ORIGIN=https://<backend-staging>.onrender.com`.
- `PROXY_SHARED_SECRET` staging, identique staging backend.
- Preview deployments actives, `Cloudflare Access` si donnees demo.
- `wrangler.toml` `[env.production]` pour prod, preview par defaut.

## 3. Backend staging

- Service Render separe si possible.
- `APP_ENV=staging` (ou preview), `DEBUG=false`.
- `DATABASE_URL=postgresql+psycopg://...?sslmode=require` staging.
- `DB_AUTO_MIGRATE=false`.
- `preDeployCommand python -m scripts.migrate`.
- `AUTH_SECRET_KEY` staging, fort, distinct.
- `PROXY_SHARED_SECRET` staging.
- `CORS_ORIGINS=https://<frontend-preview>.pages.dev` et staging frontend.
- `FRONTEND_APP_URL=https://<frontend-preview>.pages.dev`.
- `AI_GATEWAY_ALLOWED_MODELS=provider_access:model,...` staging.
- `RODIUM_*` staging ou disabled.
- `TRANSCRIPTION_*` staging ou `none`.
- `WHATSAPP_PROVIDER=simulated` ou staging cloud avec secrets staging.
- `EMAIL_PROVIDER=smtp` + SMTP staging ou `console` staging.
- `SUPPORT_PHONE` vide si non configure.
- `PRIVACY_CONTACT_EMAIL` reel.
- `ADMIN_MFA_REQUIRED_IN_PRODUCTION=true`.

## 4. Base staging

- PostgreSQL dedie.
- Aucune reutilisation prod.
- `alembic upgrade head`.
- `alembic_version` == `0028_ai_usage_costs`.
- `/health/ready`.
- Pas de migration reelle sur Neon.
- Sauvegarde/restauration a valider.

## 5. Proxy staging

- `functions/api/[[path]].js`.
- `_lib/apiProxy.js`.
- `API_ORIGIN`.
- `PROXY_SHARED_SECRET`.
- strip `cf-*`, `host`, `x-forwarded-*`.
- `X-Forwarded-For` depuis `CF-Connecting-IP`.
- no-store.
- Meta webhook exempt + HMAC.
- `CORS_ORIGINS` backend staging.

## 6. Procedure de deploiement staging

1. Tests locaux verts.
2. Push `dev` (pas `main`).
3. Cloudflare Pages build.
4. Render staging deploy.
5. `python -m scripts.migrate`.
6. Verifier `/health`, `/health/ready`.
7. Verifier `CORS`, cookies, CSRF.
8. Tester parcours complet.
9. Ne pas modifier prod.
10. Documenter resultat.

## 7. Blocages

- Pas de staging cree.
- Pas de secrets staging.
- Pas de base staging.
- `render.yaml branch: dev`, `APP_ENV=production`, `autoDeployTrigger: off`.
- Pas de `docs/RENDER.md`.
- `main` non verifiee.
- CI distante non verifiee.

## 8. Securite staging

- `APP_ENV=staging` ou preview.
- `Secure` cookies selon environnement.
- `SameSite=lax`.
- CSRF.
- MFA.
- RBAC.
- `PROXY_SHARED_SECRET`.
- no secret in frontend.
- no `PHONE_VERIFICATION_PROVIDER`.
- no TTS.
- no prod DB.
- `PROXY` direct Render bloque. <|end|><|start|>write to=assistant<|channel|>analysis<|message|>Created file successfully: docs/STAGING_DEPLOYMENT_GUIDE.md