# Vérification OTP commune BizSense AI

Service central, provider-independent, durable PostgreSQL. **E-mail via Resend** + **WhatsApp via Meta WhatsApp Cloud API**. Réutilise l'authentification existante (JWT/cookie/CSRF/RBAC/multi-tenant). **Aucune authentification parallèle.** **Aucun fichier `docs/M5_*`.** **Aucun secret réel. Aucun envoi réel. Aucune migration distante. Aucun déploiement.**

## Architecture

- `backend/app/services/otp_service.py` : `OtpService`. Génération CSPRNG 6 chiffres, expiration 5 min, one-time, invalidation après succès, max 5 tentatives, renvoi 60 s, rate limiting partagé DB, invalidation anciens codes, concurrence/rejeu, séparation canaux, `pending|verified|expired|locked|cancelled`, marquage canal après succès.
- `backend/app/services/verification_delivery.py` : `ResendEmailProvider`, `WhatsAppCloudProvider.send_template`, mocks local, timeouts, HTTP/quota/config/indisponibilité, jamais de fallback silencieux production, jamais d'envoi réel sans credentials/template.
- `backend/app/models/verification_request.py` + `backend/alembic/versions/0029_verification_requests.py` + `backend/alembic/versions/0030_otp_hardening.py` : table `verification_requests`, contraintes `CHECK`, indexes, unique partial `uq_verification_requests_active_pending`, `users.pending_email`/`users.pending_phone`, tête `0030_otp_hardening`, réversible additif.
- `backend/app/api/routes/verification.py` : `POST .../request`, `.../confirm`, `.../resend`. Canal explicite `email|whatsapp`. Pydantic strict `extra=forbid`. Réponses uniformes. CSRF via `get_current_active_user`. RBAC/isolation multi-tenant inchangés.
- `backend/app/schemas/verification.py`.
- `SharedRateLimiter` existant + table `rate_limit_counters` ; pour OTP, rate limiting durable sur `verification_requests`. Aucun état mémoire-only. Protection brute force, enumeration, replay, spam.
- Frontend `src/components/VerificationPanel.jsx`, `src/lib/api.js`, `src/pages/Settings.jsx`. Choix méthode, code 6, compte à rebours, renvoi, changement canal, loading/success/error, accessible responsive. Parcours existants inscription/connexion/profil conservés.

## Sécurité OTP

- Code numérique strictement ASCII `[0-9]{6}` `secrets.randbelow(10**6)`. Aucun silent normalization.
- **Jamais en clair en base, logs, API.** Stocké `otp_hash` HMAC-SHA256 avec contexte (`bizsense.otp.v1`, canal, objet, `destination_hash`) + `verification_id`.
- `hmac.compare_digest`. Générique `Code de vérification invalide ou expiré.`. Aucune énumération de compte. Aucun canal mixé. Canal marqué vérifié uniquement après validation.
- E-mail et téléphone séparés. E.164 strict ; Togo local identifiable normalisé `+228...` ; **jamais valide uniquement parce que +228**.
- Expiration 300 s. Usage unique. Invalidation après succès. `attempts<=max_attempts`. `attempts` atomique. `SELECT ... FOR UPDATE`. `UPDATE ... WHERE status='pending'`. Rejeu impossible. Anciens codes `cancelled`. `pending|verified|expired|locked|cancelled`.
- Rate limits par user/destination/IP/période. Destination/IP stockées en empreinte. No clear PII en logs.
- CSRF protégé. JWT/cookie/CSRF/CORS/proxy/RBAC/multi-tenant inchangés. Opérations financières sensibles conservent `get_current_verified_user`/RBAC. Nouveaux comptes non bloqués arbitrairement ; comptes existants non cassés ; sensibles exigent vérification selon politique.

## Comptes nouveaux vs existants

