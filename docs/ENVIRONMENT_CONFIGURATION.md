# Configuration par environnement - BizSense AI

> Toutes les valeurs ci-dessous sont **fictives**. Ne jamais versionner un fichier `.env` réel.
> Les variables marquées **Obligatoire (prod)** sont vérifiées par `validate_runtime_security()` au
> démarrage : le service refuse de démarrer si elles manquent ou sont faibles.

## 1. Backend - application et base

| Variable | Service | Obligatoire | Environnements | Description | Exemple fictif |
|---|---|---|---|---|---|
| `APP_NAME` | Backend | Non | Tous | Nom affiché dans OpenAPI | `BizSense AI` |
| `APP_ENV` | Backend | Oui | Tous | `development`, `staging`, `production` (alias `prod`) | `production` |
| `DEBUG` | Backend | Oui (prod) | Tous | Doit être `false` en production | `false` |
| `API_HOST` / `API_PORT` | Uvicorn | Non | Local | Écoute HTTP | `0.0.0.0` / `8000` |
| `DATABASE_URL` | Backend | Oui | Tous | SQLite en local, PostgreSQL en production avec TLS | `postgresql+psycopg://user:pass@host/db?sslmode=require` |
| `DB_AUTO_MIGRATE` | Backend | Non | Tous | Migrations au démarrage ; `false` en production | `false` |
| `DB_POOL_SIZE` | Backend | Non | PostgreSQL | Connexions du pool | `5` |
| `DB_MAX_OVERFLOW` | Backend | Non | PostgreSQL | Connexions supplémentaires | `5` |
| `DB_POOL_RECYCLE_SECONDS` | Backend | Non | PostgreSQL | Recyclage des connexions | `300` |
| `DB_POOL_TIMEOUT_SECONDS` | Backend | Non | PostgreSQL | Attente d'une connexion | `30` |
| `MAX_REQUEST_BODY_BYTES` | Backend | Non | Tous | Taille maximale d'un corps HTTP | `10000000` |
| `DEFAULT_TIMEZONE` | Backend | Non | Tous | Fuseau par défaut des nouveaux commerces | `Africa/Lome` |
| `DEFAULT_CURRENCY` | Backend | Non | Tous | Devise par défaut | `XOF` |
| `CONFIRMATION_EXPIRY_MINUTES` | Backend | Non | Tous | Durée de vie d'un aperçu à confirmer | `30` |

> **Note fuseau.** Le code utilise `Africa/Lome` (identifiant sans tiret) comme valeur par défaut.
> Les réglages Super Admin sont validés contre les fuseaux disponibles ; utiliser un identifiant
> IANA valide (`Africa/Lome`, `Africa/Accra`, `UTC`).

## 2. Backend - authentification et sécurité

| Variable | Service | Obligatoire | Environnements | Description | Exemple fictif |
|---|---|---|---|---|---|
| `AUTH_SECRET_KEY` | Backend | Oui (prod) | Tous | Clé de signature ; 32 caractères minimum en production | `valeur-fictive-32-caracteres-minimum` |
| `AUTH_ALGORITHM` | Backend | Non | Tous | Doit rester `HS256` | `HS256` |
| `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES` | Backend | Non | Tous | Durée de session marchand | `1440` |
| `ADMIN_ACCESS_TOKEN_EXPIRE_MINUTES` | Backend | Non | Tous | Durée de session administrateur | `480` |
| `AUTH_LOGIN_MAX_ATTEMPTS` | Backend | Non | Tous | Tentatives avant blocage | `30` |
| `AUTH_LOGIN_WINDOW_SECONDS` | Backend | Non | Tous | Fenêtre du limiteur | `300` |
| `ADMIN_MFA_REQUIRED_IN_PRODUCTION` | Backend | Oui (prod) | Production | Doit rester `true` | `true` |
| `ADMIN_MFA_ENROLLMENT_TTL_MINUTES` | Backend | Non | Tous | Durée de l'enrôlement MFA | `10` |
| `ADMIN_MFA_ACTIVATION_TTL_MINUTES` | Backend | Non | Tous | Durée de l'activation MFA | `10` |
| `CORS_ORIGINS` | Backend | Oui (prod) | Tous | Origines explicites, séparées par des virgules ; `*` interdit en production | `https://bizsense-ai.pages.dev` |
| `FORWARDED_ALLOW_IPS` | Backend | Non | Production | Proxys autorisés pour `X-Forwarded-For` | `*` |
| `PROXY_SHARED_SECRET` | Backend + Cloudflare | Oui (prod) | Production | Secret partagé avec la Function Pages ; 32 caractères minimum | `secret-fictif-partage` |
| `VERIFICATION_TOKEN_TTL_HOURS` | Backend | Non | Tous | Durée du lien de vérification | `24` |
| `PASSWORD_RESET_TOKEN_TTL_MINUTES` | Backend | Non | Tous | Durée du lien de réinitialisation | `30` |
| `PHONE_VERIFICATION_CODE_TTL_MINUTES` | Backend | Non | Tous | Durée du code WhatsApp | `10` |
| `PHONE_VERIFICATION_MAX_ATTEMPTS` | Backend | Non | Tous | Essais autorisés | `5` |
| `PHONE_VERIFICATION_RESEND_COOLDOWN_SECONDS` | Backend | Non | Tous | Délai entre deux envois | `60` |
| `PHONE_VERIFICATION_MAX_PER_HOUR` | Backend | Non | Tous | Plafond horaire | `5` |
| `PHONE_VERIFICATION_EXPOSE_CODE` | Backend | Non | Local/test uniquement | Affiche le code dans la réponse ; ignoré hors local | `true` |

