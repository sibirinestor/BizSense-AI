# BizSense AI

**Assistant de gestion financière pour les petits commerces de détail.**

BizSense AI aide un commerçant à saisir, suivre et comprendre ses ventes,
dépenses, crédits clients, remboursements et mouvements de trésorerie. Le
backend calcule tous les montants officiels ; l'IA comprend et reformule, mais
n'écrit jamais une opération financière et ne devient jamais source de vérité.

| | |
|---|---|
| **Statut** | MVP en développement actif (`dev` = staging) |
| **Cible** | Petits commerces de détail à Lomé (Togo) |
| **Devise / fuseau** | XOF (franc CFA) / `Africa/Lome` |
| **Frontend** | React 18 + Vite 5 |
| **Backend** | FastAPI + SQLAlchemy 2 + Pydantic 2 |
| **Base** | PostgreSQL 16 (staging/production), SQLite (local/tests) |

---

## Démarrage rapide

Prérequis : Python 3.11+, Node.js 20+, npm. PostgreSQL et Docker sont
facultatifs pour un premier lancement (SQLite suffit).

```bash
git clone https://github.com/sibirinestor/BizSense-AI.git
cd BizSense-AI

# Backend
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload          # http://127.0.0.1:8000

# Frontend (nouveau terminal, à la racine)
npm install
cp .env.example .env                    # si le fichier n'existe pas déjà
npm run dev                             # http://localhost:5173
```

Vérifications utiles :

```bash
curl http://127.0.0.1:8000/health        # liveness
curl http://127.0.0.1:8000/health/ready  # base + révision Alembic
```

La base SQLite locale (`backend/data/bizsense.db`) est créée et migrée
automatiquement en développement (`DB_AUTO_MIGRATE=true`).

### Configuration minimale sans fournisseur payant

Dans `backend/.env` :

```dotenv
APP_ENV=development
DEBUG=true
DATABASE_URL=sqlite:///./data/bizsense.db
EMAIL_PROVIDER=console
WHATSAPP_PROVIDER=simulated
FINANCIAL_ANALYSIS_PROVIDER=none
MESSAGE_UNDERSTANDING_PROVIDER=none
SALE_EXTRACTION_PROVIDER=simulated
TRANSCRIPTION_PROVIDER=none
AI_GATEWAY_ALLOWED_MODELS=
PHONE_VERIFICATION_EXPOSE_CODE=true
```

