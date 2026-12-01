# Variables d'environnement

Référence complète des réglages du backend. Chaque valeur ci-dessous est un **exemple
fictif** : aucun secret réel ne doit être écrit dans un document, un ticket ou un commit.

## Chargement

Le backend lit sa configuration avec `pydantic-settings` (`backend/app/core/config.py`) :

1. variables d'environnement du processus (prioritaires) ;
2. fichier `backend/.env` ;
3. fichier `.env` à la racine du dépôt.

Les variables inconnues sont ignorées (`extra="ignore"`). Copiez `backend/.env.example`
vers `backend/.env` en local ; en production, injectez les valeurs par le gestionnaire de
secrets de la plateforme (jamais dans l'image Docker ni dans le dépôt).

En développement, `AUTH_SECRET_KEY` et `WHATSAPP_VERIFY_TOKEN` vides sont remplacés par des
valeurs éphémères générées au démarrage : les sessions et le jeton de vérification Meta ne
survivent donc pas à un redémarrage. En production, une valeur vide fait **échouer le
démarrage** (voir « Validation stricte »).

## Base de données

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `DATABASE_URL` | oui en prod | URL SQLAlchemy | `sqlite:///./data/bizsense.db` | Connexion principale. PostgreSQL : `postgresql+psycopg://user:pass@host:5432/db`. Les formes `postgres://` et `postgresql://` sont converties automatiquement en `postgresql+psycopg://`. |
| `BIZSENSE_TEST_POSTGRES_URL` | non | URL SQLAlchemy | *(vide)* | **Tests uniquement.** Active les tests PostgreSQL ; sans elle, ils sont ignorés. Jamais la base de production. |
| `BIZ_TEST_DB_PATH` | non | chemin fichier | `app/tests/test_bizsense.db` | **Tests uniquement.** Fichier SQLite de test, pour isoler des exécutions parallèles. |
| `DB_AUTO_MIGRATE` | non | booléen | `true` | Migrations Alembic au démarrage. À mettre à `false` en production (Render) : `scripts/migrate.py` s'exécute avant le déploiement. |
| `DB_POOL_SIZE` | non | entier | `5` | Connexions persistantes du pool PostgreSQL. |
| `DB_MAX_OVERFLOW` | non | entier | `5` | Connexions supplémentaires autorisées au-delà de `DB_POOL_SIZE`. |
| `DB_POOL_RECYCLE_SECONDS` | non | entier | `300` | Âge maximal d'une connexion avant recyclage. |
| `DB_POOL_TIMEOUT_SECONDS` | non | entier | `30` | Attente maximale d'une connexion libre. |

Détails PostgreSQL, pool et migrations : [`POSTGRESQL.md`](POSTGRESQL.md).

## Application

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `APP_NAME` | non | texte | `BizSense AI` | Nom exposé par l'API. |
| `APP_ENV` | oui en prod | `production` \| `staging` \| `development` \| `test` | `development` | Active ou non la validation stricte. Une valeur inconnue bloque le démarrage. |
| `DEBUG` | non | booléen | `true` | Doit être `false` en production (sinon refus au démarrage). |
| `API_HOST` / `API_PORT` | non | `0.0.0.0` / entier | `0.0.0.0` / `8000` | Utilisés en lancement local ; l'image Docker écoute `$PORT`. |
| `DEFAULT_TIMEZONE` | non | fuseau IANA | `Africa/Lome` | Fuseau par défaut des commerces. |
| `DEFAULT_CURRENCY` | non | code devise | `XOF` | Devise par défaut. |
| `CONFIRMATION_EXPIRY_MINUTES` | non | entier | `30` | Durée de validité d'une confirmation en attente. |

## Authentification

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `AUTH_SECRET_KEY` | **oui en prod** | ≥ 32 caractères aléatoires | vide (éphémère en dev) | Signature des JWT. Une valeur faible ou vide bloque le démarrage en production. |
| `AUTH_ALGORITHM` | non | `HS256` | `HS256` | Algorithme de signature. |
| `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES` | non | entier | `1440` | Durée de vie d'un jeton (24 h). |
| `AUTH_LOGIN_MAX_ATTEMPTS` | non | entier | `30` | Tentatives de connexion avant blocage temporaire. |
| `AUTH_LOGIN_WINDOW_SECONDS` | non | entier | `300` | Fenêtre du compteur de tentatives (en mémoire, par processus). |
| `VERIFICATION_TOKEN_TTL_HOURS` | non | entier | `24` | Validité du lien de vérification d'e-mail. |
| `PASSWORD_RESET_TOKEN_TTL_MINUTES` | non | entier | `30` | Validité du lien de réinitialisation. |
| `PHONE_VERIFICATION_CODE_TTL_MINUTES` | non | entier | `10` | Validité du code WhatsApp de preuve de numéro. |
| `PHONE_VERIFICATION_MAX_ATTEMPTS` | non | entier | `5` | Essais autorisés par code. |
| `PHONE_VERIFICATION_RESEND_COOLDOWN_SECONDS` | non | entier | `60` | Délai minimal entre deux envois. |
| `PHONE_VERIFICATION_MAX_PER_HOUR` | non | entier | `5` | Plafond horaire par compte. |
| `PHONE_VERIFICATION_EXPOSE_CODE` | non | booléen | `false` | Affiche le code en clair **en développement local uniquement** ; ignoré en staging/production. Nécessaire pour tester la connexion par téléphone sans livraison WhatsApp réelle. |

La connexion par numéro (`POST /api/auth/otp/request` puis `/otp/verify`) utilise les
mêmes réglages de durée, d'essais et de débit que la vérification de numéro. La route
`POST /api/simulate/whatsapp` est **indisponible dès que `WHATSAPP_PROVIDER` n'est pas
`simulated`** : elle ne peut donc jamais faire envoyer un message réel à un numéro
arbitraire.

Générer un secret : `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

## CORS et URLs publiques

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `CORS_ORIGINS` | **oui en prod** | origines séparées par virgule | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000` | Origines autorisées. `*` est refusé. **Aucune origine Render ni `FRONTEND_APP_URL` n'est ajoutée automatiquement** dans le code actuel : tout est listé explicitement. Voir `docs/ENVIRONMENT_MATRIX.md`. |
| `FRONTEND_APP_URL` | oui pour les e-mails | URL absolue | `http://localhost:5173` | Base des liens de vérification et de réinitialisation. |
| `PRIVACY_CONTACT_EMAIL` | **oui en prod** | e-mail | vide | Contact affiché sur `/privacy` (exigé par Meta). |
| `SUPPORT_PHONE` | non | numéro international | vide | Ligne d’assistance humaine, distincte du bot. Vide = aucun numéro inventé ; la page l’annonce comme à venir. |

Exemple : `CORS_ORIGINS=https://app.example.com,https://www.example.com`.

## WhatsApp Cloud API

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `WHATSAPP_PROVIDER` | oui | `simulated` \| `cloud` | `simulated` | `simulated` est refusé en production. |
| `WHATSAPP_VERIFY_TOKEN` | oui si `cloud` | texte aléatoire | vide (éphémère en dev) | Vérification du webhook Meta. |
| `WHATSAPP_ACCESS_TOKEN` | oui si `cloud` | jeton Meta | vide | Envoi des messages. |
| `WHATSAPP_PHONE_NUMBER_ID` | oui si `cloud` | identifiant numérique | vide | Numéro expéditeur. |
| `WHATSAPP_APP_SECRET` | oui si `cloud` | ≥ 16 caractères | vide | Vérification de la signature des webhooks. |
| `WHATSAPP_BUSINESS_PHONE_NUMBER` | non | chiffres | vide en code, `22873394050` en modèle | Numéro officiel du bot, affiché et utilisé pour le lien `wa.me`. |
| `WHATSAPP_DISPLAY_PHONE_NUMBER` | non | chiffres | vide | Ancien alias du numéro affiché, encore supporté. |
| `WHATSAPP_API_VERSION` | non | `v26.0` | `v26.0` | Version Graph API. |
| `WHATSAPP_GRAPH_BASE_URL` | non | URL | `https://graph.facebook.com` | Base Graph API. |
| `WHATSAPP_TIMEOUT_SECONDS` | non | flottant | `15` | Délai d'appel Meta. |
| `FORWARDED_ALLOW_IPS` | non | adresses ou `*` | `127.0.0.1` | Proxies dont `X-Forwarded-For` est accepté. `*` sur Render, où seul le proxy de la plateforme doit parler au conteneur. Voir la note ci-dessous. |

**Note sur l'IP cliente.** Le proxy Cloudflare Pages transmet l'IP réelle du
navigateur dans `X-Forwarded-For` (à partir de `CF-Connecting-IP`), afin que les
limites par IP et les journaux d'audit ne voient pas uniquement les IP de l'edge.
Contrepartie connue : l'URL `*.onrender.com` reste publiquement joignable, donc un
appel direct peut forger cet en-tête. C'est pourquoi toutes les limites sensibles
sont aussi indexées sur le compte (`otp:<ip>:<téléphone>`,
`otp-verify:<ip>:<téléphone>`, `admin:<ip>:<email>`) : usurper une IP ne contourne
pas les protections par compte. Une restriction stricte à l'origine Cloudflare
(Cloudflare Tunnel ou liste d'IP autorisées) est l'évolution recommandée.

Procédure Meta complète : [`GO_LIVE.md`](GO_LIVE.md) et [`WHATSAPP_SETUP.md`](WHATSAPP_SETUP.md).

## E-mail

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `EMAIL_PROVIDER` | oui en prod | `console` \| `smtp` | `console` | `console` écrit le jeton dans les logs : usage local seulement. |
| `SMTP_HOST` | oui si `smtp` | hôte | vide | Serveur sortant. |
| `SMTP_PORT` | non | entier | `587` | Port SMTP. |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | selon le serveur | texte | vide | Identifiants SMTP. |
| `SMTP_FROM` | oui si `smtp` | `Nom <adresse>` | `BizSense AI <no-reply@bizsense.local>` | Expéditeur. Un domaine `@bizsense.local` est refusé en production. |
| `SMTP_STARTTLS` / `SMTP_SSL` | non | booléen | `true` / `false` | Sécurité du transport. |
| `SMTP_TIMEOUT_SECONDS` | non | flottant | `10` | Délai d'envoi. |

## Fournisseurs IA

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `FINANCIAL_ANALYSIS_PROVIDER` | non | `none` \| `rodium` | `none` | Analyse financière. `rodium` exige `RODIUM_API_KEY` et `RODIUM_MODEL`. |
| `RODIUM_API_KEY` | oui si Rodium | jeton | vide | Clé du fournisseur. |
| `RODIUM_API_URL` | non | URL | `https://api.rodiumai.io/v1` | Point d'entrée. |
| `RODIUM_MODEL` | oui si Rodium | identifiant modèle | vide | Modèle d'analyse. |
| `RODIUM_FALLBACK_MODELS` | non | liste séparée par virgule | vide | Modèles de secours. |
| `RODIUM_TIMEOUT_SECONDS` / `RODIUM_MAX_OUTPUT_TOKENS` | non | flottant / entier | `90` / `6000` | Bornes d'appel. |
| `RODIUM_JSON_MODE` | non | booléen | `true` | Mode JSON du fournisseur. |
| `RODIUM_TOKEN_PARAMETER` | non | `max_tokens` \| `max_completion_tokens` | `max_tokens` | Nom du paramètre de plafond. |
| `RODIUM_FAST_MODEL` | non | identifiant modèle | `google/gemini-3.8-flash` | Modèle rapide (compréhension, transcription). |
| `RODIUM_FAST_TIMEOUT_SECONDS` / `RODIUM_FAST_MAX_OUTPUT_TOKENS` / `RODIUM_FAST_REASONING_EFFORT` | non | flottant / entier / `low`… | `25` / `4000` / `low` | Réglages du modèle rapide. |
| `MESSAGE_UNDERSTANDING_PROVIDER` | non | `none` \| `rodium` | `none` | Reformulation des messages non compris. |
| `SALE_EXTRACTION_PROVIDER` | non | `simulated` \| `rodium` \| `openai` \| `none` | `simulated` | Compréhension des ventes. |
| `SALE_EXTRACTION_API_KEY` / `SALE_EXTRACTION_API_URL` / `SALE_EXTRACTION_MODEL` / `SALE_EXTRACTION_TIMEOUT_SECONDS` | selon le provider | texte / URL / modèle / flottant | vide / OpenAI / `gpt-4o-mini` / `20` | Réglages de l'extraction de ventes. |
| `TRANSCRIPTION_PROVIDER` | non | `none` \| `simulated` \| `rodium` \| `openai` | `none` | Transcription des vocaux. |
| `TRANSCRIPTION_API_KEY` | oui si `openai` | jeton | vide | Clé de transcription. |
| `TRANSCRIPTION_API_URL` / `TRANSCRIPTION_MODEL` | non | URL / modèle | OpenAI / `gpt-4o-mini-transcribe` | Endpoint compatible `/audio/transcriptions`. |
| `TRANSCRIPTION_MAX_BYTES` / `TRANSCRIPTION_MAX_DURATION_SECONDS` | non | entier | `10485760` / `300` | Limites d'entrée. |
| `TRANSCRIPTION_ALLOWED_MIME_TYPES` | non | liste CSV | `audio/ogg,audio/mpeg,audio/mp4,audio/wav,audio/webm,audio/m4a,audio/x-m4a` | Types MIME acceptés pour un vocal. |
| `AI_PROVIDER`, `STT_PROVIDER`, `STT_API_KEY` | non | — | `mock`, `mock`, vide | Anciens drapeaux conservés pour compatibilité ; ne pilotent pas les providers ci-dessus. |

Les montants, soldes et statuts restent calculés et validés par le backend ; les
fournisseurs IA ne produisent que du texte explicatif.

## Frontend (Cloudflare Pages)

Variables lues **au build** par Vite, déclarées dans le projet Cloudflare Pages :

| Variable | Obligatoire | Format | Défaut | Rôle |
| --- | --- | --- | --- | --- |
| `VITE_API_BASE_URL` | non | URL absolue ou vide | *(vide)* | Base de l'API appelée par le navigateur. Vide = same-origin via le proxy `/api/*` de Cloudflare Pages. |
| `VITE_API_URL` | non | URL absolue | *(vide)* | Ancien nom, encore accepté si `VITE_API_BASE_URL` est vide. |
| `VITE_ADMIN_BASE_PATH` | non | chemin | `/espace-pilotage` | Base du back-office. Ne pas utiliser `/admin` ni `/console`. |
| `VITE_WHATSAPP_NUMBER` | non | chiffres, indicatif pays inclus | `22873394050` dans le modèle | Numéro du **bot** uniquement, à faire correspondre au numéro enregistré dans Meta. L'ancien numéro de test `15551463984` est refusé. |
| `VITE_SUPPORT_PHONE` | non | chiffres, indicatif pays inclus | *(vide)* | Numéro d’assistance humaine, distinct du bot. Vide = « bientôt disponible », sans numéro fictif. |
| `VITE_CONTACT_EMAIL` | non | adresse e-mail | *(vide)* | Adresse de contact publique. Vide = aucun e-mail inventé ; le site invite à utiliser les canaux disponibles. |

Tout ce qui est préfixé `VITE_` est **public** (inclus dans le JavaScript livré). Aucun
secret, aucune clé de fournisseur et aucune chaîne de connexion ne doit porter ce préfixe.

### Variable côté Pages Functions (non publique par défaut)

| Variable | Obligatoire | Rôle |
| --- | --- | --- |
| `API_ORIGIN` | oui | Origine du backend Render, utilisée par `functions/api/[[path]].js` et `functions/privacy.js`. Seul endroit où l'URL du backend est stockée côté frontend. |

Sans `API_ORIGIN`, le proxy retombe sur `https://bizsense-backend.onrender.com` (valeur de
repli de `functions/_lib/apiProxy.js`) : définissez-la explicitement pour éviter une
mauvaise cible en cas de changement de service.

## Validation stricte au démarrage

`validate_runtime_security()` s'exécute avant l'ouverture du service. En
`APP_ENV=production`, le démarrage échoue si :

- `AUTH_SECRET_KEY` est vide, faible ou fait moins de 32 caractères ;
- `DEBUG` est vrai ;
- `CORS_ORIGINS` est vide ou contient `*` ;
- `PRIVACY_CONTACT_EMAIL` est vide ;
- `WHATSAPP_PROVIDER=simulated`, ou la configuration Cloud est incomplète ;
- `FINANCIAL_ANALYSIS_PROVIDER=rodium` sans `RODIUM_API_KEY` ou `RODIUM_MODEL` ;
- `MESSAGE_UNDERSTANDING_PROVIDER`, `SALE_EXTRACTION_PROVIDER` ou
  `TRANSCRIPTION_PROVIDER` vaut `rodium` sans `RODIUM_API_KEY` ;
- `TRANSCRIPTION_PROVIDER=openai` sans `TRANSCRIPTION_API_KEY`.

En `staging`, ces contrôles ne s'appliquent pas : le service démarre même incomplet, ce qui
permet de préparer un déploiement. Ne considérez jamais un service `staging` comme prêt pour
des données réelles.

## Contrôle sans secret

```bash
curl -s https://api.example.com/health/ready | jq
```

`checks.database`, `missing` et `email_missing` indiquent ce qui manque, sans jamais
renvoyer la valeur d'un secret.