## 3. Backend - WhatsApp / Meta

| Variable | Service | Obligatoire | Environnements | Description | Exemple fictif |
|---|---|---|---|---|---|
| `WHATSAPP_PROVIDER` | Backend | Oui (prod) | Tous | `simulated`, `cloud` ou `meta` ; `simulated` interdit en production | `cloud` |
| `WHATSAPP_VERIFY_TOKEN` | Backend + Meta | Oui (prod) | Production | Jeton de vérification du webhook | `jeton-fictif` |
| `WHATSAPP_ACCESS_TOKEN` | Backend | Oui (prod) | Production | Jeton Cloud API | `EAAG-valeur-fictive` |
| `WHATSAPP_PHONE_NUMBER_ID` | Backend | Oui (prod) | Production | Identifiant du numéro professionnel | `1234567890` |
| `WHATSAPP_APP_SECRET` | Backend | Oui (prod) | Production | Secret de signature HMAC | `secret-fictif-meta` |
| `WHATSAPP_BUSINESS_PHONE_NUMBER` | Backend | Non | Tous | Numéro affichable pour `wa.me` | `22890000000` |
| `WHATSAPP_DISPLAY_PHONE_NUMBER` | Backend | Non | Tous | Alias historique du numéro affichable | `22890000000` |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | Backend | Non | Tous | Identifiant WABA | `9876543210` |
| `WHATSAPP_API_VERSION` | Backend | Non | Tous | Version Graph API | `v26.0` |
| `WHATSAPP_GRAPH_BASE_URL` | Backend | Non | Tous | Base Graph API | `https://graph.facebook.com` |
| `WHATSAPP_TIMEOUT_SECONDS` | Backend | Non | Tous | Délai d'un envoi | `15` |
| `WHATSAPP_MAX_ATTEMPTS` | Backend | Non | Tous | Tentatives sortantes (429/5xx uniquement) | `3` |
| `WHATSAPP_RETRY_BACKOFF_SECONDS` | Backend | Non | Tous | Attente initiale | `0.5` |
| `WHATSAPP_RETRY_MAX_BACKOFF_SECONDS` | Backend | Non | Tous | Attente maximale | `4` |
| `WHATSAPP_CUSTOMER_SERVICE_WINDOW_HOURS` | Backend | Non | Tous | Fenêtre de réponse Meta | `24` |
| `WHATSAPP_WEBHOOK_RATE_LIMIT_PER_MINUTE` | Backend | Non | Tous | Protection du webhook par IP | `600` |

**Alias Meta.** `META_WHATSAPP_ACCESS_TOKEN`, `META_WHATSAPP_PHONE_NUMBER_ID`,
`META_WHATSAPP_BUSINESS_ACCOUNT_ID`, `META_WHATSAPP_APP_SECRET`, `META_WHATSAPP_VERIFY_TOKEN` et
`META_GRAPH_API_VERSION` remplacent les variables `WHATSAPP_*` **uniquement si celles-ci sont
vides**. Ne jamais définir les deux avec des valeurs différentes.

## 4. Backend - e-mail et confidentialité