- Inscription existante `/api/auth/register` conservée ; compte créé non vérifié ; pas de blocage arbitraire. Vérification e-mail OTP séparée de la preuve téléphone.
- Connexion `/api/auth/login` conservée. `/api/auth/otp/*`, `/api/auth/phone/verification/*`, `/api/auth/verify`, `/api/auth/resend-verification`, `/api/auth/phone/change/*` conservées.
- `/api/auth/verification/*` + `/auth/verification/*`. Si canal déjà vérifié, non requis. Sensibles financiers conservent `get_current_verified_user`.

## Endpoints

`POST /api/auth/verification/request` et `POST /auth/verification/request`
```json
{ "channel": "email", "destination": null, "purpose": "verify_channel" }
```
Réponse `{status,message,channel,expires_in,resend_after}`. Aucun code.

`POST .../confirm`
```json
{ "channel": "email", "code": "123456", "verification_id": "...", "purpose": "verify_channel" }
```
`verification_id` optionnel. Réponse `{status:"verified",channel,verified:true}`.

`POST .../resend` `{channel,destination?,purpose}` après 60 s. `429` si trop. `422` Pydantic. `400` générique. `429` rate. `503` fournisseur. CSRF si cookie.

Compatibles : `/api/auth/register`, `/api/auth/login`, `/api/auth/verify`, `/api/auth/resend-verification`, `/api/auth/otp/*`, `/api/auth/phone/verification/*`.

## Variables

`OTP_HASH_SECRET` (obligatoire, fort >=32, distinct de `AUTH_SECRET_KEY`, en production/staging ; fallback `AUTH_SECRET_KEY` local/test seulement), `OTP_TTL_SECONDS=300`, `OTP_MAX_ATTEMPTS=5`, `OTP_RESEND_DELAY_SECONDS=60`, `OTP_REQUESTS_PER_HOUR_PER_USER`, `OTP_REQUESTS_PER_HOUR_PER_DESTINATION`, `OTP_REQUESTS_PER_HOUR_PER_IP`, `OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_IP`, `OTP_CONFIRM_ATTEMPTS_PER_HOUR_PER_DESTINATION`. `PHONE_VERIFICATION_*` compat non-affaiblissant. `PHONE_VERIFICATION_EXPOSE_CODE` local seulement. **Pas `PHONE_VERIFICATION_PROVIDER`.** `PHONE_VERIFICATION_EXPOSE_CODE` local-only legacy, jamais prod ; nouveau endpoint jamais expose code.

