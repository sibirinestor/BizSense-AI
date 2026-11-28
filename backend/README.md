# BizSense AI Backend (Phase 1)

Phase 1 implements the local simulated WhatsApp conversation foundation:

- FastAPI backend
- SQLAlchemy persistence (SQLite by default, PostgreSQL via `DATABASE_URL`)
- Messaging provider abstraction
- Simulated WhatsApp adapter
- Conversation and message persistence
- Message processing with welcome flow and basic conversation state

## Run locally

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

API: `http://127.0.0.1:8000`
Docs: `http://127.0.0.1:8000/docs`

## Simulated WhatsApp conversation

Use the simulation endpoint to test the conversation without Meta credentials:

```bash
curl -X POST http://127.0.0.1:8000/api/simulate/whatsapp \
  -H "Content-Type: application/json" \
  -d '{"from_number":"+22890000001","text":"Bonjour"}'
```

## Analyse financière P0-B (provider)

Le provider d'analyse financière est indépendant de `AI_PROVIDER` et des variables
`SALE_EXTRACTION_*`. Il est désactivé par défaut et ne crée ni endpoint ni migration.

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `FINANCIAL_ANALYSIS_PROVIDER` | `none` | `none` ou `rodium`. |
| `RODIUM_API_URL` | `https://api.rodiumai.io/v1` | Base URL de l'API compatible OpenAI. |
| `RODIUM_API_KEY` | vide | Obligatoire si le provider vaut `rodium`. |
| `RODIUM_MODEL` | vide | Obligatoire si le provider vaut `rodium` ; aucun modèle n'est supposé disponible. |
| `RODIUM_TIMEOUT_SECONDS` | `90` | Délai maximal d'un appel. |
| `RODIUM_MAX_OUTPUT_TOKENS` | `6000` | Limite de sortie, réflexion du modèle comprise. |
| `RODIUM_FALLBACK_MODELS` | vide | Modèles de secours de l'analyse, séparés par des virgules. |
| `RODIUM_FAST_MODEL` | `google/gemini-3.8-flash` | Messages WhatsApp et transcription. |
| `MESSAGE_UNDERSTANDING_PROVIDER` | `none` | `rodium` : reformule les messages non compris par les règles. |
| `SALE_EXTRACTION_PROVIDER` | `simulated` | `rodium` : IA, avec repli sur les règles. |
| `TRANSCRIPTION_PROVIDER` | `none` | `rodium` : messages vocaux. |
| `RODIUM_JSON_MODE` | `true` | Envoie `response_format={"type":"json_object"}` ; mettre `false` si le modèle ne le prend pas en charge. |
| `RODIUM_TOKEN_PARAMETER` | `max_tokens` | `max_tokens` ou `max_completion_tokens` selon le modèle. |

Exemple d'activation :

```bash
FINANCIAL_ANALYSIS_PROVIDER=rodium
RODIUM_API_KEY=...
RODIUM_MODEL=...
```

Le provider ne reçoit que des agrégats et des soldes : les identifiants internes, noms de
comptes, descriptions libres, catégories de transactions, notes de clôture et données
client sont exclus avant l'appel. Aucun retry automatique n'est effectué. Une clé ou un
modèle manquant produit une erreur de configuration sûre, sans exposer la clé.

## Authentification et e-mail

La vérification de compte et la réinitialisation de mot de passe utilisent un jeton JWT.
La livraison est configurable :

```dotenv
EMAIL_PROVIDER=smtp
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=...
SMTP_PASSWORD=...
SMTP_FROM=BizSense AI <no-reply@example.com>
SMTP_STARTTLS=true
FRONTEND_APP_URL=https://app.example.com
```

`EMAIL_PROVIDER=console` (développement) journalise le message sans l'envoyer. Les routes
`POST /api/auth/forgot-password` et `POST /api/auth/reset-password` répondent de façon générique
pour éviter l'énumération des comptes. Un jeton de reset est lié à l'empreinte du mot de passe et
ne peut être utilisé qu'une fois ; les JWT émis avant le reset sont révoqués.

## Inscription autonome WhatsApp-first

Un numéro inconnu n'obtient plus de compte automatiquement : il entre dans une inscription
conversationnelle, sans qu'aucun `User`, `Business` ni aucune conversation métier ne soit créé.

```text
Bonjour → nom du commerce → secteur (1–8 ou texte libre) → ville
        → « conditions » / « j'accepte » → « CONFIRMER » → compte créé
```

Règles appliquées :

- secteur et ville obligatoires ; consentement explicite (`CONSENT_VERSION`) **puis** confirmation
  finale avant toute écriture ;
- un numéro déjà rattaché à un compte reçoit les instructions de connexion : aucune création et
  aucun rattachement, même si le compte vient du Web ;
- expiration après 24 h d'inactivité ou 7 jours, avec effacement des données saisies ;
- « annuler » supprime les données collectées ;
- le simulateur ne prouve jamais la possession d'un numéro (seule une livraison Meta réelle le fait).

À la création, un lien d'accès personnel est envoyé : `{FRONTEND_APP_URL}/#acces=<jeton>`.
Seule l'empreinte SHA-256 est stockée, le lien est à usage unique et valable 15 minutes, un nouveau
lien révoque le précédent. **Le lien ne connecte jamais** : `POST /api/onboarding/access/exchange`
le consomme puis envoie un code OTP WhatsApp, et la session vient de `POST /api/auth/otp/verify`.
Le jeton voyage dans le fragment d'URL : il n'est jamais transmis au serveur ni dans `Referer`.
WhatsApp reste utilisable sans compte Web ; un échec d'envoi du lien ne crée jamais de doublon.

Tables : `whatsapp_onboarding_sessions` et `whatsapp_access_links` (migration
`0018_whatsapp_onboarding`). Tests : `app/tests/test_phase14_whatsapp_signup.py`.

## Tests

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest -q
```

PostgreSQL : les migrations sont validées sur PostgreSQL 16. Lancer `alembic upgrade head` avec
`DATABASE_URL=postgresql+psycopg://...` puis vérifier `alembic current`.

## Notes

- WhatsApp Cloud API is not connected in Phase 1. Real webhook verification/sending is Phase 5.
- AI transaction extraction is Phase 2/4; Phase 1 uses deterministic message handling and conversation state.
- Financial calculations are deterministic backend services; Phase 1 does not persist financial transactions yet.