| Variable | Service | Obligatoire | Environnements | Description | Exemple fictif |
|---|---|---|---|---|---|
| `EMAIL_PROVIDER` | Backend | Oui (prod) | Tous | `console` en local, `smtp` en production | `smtp` |
| `SMTP_HOST` | SMTP | Oui (prod) | Production | Hôte SMTP | `smtp.example.test` |
| `SMTP_PORT` | SMTP | Non | Production | Port | `587` |
| `SMTP_USERNAME` | SMTP | Oui (prod) | Production | Identifiant | `no-reply@example.test` |
| `SMTP_PASSWORD` | SMTP | Oui (prod) | Production | Mot de passe | `mot-de-passe-fictif` |
| `SMTP_FROM` | SMTP | Oui (prod) | Production | Expéditeur ; domaine réel obligatoire | `BizSense <no-reply@example.test>` |
| `SMTP_STARTTLS` | SMTP | Non | Production | STARTTLS | `true` |
| `SMTP_SSL` | SMTP | Non | Production | SSL direct | `false` |
| `SMTP_TIMEOUT_SECONDS` | SMTP | Non | Production | Délai | `10` |
| `FRONTEND_APP_URL` | Backend | Non | Tous | Base des liens envoyés | `https://bizsense-ai.pages.dev` |
| `PRIVACY_CONTACT_EMAIL` | Backend | Oui (prod) | Production | Contact affiché sur `/privacy` | `contact@example.test` |
| `SUPPORT_PHONE` | Backend | Non | Tous | Ligne d'assistance humaine | `+22890000000` |

## 5. Backend - IA (RodiumAI et passerelle)

| Variable | Service | Obligatoire | Environnements | Description | Exemple fictif |
|---|---|---|---|---|---|
| `FINANCIAL_ANALYSIS_PROVIDER` | Backend | Non | Tous | `none` ou `rodium` | `rodium` |
| `MESSAGE_UNDERSTANDING_PROVIDER` | Backend | Non | Tous | `none` ou `rodium` | `rodium` |
| `SALE_EXTRACTION_PROVIDER` | Backend | Non | Tous | `simulated` (défaut), `rodium`, `openai`, `none` | `rodium` |
| `TRANSCRIPTION_PROVIDER` | Backend | Non | Tous | `none`, `simulated`, `rodium`, `openai` | `rodium` |
| `RODIUM_API_KEY` | RodiumAI | Si provider `rodium` | Production | Clé d'accès ; jamais côté frontend | `cle-fictive` |
| `RODIUM_API_URL` | RodiumAI | Non | Tous | Base compatible OpenAI | `https://api.rodiumai.io/v1` |
| `RODIUM_MODEL` | RodiumAI | Si analyse `rodium` | Tous | Modèle d'analyse, identifiant exact | `anthropic/claude-haiku-5-5` |
| `RODIUM_FALLBACK_MODELS` | RodiumAI | Non | Tous | Modèles de secours, séparés par des virgules | `google/gemini-3.8-flash` |
| `RODIUM_TIMEOUT_SECONDS` | RodiumAI | Non | Tous | Délai de l'analyse | `90` |
| `RODIUM_MAX_OUTPUT_TOKENS` | RodiumAI | Non | Tous | Plafond de sortie | `6000` |
| `RODIUM_JSON_MODE` | RodiumAI | Non | Tous | `response_format=json_object` | `true` |
| `RODIUM_TOKEN_PARAMETER` | RodiumAI | Non | Tous | `max_tokens` ou `max_completion_tokens` | `max_tokens` |
| `RODIUM_FAST_MODEL` | RodiumAI | Non | Tous | Modèle de compréhension | `google/gemini-3.8-flash` |
| `RODIUM_FAST_TIMEOUT_SECONDS` | RodiumAI | Non | Tous | Délai de compréhension | `25` |
| `RODIUM_FAST_MAX_OUTPUT_TOKENS` | RodiumAI | Non | Tous | Plafond de sortie | `4000` |
| `RODIUM_FAST_REASONING_EFFORT` | RodiumAI | Non | Tous | Effort de raisonnement (`low` ou vide) | `low` |
| `RODIUM_STT_MODEL` | RodiumAI | Non | Tous | Modèle de transcription | `google/gemini-3.5-transcribe` |
| `AI_GATEWAY_ALLOWED_MODELS` | AI Gateway | Oui pour tout appel IA | Tous | Paires `provider_access:model` séparées par des virgules ; vide = tout refusé | `rodium:google/gemini-3.8-flash` |
| `AI_GATEWAY_MAX_INPUT_CHARS` | AI Gateway | Non | Tous | Borne d'entrée ; `0` = aucune (historique) | `12000` |
| `AI_QUOTA_TIMEZONE` | AI Gateway | Non | Tous | Fuseau du mois de quota | `UTC` |
| `TRANSCRIPTION_TIMEOUT_SECONDS` | AI Gateway | Non | Tous | Délai STT | `60` |
| `TRANSCRIPTION_MODEL` | OpenAI STT | Non | Tous | Modèle si transcription OpenAI | `gpt-4o-mini-transcribe` |
| `TRANSCRIPTION_API_KEY` | OpenAI STT | Si provider `openai` | Production | Clé OpenAI | `cle-fictive` |
| `TRANSCRIPTION_API_URL` | OpenAI STT | Non | Tous | Endpoint | `https://api.openai.com/v1/audio/transcriptions` |
| `TRANSCRIPTION_MAX_BYTES` | STT | Non | Tous | Taille maximale | `10485760` |
| `TRANSCRIPTION_MAX_DURATION_SECONDS` | STT | Non | Tous | Durée maximale | `300` |
| `TRANSCRIPTION_ALLOWED_MIME_TYPES` | STT | Non | Tous | Types acceptés | `audio/ogg,audio/mpeg` |
| `SALE_EXTRACTION_API_KEY` | OpenAI (legacy) | Si provider `openai` | Production | Clé du fournisseur d'extraction | `cle-fictive` |
| `SALE_EXTRACTION_API_URL` | OpenAI (legacy) | Non | Tous | Endpoint | `https://api.openai.com/v1/chat/completions` |
| `SALE_EXTRACTION_MODEL` | OpenAI (legacy) | Non | Tous | Modèle | `gpt-4o-mini` |
| `SALE_EXTRACTION_TIMEOUT_SECONDS` | OpenAI (legacy) | Non | Tous | Délai | `20` |
| `AI_PROVIDER` | Legacy | Non | Tous | Conservé pour compatibilité, non utilisé par l'analyse | `mock` |
| `STT_PROVIDER` / `STT_API_KEY` | Legacy | Non | Tous | Conservés pour compatibilité | `mock` |