**Resend:** `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `RESEND_REPLY_TO`, `RESEND_TIMEOUT_SECONDS`. Secrets backend. `EMAIL_PROVIDER=resend` ou `smtp` explicite ; console interdit production/staging. Mock local explicite ; **jamais fallback silencieux prod/staging**. `RESEND_API_KEY` absent prod => `503`. **Vérifier domaine d'envoi Resend** (DNS SPF/DKIM/DMARC, `from` aligné, domain verified). Quotas/429 => `503` provider. Timeouts/HTTP/config/unavailable normalisés. Jamais logger code/secret.

**Gmail API OAuth:** `EMAIL_PROVIDER=gmail`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `GMAIL_SENDER`, `GMAIL_TOKEN_URL`, `GMAIL_API_BASE_URL`, `GMAIL_TIMEOUT_SECONDS`. HTTPS 443 uniquement : contourne le filtrage des ports 25/465/587 sans proxy. Le refresh token est un secret backend durable ; jamais dans `render.yaml` ni Git. `GMAIL_SENDER` doit être le compte autorisé (ou un alias vérifié), sinon `403 PERMISSION_DENIED`. Compte Gmail gratuit : ~500 destinataires/jour. Consentement externe en statut « Testing » => refresh token expirant à 7 jours ; publier l'application (exception usage personnel, écran non vérifié) pour un jeton durable. Erreurs normalisées : `invalid_grant` (jeton révoqué/expiré), `429` (quota), `403` (alias non autorisé). Jamais logger jeton, secret, destinataire ni code.

**Meta WhatsApp Cloud:** `WHATSAPP_PROVIDER=cloud`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_API_VERSION`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_GRAPH_BASE_URL`, `WHATSAPP_TIMEOUT_SECONDS`, aliases `META_*`. `WHATSAPP_OTP_TEMPLATE_NAME`, `WHATSAPP_OTP_TEMPLATE_LANGUAGE`, `WHATSAPP_OTP_TEMPLATE_BUTTON_INDEX`. `WHATSAPP_PROVIDER=simulated` local. **Jamais simulation présentée comme envoi réel.** Jamais envoi réel sans credentials + template. **Pas contournement Meta.**

## Template WhatsApp approuvé

Créer dans Meta Business **template d'authentification** (category Authentication), nom `WHATSAPP_OTP_TEMPLATE_NAME`, langue `fr`, variable code + bouton OTP "copy code"/URL selon approbation. **Approuvé par Meta avant usage.** `components` envoyés : body param code + button param code. Sans template => `503`, pas d'envoi. Credentials Meta externes requis ; `WHATSAPP_APP_SECRET` webhook `X-Hub-Signature-256`. `/webhooks/whatsapp` inchangé. **VALIDATION META RESTANTE.** Callback HTTPS sans slash trailing pour webhook. No `WBxP` interne.

## Resend staging/prod

1. Domaine vérifié Resend. `RESEND_FROM_EMAIL`.
2. `RESEND_API_KEY` backend.
3. Migration locale `0029_verification_requests` + `0030_otp_hardening`. **Alembic local isolé seulement.**
4. `POST .../request`.
5. **Pas de test réel sans autorisation explicite.**

## Gmail OAuth staging/prod

1. Google Cloud Console : Gmail API activée, écran de consentement externe, scope `gmail.send`, compte Gmail testeur ajouté.
2. Client OAuth « Desktop app » ; `GMAIL_CLIENT_ID` et `GMAIL_CLIENT_SECRET` backend.
3. `python -m scripts.gmail_oauth_setup` en local (serveur loopback) ; copier le refresh token dans `GMAIL_REFRESH_TOKEN`.
4. `GMAIL_SENDER` = compte autorisé ; `EMAIL_PROVIDER=gmail`.
5. `POST .../request`, vérifier la réception réelle et les logs Gmail API.
6. **Pas de test réel sans autorisation explicite.**

## Tests

`backend/app/tests/test_otp_service.py`, `test_verification_api.py`. Mocks Resend/Meta (`httpx.MockTransport`). Aucun envoi réel. Aucune base production. `BIZ_TEST_DB_PATH` / `BIZ_TEST_USE_POSTGRES` + `BIZSENSE_TEST_POSTGRES_URL` local. Couverture generation/hash, expiry, valid/invalid, one-time, attempts, resend, rate, isolation email/whatsapp, unavailable, missing config, invalid number, existing/new, replay/concurrency, RBAC/multi-tenant non-régression, auth.

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-otp.db .venv/bin/pytest -o addopts='' -q app/tests/test_otp_service.py app/tests/test_verification_api.py
```

## Limites restantes

Pas prêt production sans `RESEND_API_KEY`, domaine Resend vérifié, `RESEND_FROM_EMAIL`, Meta `WHATSAPP_PROVIDER=cloud`, credentials, template approuvé, webhook HTTPS `WHATSAPP_APP_SECRET`, `PROXY_SHARED_SECRET`, `CORS`, `APP_ENV=production`, `DB_AUTO_MIGRATE=false`, `AUTH_SECRET_KEY`, migration `0030_otp_hardening`, `PG Pooler`/`sslmode=require` Neon, quotas provider. `SharedRateLimiter` DB sans fallback mémoire pour OTP ; `LoginRateLimiter` non-OTP single-process. `SharedRateLimiter` durable DB. Pas de `Redis` durable queue. No real message. No remote. No deploy. `WBxP` externe.