`AI_GATEWAY_ALLOWED_MODELS=` vide est un état sûr : aucun appel LLM n'est
autorisé. Les valeurs complètes sont décrites dans
[`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) et
`backend/.env.example`.

---

## Les deux modes de l'interface web

L'application marchande propose exactement deux modes, mémorisés par appareil :

| Mode | Route | Usage |
|---|---|---|
| **Classique** | tableau de bord, transactions, crédits, rapports… | Saisie et consultation détaillées |
| **Vocal** | `/assistant` | Conversation vocale, confirmation d'opérations, synthèse navigateur |

Le mode ne change que l'écran affiché : mêmes données, mêmes permissions,
même session. Le mode texte séparé a été retiré. La page **Assistant WhatsApp**
(`/whatsapp`) reste disponible en mode classique et utilise le même moteur
conversationnel que WhatsApp (`POST /api/assistant/text/turn`, canal
`web_text`).

Détails : [`docs/WEB_MODES.md`](docs/WEB_MODES.md).

---

## Architecture

```mermaid
flowchart LR
    U[Commerçant] -->|HTTPS| CF[Frontend statique\nReact + Vite]
    CF -->|/api/*| FN[Pages Function\nproxy + secret]
    FN -->|HTTPS| API[Render\nFastAPI]
    API -->|SQL| DB[(PostgreSQL\nmanagé)]
    API -->|webhook / envoi| META[Meta WhatsApp Cloud]
    API -->|HTTPS| AI[AI Gateway\nRodium / OpenAI]
    API -->|SMTP / Resend| MAIL[E-mail]
    API -->|HTTP interne| GW[Gateway Baileys\noptionnelle]
    GW -->|WhatsApp Web| WA[Numéro personnel]
    WKR[Worker notifications] --> DB
    SCH[Scheduler intelligence] --> DB
```

Le backend est la **seule autorité** pour l'authentification, l'autorisation,
la validation, les calculs financiers et les écritures. Les canaux
conversationnels (web classique, web vocal, WhatsApp Cloud, gateway Baileys)
convergent tous vers `process_inbound_message()`.

Points structurants :

- aucune opération financière sans **confirmation explicite** ;
- écritures sensibles **idempotentes** et **auditées** ;
- correction = nouvelle version tracée, annulation = transaction inverse ;
- `business_id` résolu côté serveur, jamais choisi par le client ;
- l'IA ne calcule pas les montants et n'écrit pas en base.

Architecture détaillée : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## Structure du dépôt

```text
src/                    Frontend React
  pages/                pages marchandes (Classique, Vocal, WhatsApp…)
  components/           composants partagés (dont components/voice/)
  lib/                  routeur, store, client API, helpers, TTS navigateur
  admin/                back-office /espace-pilotage
functions/              Cloudflare Pages Function (proxy /api/*)
backend/
  app/api/routes/       routes FastAPI
  app/schemas/          contrats Pydantic
  app/services/         logique métier et calculs financiers
  app/models/           modèles SQLAlchemy
  app/ai/               compréhension, extraction, classification
  app/messaging/        providers WhatsApp/Meta/Baileys/simulés
  app/tests/            suite pytest
  alembic/              migrations
  scripts/              migrate, seed, backup, création super admin
services/whatsapp-gateway/  gateway Baileys optionnelle (TypeScript)
docs/                   documentation technique et historique
e2e/                    parcours Playwright locaux
render.yaml             blueprint Render (API + workers)
wrangler.toml           configuration Cloudflare Pages
```

---

## Tests et vérifications

```bash
# Frontend (Node test runner)
npm test
npm run build

# Backend ciblé (recommandé pendant le développement)
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest -q app/tests/test_lot2_financial_corrections.py

# Backend complet (long ; SQLite isolé, providers simulés)
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest -q

# Concurrence PostgreSQL (si une base de test dédiée est disponible)
BIZ_TEST_USE_POSTGRES=1 \
BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://bizsense:bizsense@localhost:5432/bizsense_test \
.venv/bin/pytest -o addopts='' -q
```

- Un seul pytest à la fois sur un même fichier SQLite.
- Les tests n'appellent aucun service externe réel (providers simulés).
- `BIZ_TEST_DB_PATH` isole la base et évite les verrous entre exécutions.
- Les tests E2E Playwright sont manuels : `bash e2e/run.sh` (pile locale
  jetable, aucun service réel).

---

## Documentation

Le point d'entrée est [`docs/README.md`](docs/README.md). Les documents les
plus utiles au quotidien :

| Document | Contenu |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | architecture actuelle, flux, invariants |
| [`docs/DEVELOPER_GUIDE.md`](docs/DEVELOPER_GUIDE.md) | prise en main, commandes, conventions, extension |
| [`docs/WEB_MODES.md`](docs/WEB_MODES.md) | modes Classique et Vocal |
| [`docs/TTS.md`](docs/TTS.md) | synthèse navigateur et TTS serveur (ElevenLabs) |
| [`docs/BOT_ARCHITECTURE.md`](docs/BOT_ARCHITECTURE.md) | canaux conversationnels et états |
| [`docs/ENDPOINTS.md`](docs/ENDPOINTS.md) | routes et contrats API |
| [`docs/DATAMODEL.md`](docs/DATAMODEL.md) | tables et relations |
| [`docs/FINANCIAL_RULES.md`](docs/FINANCIAL_RULES.md) | règles financières |
| [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) | variables d'environnement |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | déploiement, rollback, checklist |

Les documents datés (audits, rapports de mission, plans) sont conservés comme
historique. En cas de contradiction, `ARCHITECTURE.md` et le code priment.

---

## Workflow Git

1. Se synchroniser : `git checkout dev && git pull origin dev`.
2. Créer une branche : `feature/…`, `fix/…` ou `docs/…`.
3. Développer, tester, documenter.
4. Commiter avec un message descriptif, pousser la branche.
5. Ouvrir une Pull Request vers `dev`.

Règles : pas de force push sur l'historique partagé, pas de secrets dans le
dépôt, pas de migration déjà appliquée modifiée, pas de test supprimé pour
faire passer la CI.

---

## Sécurité

- Ne jamais committer `.env`, un dump ou une base de données.
- Ne jamais afficher un secret dans une issue, un log ou une capture.
- En production, le backend refuse une configuration incomplète (secret faible,
  CORS vide, SMTP absent, WhatsApp incomplet).
- MFA obligatoire pour les administrateurs en production.
- Le proxy Cloudflare ajoute `PROXY_SHARED_SECRET` ; le backend refuse les
  appels directs sans ce secret.

---

## Déploiement

- **Frontend** : Cloudflare Pages en cible (build statique, proxy same-origin
  `/api/*`) ; le staging `dev` utilise aussi le site Render `bizsense-web`.
- **Backend** : Render (Docker), migrations exécutées par le service web avant
  bascule du trafic.
- **Workers** : notifications et scheduler d'intelligence sur Render.
- **Base** : PostgreSQL managé (Neon ou Render Postgres selon l'environnement).
- `dev` est la branche de staging ; `main` reste une promotion explicite.

Procédure complète : [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) et
[`docs/PRODUCTION_ARCHITECTURE.md`](docs/PRODUCTION_ARCHITECTURE.md).

---

## Limites connues

- CI GitHub Actions dépend de la facturation du compte ; la validation locale
  reste la référence tant que les jobs ne démarrent pas.
- WhatsApp Cloud n'a pas encore été validé avec un compte Meta de production ;
  la gateway Baileys dépend d'un numéro personnel.
- Les tests réels de facture photo/PDF, de voix ElevenLabs et de WER sur Mina
  et Éwé restent à faire.
- L'IA est désactivée par défaut ; sans provider configuré, l'assistant répond
  explicitement que l'analyse n'est pas disponible.
- Aucune licence n'est présente dans le dépôt : le projet ne doit pas être
  présenté comme open source sans vérification.

---

*Dernière mise à jour : décembre 2026.*