> **Politique IA.** Un appel n'est possible que si le modèle est à la fois **vérifié** dans
> `registry.py` et **présent** dans `AI_GATEWAY_ALLOWED_MODELS`. Une variable absente ne réactive
> jamais un modèle. Pour connaître l'état réel : `GET /api/admin/ai-models` (Super Admin).

## 6. Frontend - Vite

| Variable | Service | Obligatoire | Environnements | Description | Exemple fictif |
|---|---|---|---|---|---|
| `VITE_API_BASE_URL` | Frontend | Non | Tous | Base de l'API ; sinon déduite de l'hôte | `https://api.example.test` |
| `VITE_API_URL` | Frontend | Non | Tous | Alias historique | `https://api.example.test` |
| `VITE_ADMIN_BASE_PATH` | Frontend | Non | Tous | Chemin de l'espace admin | `/espace-pilotage` |
| `VITE_WHATSAPP_NUMBER` | Frontend | Non | Tous | Numéro affiché sur la landing | `22890000000` |
| `VITE_SUPPORT_PHONE` | Frontend | Non | Tous | Téléphone d'assistance | `+22890000000` |
| `VITE_CONTACT_EMAIL` | Frontend | Non | Tous | E-mail de contact | `contact@example.test` |

## 7. Cloudflare Pages et Render

| Variable | Service | Description |
|---|---|---|
| `PROXY_SHARED_SECRET` | Cloudflare Pages | Doit être identique à la valeur Render ; sinon toutes les routes API répondent 403 |
| `API_ORIGIN` (selon `functions/api/[[path]].js`) | Cloudflare Pages | Origine du backend Render relayée par la Function |
| `DATABASE_URL` | Render | Renseignée manuellement (`sync: false`), TLS obligatoire |
| `AUTH_SECRET_KEY` | Render | Générée par Render (`generateValue: true`) |
| `PROXY_SHARED_SECRET` | Render | Générée par Render, à recopier dans Cloudflare |
| Secrets SMTP, Meta et RodiumAI | Render | `sync: false` : saisis dans le tableau de bord, jamais dans `render.yaml` |

## 8. Variables de test et CI

| Variable | Usage |
|---|---|
| `BIZ_TEST_DB_PATH` | Chemin SQLite isolé pour une exécution de tests parallèle |
| `BIZ_TEST_USE_POSTGRES` | `1` pour exécuter la suite sur PostgreSQL |
| `BIZSENSE_TEST_POSTGRES_URL` | URL PostgreSQL de test (schémas temporaires) |
| `ALEMBIC_HEAD` | Renseignée par la CI à partir de `alembic heads` ; utilisée pour vérifier le schéma migré |

## 9. Ce qu'il ne faut jamais versionner

`.env`, `backend/.env`, clés API, secrets Meta, jetons WhatsApp, identifiants SMTP, clés privées,
dumps PostgreSQL/SQLite, bases de test, captures d'artefacts, `node_modules/`, `dist/`, caches.
`backend/.env.example` et `.env.example` ne contiennent que des noms et des valeurs fictives.
