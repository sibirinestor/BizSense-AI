# BizSense AI

**Assistant de gestion financière pour les petits commerces de détail.**

BizSense AI est une solution SaaS qui aide les propriétaires et gérants de petits commerces (alimentation, vêtements, cosmétiques, produits divers) à Lomé, au Togo, à suivre leurs ventes, dépenses, crédits clients, remboursements et mouvements de trésorerie, et à comprendre la situation financière de leur activité.

> **Proposition de valeur** : saisir, suivre et comprendre les opérations financières d'un commerce depuis une interface web, sans calcul manuel, avec un assistant intelligent pour l'interprétation et l'analyse.

| | |
|---|---|
| **Statut** | MVP en développement actif (branche `dev`) |
| **Type** | Application web SaaS (frontend React + backend FastAPI) |
| **Cible** | Petits commerces de détail à Lomé, Togo |
| **Devise** | XOF (franc CFA) |
| **Fuseau** | `Africa/Lome` |

---

## Sommaire

- [Présentation du projet](#présentation-du-projet)
- [Fonctionnalités](#fonctionnalités)
- [Architecture technique](#architecture-technique)
- [Stack technique](#stack-technique)
- [Structure du dépôt](#structure-du-dépôt)
- [Prérequis](#prérequis)
- [Installation locale](#installation-locale)
- [Variables d'environnement](#variables-denvironnement)
- [Documentation API](#documentation-api)
- [Base de données et migrations](#base-de-données-et-migrations)
- [Tests et qualité du code](#tests-et-qualité-du-code)
- [Workflow de collaboration Git](#workflow-de-collaboration-git)
- [Conventions de développement](#conventions-de-développement)
- [Sécurité](#sécurité)
- [Déploiement](#déploiement)
- [Contribution](#contribution)
- [Licence et contact](#licence-et-contact)

---

## Présentation du projet

### Contexte et problème

Les informations financières d'un petit commerce (ventes, dépenses, crédits clients, remboursements, mouvements de trésorerie) sont souvent dispersées entre cahiers, fichiers Excel, historiques Mobile Money et autres supports. Le commerçant a alors du mal à :

- connaître précisément ses recettes et ses dépenses ;
- comprendre les écarts entre le solde théorique et l'argent réellement disponible ;
- distinguer les mouvements en espèces et en Mobile Money ;
- suivre les dettes clients et les paiements fournisseurs ;
- comprendre la situation financière globale de son activité.

### Solution proposée

BizSense AI centralise la saisie, le suivi et la compréhension de ces opérations dans une application web, avec un backend responsable des calculs financiers et de la cohérence des données, et un assistant intelligent pour l'interprétation, l'extraction et l'explication (selon les capacités réellement implémentées).

### Objectifs du produit

- Offrir une saisie simple des opérations quotidiennes (ventes, dépenses, achats, paiements).
- Calculer les soldes et les écarts de manière fiable côté serveur.
- Suivre les créances clients et les remboursements.
- Produire des rapports financiers hebdomadaires et des analyses de clôture.
- Permettre l'interaction par assistant (web et WhatsApp) sans que l'IA ne devienne source de vérité des montants.

### Périmètre actuel du MVP

- Authentification par e-mail/mot de passe et par numéro WhatsApp + code OTP.
- Gestion des produits, catégories, ventes et transactions.
- Comptes financiers, déclarations de solde, clôtures quotidiennes.
- Créances clients et remboursements.
- Rapports hebdomadaires et analyses IA de clôture.
- Assistant conversationnel (web authentifié et WhatsApp) avec transcription vocale (selon configuration).
- Back-office d'administration (super admin, rôles, supervision).
- Mode démonstration avec données fictives (isolé, ne touche jamais la base réelle).

---

## Fonctionnalités

État réel : **disponible** = implémenté et testé ; **partielle** = implémenté avec limites ; **expérimentale** = présent mais non validé en production ; **prévue** = non implémenté.

| Fonctionnalité | Description | État |
|---|---|---|
| Authentification e-mail/mot de passe | Inscription, connexion, vérification e-mail, réinitialisation de mot de passe, changement d'e-mail | Disponible |
| Authentification par numéro WhatsApp + OTP | Code à 6 chiffres, haché HMAC-SHA256, expiration 10 min, 5 essais max, un seul code actif | Disponible |
| Vérification OTP unifiée (e-mail + WhatsApp) | `POST /api/auth/verification/*`, durable PostgreSQL, canaux explicites | Disponible |
| Produits et catégories | CRUD avec désactivation | Disponible |
| Ventes | Création, confirmation, annulation d'une vente en attente, lecture | Disponible |
| Transactions | Création (vente comptoir, dépense, achat de stock, paiement fournisseur, retrait, transfert interne), idempotence, correction tracée, annulation tracée | Disponible |
| Comptes financiers | Soldes théoriques recalculés, déclarations, clôtures quotidiennes | Disponible |
| Créances clients | Liste, remboursements partiels, reste dû et retards calculés par le backend | Disponible |
| Rapprochement | Solde déclaré vs solde attendu, écarts | Disponible |
| Rapports hebdomadaires | `GET /api/reports/weekly-summary` (soldes, ventes, dépenses, frais Mobile Money, créances, statut COMPLET/PARTIEL/INSUFFISANT) | Disponible |
| Analyses IA de clôture | Faits vérifiés, hypothèses, données manquantes, historique | Partielle (nécessite un provider configuré) |
| Assistant conversationnel (web) | `POST /api/simulate/whatsapp`, canal web authentifié | Disponible |
| Webhook WhatsApp (Meta) | Signature HMAC, déduplication, texte et audio | Expérimentale (pas de compte Meta réel testé) |
| Transcription vocale | Abstraction `none \| simulated \| rodium \| openai`, compatible `/audio/transcriptions` | Expérimentale (pas d'audio réel transcrit sans clé) |
| Liaison WhatsApp ↔ compte web | Code temporaire à usage unique (`POST /api/whatsapp/link-code`) | Disponible |
| Back-office d'administration | Super admin, rôles, MFA, supervision, analytics, support | Disponible |
| Fournisseurs et stock | Gestion fournisseurs, dettes fournisseurs, mouvements de stock | Disponible |
| Mode démonstration | Données fictives, isolé, bandeau permanent | Disponible |
| Multi-tenant (isolation par commerce) | Isolation des données par `business_id` | Disponible |

### Limites connues du MVP

- **SMTP externe** : le transport SMTP est validé localement ; aucun fournisseur externe (SPF/DKIM/délivrabilité) n'a encore été testé.
- **WhatsApp réel** : le code d'ingestion est présent et testé avec des transports simulés. Aucun test avec un compte Meta réel n'a été effectué (identifiants absents).
- **RodiumAI** : le contrat, l'analyse de clôture Web et la réponse conversationnelle existent ; aucun appel réel n'a été effectué sans clé. Sans provider, le chat répond explicitement que l'analyse IA n'est pas configurée.
- **Transcription** : client et erreurs testés avec un transport simulé ; Mina et Éwé ne sont pas validés.
- **PostgreSQL** : migrations et parcours API validés sur PostgreSQL 16 ; la suite automatisée tourne sur SQLite pour l'isolation.
- `GET /api/auth/me` ne renvoie pas encore le nom du commerce.
- Les langues locales, WhatsApp et les intégrations externes ne sont pas opérationnels sans configuration réelle.

---

## Architecture technique

### Composants

- **Frontend** : application React 18 + Vite 5, servie sur Cloudflare Pages. Appelle l'API via un proxy same-origin `/api/*` en production.
- **Backend** : API FastAPI (Python), servie sur Render (Docker, instance persistante). Responsable des calculs financiers et de la cohérence des données.
- **Base de données** : PostgreSQL 16 (production, Neon) / SQLite (développement et tests).
- **API** : REST, documentation OpenAPI (Swagger) disponible en développement sur `/docs`.
- **Authentification** : JWT (HS256) pour le dashboard ; OTP par WhatsApp/e-mail ; sessions administrateur avec MFA obligatoire en production.
- **Intelligence artificielle** : passerelle centralisée (`app/services/ai_gateway/`) avec liste blanche de modèles. Providers : RodiumAI (analyse, compréhension, transcription), OpenAI (optionnel). L'IA intervient dans la compréhension, l'extraction et l'explication ; les montants restent calculés et validés par le backend.
- **Services externes** : WhatsApp Cloud API (Meta), SMTP ou Resend (e-mail), RodiumAI, Cloudflare Pages (proxy), Neon (PostgreSQL).
- **Déploiement** : Cloudflare Pages (frontend) + Render (backend) + Neon (base de données).

### Diagramme d'architecture

```mermaid
flowchart LR
    U[Utilisateur / Navigateur] -->|HTTPS| CF[Cloudflare Pages\nFrontend React + Vite]
    CF -->|/api/* proxy| BE[Render\nBackend FastAPI]
    BE -->|SQL| DB[(Neon\nPostgreSQL 16)]
    BE -->|WhatsApp Cloud API| WA[Meta WhatsApp]
    BE -->|SMTP / Resend| EM[Service e-mail]
    BE -->|API HTTPS| AI[RodiumAI / OpenAI]
    BE -->|Health / Ready| HC[Monitoring]
```

### Séparation des responsabilités

- **Le backend** est responsable des calculs financiers, de la cohérence des données, de la validation des entrées et de l'audit. Aucun solde n'est calculé par le navigateur.
- **L'IA** intervient dans la compréhension des messages, l'extraction de ventes, la transcription vocale et l'analyse de clôture. Elle ne calcule jamais de montants et ne devient jamais source de vérité financière.
- **Les opérations sensibles** (transactions, corrections, annulations, paiements) respectent les mécanismes de validation, d'idempotence et de traçabilité (audit) présents dans le projet.

---

## Stack technique

| Technologie | Utilisation | Version / contrainte |
|---|---|---|
| React | Interface utilisateur | ^18.3.1 |
| Vite | Build et dev server frontend | ^5.4.11 |
| Node.js | Runtime frontend et tests | 20 (CI), 22 observé |
| Python | Runtime backend | 3.11+ (Docker), 3.12 (CI) |
| FastAPI | Framework API | 0.165.0 |
| Starlette | ASGI / middlewares | 1.10.0 |
| Uvicorn | Serveur ASGI | 0.34.0 |
| SQLAlchemy | ORM | 2.0.46 |
| Psycopg | Driver PostgreSQL | 3.2.13 |
| Pydantic | Validation / settings | 2.12.4 |
| Pydantic Settings | Configuration par env | 2.16.3 |
| Alembic | Migrations de base | 1.14.0 |
| PyJWT | Jetons JWT | 2.15.1 |
| bcrypt | Hachage de mots de passe | 4.3.0 |
| httpx | Client HTTP (tests simulés) | 0.28.1 |
| pytest | Tests backend | 9.2.0 |
| PostgreSQL | Base de données (prod) | 16 |
| SQLite | Base de données (dev/tests) | intégré |
| Docker | Conteneurisation backend | Compose v2 |
| Playwright | Tests E2E navigateur (Chromium) | ^1.65.1 |
| Cloudflare Pages | Hébergement frontend | — |
| Render | Hébergement backend | Docker, branche `dev` |
| Neon | PostgreSQL managé | — |

---

## Structure du dépôt

```
BizSense-AI/
├── src/                    # Frontend React (pages, composants, lib, admin)
│   ├── pages/              # Pages principales (Overview, Transactions, Credits, ...)
│   ├── components/         # Composants réutilisables
│   ├── lib/                # Client API, store, adaptateurs, formatage
│   ├── admin/              # Back-office d'administration
│   └── data/               # Données de démonstration
├── functions/              # Cloudflare Pages Functions (proxy /api/*)
├── backend/
│   ├── app/
│   │   ├── api/routes/     # Routes FastAPI (auth, transactions, sales, ...)
│   │   ├── core/           # Config, sécurité, rate limiting
│   │   ├── models/         # Modèles SQLAlchemy
│   │   ├── schemas/        # Schémas Pydantic
│   │   ├── services/       # Logique métier et services
│   │   ├── db/             # Session et initialisation DB
│   │   └── tests/          # Tests backend (pytest)
│   ├── alembic/            # Migrations Alembic (30 révisions)
│   ├── scripts/            # Scripts utilitaires (migrate, seed, backup, ...)
│   ├── data/               # Base SQLite locale (bizsense.db), non versionnée
│   ├── Dockerfile
│   ├── requirements.txt
│   └── .env.example
├── docs/                   # Documentation technique et opérationnelle
├── e2e/                    # Tests end-to-end (Playwright)
├── .github/workflows/      # CI (backend, frontend, Docker) et backup
├── docker-compose.yml      # PostgreSQL 16 + backend
├── render.yaml             # Blueprint Render (backend)
├── wrangler.toml           # Configuration Cloudflare Pages
├── vite.config.js          # Configuration Vite
├── .env.example            # Variables frontend
└── README.md
```

---

## Prérequis

- **Python** 3.11 ou supérieur (3.12 en CI, 3.14 observé localement).
- **Node.js** 20 ou supérieur (20 en CI, 22 observé localement).
- **npm** (fourni avec Node.js).
- **PostgreSQL 16** (pour la validation proche de la production ; SQLite suffit pour le développement et les tests).
- **Docker** et Docker Compose (facultatif, pour `docker compose`).
- **Git** pour le workflow de collaboration.

---

## Installation locale

### Méthode recommandée : sans Docker (SQLite)

#### 1. Cloner le dépôt

```bash
git clone https://github.com/sibirinestor/BizSense-AI.git
cd BizSense-AI
```

#### 2. Installer les dépendances backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
```

#### 3. Préparer les variables d'environnement backend

```bash
cp .env.example .env
```

Éditez `backend/.env` selon vos besoins. Pour un démarrage minimal sans fournisseur payant, utilisez la configuration minimale ci-dessous.

#### 4. Lancer le backend

```bash
uvicorn app.main:app --reload
```

- API : `http://127.0.0.1:8000`
- Documentation OpenAPI : `http://127.0.0.1:8000/docs`
- Santé : `GET http://127.0.0.1:8000/health`
- Readiness : `GET http://127.0.0.1:8000/health/ready`

La base SQLite est créée automatiquement (`sqlite:///./data/bizsense.db`) et les migrations sont appliquées au démarrage (`DB_AUTO_MIGRATE=true` par défaut).

#### 5. Installer les dépendances frontend

À la racine du projet :

```bash
npm install
cp .env.example .env
```

#### 6. Lancer le frontend

```bash
npm run dev
```

Le frontend écoute `http://localhost:5173` (ou `http://127.0.0.1:5173`). Les origines `http://localhost:5173` et `http://127.0.0.1:5173` sont déjà autorisées par le backend (CORS).

Si `VITE_API_BASE_URL` est absent, le client utilise `http://127.0.0.1:8000` (valeur de développement).

#### 7. Vérifier que l'application fonctionne

1. Ouvrez `http://localhost:5173` dans votre navigateur.
2. Vérifiez que le backend répond : `curl http://127.0.0.1:8000/health`.
3. Vérifiez la readiness : `curl http://127.0.0.1:8000/health/ready`.

### Créer le premier super administrateur (back-office)

Le back-office (`/espace-pilotage`) exige un compte `SUPER_ADMIN`. La création se fait **exclusivement côté serveur**, jamais via l'API publique.

```bash
cd backend
python -m scripts.create_super_admin
```

- **Répertoire d'exécution** : `backend/` (le script charge l'environnement et la session DB depuis ce répertoire).
- **Variables nécessaires** : `DATABASE_URL` (et, en production, `APP_ENV=production` avec une configuration complète). Aucune clé IA n'est requise.
- **Déroulement** : la commande demande successivement l'adresse e-mail, le nom affiché et le mot de passe (saisi deux fois via `getpass`, jamais en argument de commande ni dans l'historique shell).
- **Précautions de sécurité** :
  - Le mot de passe doit contenir au moins 12 caractères et n'être ni `admin123`, `password`, `bizsense` ni `123456789012`.
  - La commande refuse de créer un second `SUPER_ADMIN` actif : un seul compte administrateur principal par base.
  - Le mot de passe n'est jamais affiché ni journalisé.
  - Ne jamais partager le compte super admin ni le stocker en clair.
- **Vérification** : un message `SUPER_ADMIN créé : <email>` s'affiche. Connectez-vous ensuite sur `/espace-pilotage/login` (base configurable par `VITE_ADMIN_BASE_PATH`) avec cette adresse et ce mot de passe. En cas d'échec, le message `Échec : ...` indique la cause (e-mail déjà utilisé, mot de passe trop court, etc.).

### Données de démonstration (script de seed)

Le script `backend/scripts/seed_demo_business.py` crée un commerce fictif « Boutique Démo Lomé » avec un scénario complet, en passant par les services métier réels (moteur financier déterministe, idempotence, audit). Aucun `INSERT` direct.

```bash
cd backend
python scripts/seed_demo_business.py --reset
```

- **Emplacement réel** : `backend/scripts/seed_demo_business.py` (à exécuter depuis `backend/`).
- **Arguments** :
  - `--reset` : supprime le commerce de démonstration existant (« Boutique Démo Lomé » lié à l'utilisateur démo) avant de le recréer. Sans cet argument, le script réutilise le commerce existant et ne rejoue pas les écritures initiales déjà présentes.
  - `--database-url URL` : surcharge la variable `DATABASE_URL` (par défaut celle de l'environnement).
- **Données créées** : un utilisateur vérifié `demo@bizsense.example` (mot de passe publié dans le dépôt, uniquement pour la démo), un commerce « Boutique Démo Lomé » (Lomé, XOF, `Africa/Lome`), un compte de caisse avec un apport initial de 50 000 FCFA, une vente comptant 15 000 FCFA, une dépense 3 000 FCFA, une vente à crédit 5 000 FCFA (créance client), un remboursement partiel 2 000 FCFA et un retrait personnel 10 000 FCFA.
- **Résultat attendu** : trésorerie 54 000 FCFA, chiffre d'affaires total 20 000 FCFA, charges 3 000 FCFA, créances restantes 3 000 FCFA. Aucun bénéfice net n'est annoncé (achats/stock/charges incomplets).
- **Effet de `--reset`** : suppression du commerce de démonstration existant et de ses données liées, puis recréation complète du scénario. Les autres commerces de la base ne sont pas touchés.
- **Précautions** :
  - Le script refuse de s'exécuter si `APP_ENV` vaut `prod` ou `production`.
  - Il crée un compte avec un mot de passe connu publié dans le dépôt : **ne jamais l'exécuter sur une base de production ou partagée**, même sans `--reset`.
  - Réservé aux bases locales ou de démonstration dédiées (`APP_ENV=development`).
  - Ne jamais pointer `DATABASE_URL` vers une base contenant des données réelles.
  - Les montants affichés à la fin sont calculés par l'application elle-même (services métier), pas saisis manuellement.

### Méthode alternative : avec Docker (PostgreSQL 16)

```bash
docker compose up --build
```

Cette commande démarre PostgreSQL 16 et le backend. Les variables de développement sûres sont définies dans `docker-compose.yml` (pas besoin de fichier `.env`). Si `backend/.env` existe, Pydantic le charge et les valeurs du compose restent prioritaires.

- PostgreSQL : `127.0.0.1:5432` (identifiants de développement `bizsense/bizsense`).
- Backend : `127.0.0.1:8000` (`/health`, `/health/ready`).
- Au démarrage, le backend applique `alembic upgrade head`.

### Configuration minimale sans fournisseur payant

Pour développer sans aucun service externe payant :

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

`AI_GATEWAY_ALLOWED_MODELS` vide est un état **sûr** : aucun appel IA n'est autorisé.

---

## Variables d'environnement

### Frontend (racine du projet)

Fichier d'exemple : `.env.example` (racine). Copiez-le vers `.env`.

| Variable | Obligatoire | Description |
|---|---|---|
| `VITE_API_BASE_URL` | Non | Base de l'API. Vide en production (proxy same-origin `/api/*`). En développement, laisser vide (proxy Vite) ou pointer le backend local. |
| `VITE_ADMIN_BASE_PATH` | Non | Base du back-office (défaut : `/espace-pilotage`). |
| `VITE_WHATSAPP_NUMBER` | Non | Numéro WhatsApp Business officiel du bot (format international sans `+`). |
| `VITE_SUPPORT_PHONE` | Non | Numéro d'assistance humaine (distinct du bot). Laisser vide tant que non confirmé. |
| `VITE_CONTACT_EMAIL` | Non | Adresse e-mail publique de contact. Laisser vide tant que non confirmée. |

### Backend (`backend/`)

Fichier d'exemple : `backend/.env.example`. Copiez-le vers `backend/.env`.

```bash
cp backend/.env.example backend/.env
```

Les principales variables :

| Variable | Obligatoire | Description |
|---|---|---|
| `APP_ENV` | Oui | `development`, `staging` ou `production`. |
| `DEBUG` | Non | `true` en développement, `false` en production. |
| `DATABASE_URL` | Oui | `sqlite:///./data/bizsense.db` (dev) ou `postgresql+psycopg://...` (prod, TLS obligatoire). |
| `DB_AUTO_MIGRATE` | Non | `true` en dev, `false` en prod (migrations via `scripts/migrate`). |
| `AUTH_SECRET_KEY` | Obligatoire en production | Secret JWT (≥ 32 caractères). Vide en dev (valeur éphémère générée). |
| `CORS_ORIGINS` | Obligatoire en production | Origines autorisées, séparées par des virgules. `*` refusé. |
| `EMAIL_PROVIDER` | Oui | `console` (dev), `smtp` ou `resend` (prod). |
| `WHATSAPP_PROVIDER` | Oui | `simulated` (dev), `cloud` ou `meta` (prod). |
| `FINANCIAL_ANALYSIS_PROVIDER` | Non | `none` (défaut) ou `rodium`. |
| `TRANSCRIPTION_PROVIDER` | Non | `none`, `simulated`, `rodium`, `openai` ou `groq`. |
| `TRANSCRIPTION_FALLBACK_PROVIDERS` | Non | Secours STT opt-in, ordonné (`rodium`, `openai`, `groq`). Vide = aucun fallback. |
| `SALE_EXTRACTION_PROVIDER` | Non | `simulated` (défaut), `rodium`, `openai` ou `none`. |
| `MESSAGE_UNDERSTANDING_PROVIDER` | Non | `none` (défaut) ou `rodium`. |
| `AI_GATEWAY_ALLOWED_MODELS` | Non | Liste blanche de modèles (`provider:model`). Vide = aucun appel IA autorisé. |
| `OTP_HASH_SECRET` | Obligatoire en production | Secret HMAC dédié aux OTP (≥ 32 car., distinct de `AUTH_SECRET_KEY`). |
| `PROXY_SHARED_SECRET` | Obligatoire en production | Secret partagé avec Cloudflare Pages (≥ 32 car.). |
| `FRONTEND_APP_URL` | Oui | URL publique du frontend (pour les liens de vérification/réinitialisation). |
| `PRIVACY_CONTACT_EMAIL` | Obligatoire en production | E-mail de contact affiché sur `/privacy` (exigé par Meta). |

La liste complète et détaillée de toutes les variables est dans [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md).

### Règles de sécurité pour les variables

- Ne jamais committer un fichier `.env` réel.
- `backend/.env.example` ne contient que des placeholders.
- Ne jamais exposer de clés, tokens, mots de passe ou identifiants dans le code, les commits ou les issues.
- Après toute exposition accidentelle d'une clé (WhatsApp, Rodium, OpenAI, SMTP), révoquez-la puis générez-en une nouvelle.

---

## Documentation API

- **Adresse locale** : `http://127.0.0.1:8000`
- **Documentation Swagger/OpenAPI** : `http://127.0.0.1:8000/docs` (disponible en développement et staging ; masquée en production).
- **Santé** : `GET /health` (liveness, ne dépend d'aucune dépendance externe).
- **Readiness** : `GET /health/ready` (vérifie la base de données et la révision Alembic).

### Principales catégories de routes

| Préfixe | Description |
|---|---|
| `/api/auth/*` | Authentification, vérification, réinitialisation de mot de passe |
| `/api/auth/verification/*` | Vérification OTP unifiée (e-mail + WhatsApp) |
| `/api/products`, `/api/categories` | Gestion des produits et catégories |
| `/api/sales` | Gestion des ventes |
| `/api/transactions` | Transactions financières (création, correction, annulation) |
| `/api/financial-accounts` | Comptes financiers et soldes |
| `/api/receivables` | Créances clients |
| `/api/reconciliations` | Rapprochements |
| `/api/reports/*` | Rapports hebdomadaires |
| `/api/ai/*` | Analyses IA et historique |
| `/api/conversations`, `/api/simulate/*` | Assistant conversationnel |
| `/webhooks/whatsapp` | Webhook Meta WhatsApp |
| `/api/whatsapp/*` | Statut et liaison WhatsApp |
| `/api/admin/*` | Back-office d'administration |
| `/api/onboarding/*` | Parcours d'inscription |
| `/privacy` | Page de politique de confidentialité |

### Authentification

- **Dashboard** : jeton JWT (HS256) dans l'en-tête `Authorization: Bearer <token>`.
- **Admin** : jeton JWT avec MFA obligatoire en production.
- **API proxy (production)** : la Function Cloudflare Pages ajoute un en-tête `X-BizSense-Proxy-Secret` ; le backend refuse tout appel direct sans ce secret.

La liste complète des routes et contrats est dans [`docs/ENDPOINTS.md`](docs/ENDPOINTS.md).

---

## Base de données et migrations

### Système de gestion

- **Production** : PostgreSQL 16 (Neon, managé).
- **Développement** : SQLite (`sqlite:///./data/bizsense.db`).
- **Tests** : SQLite isolé (`BIZ_TEST_DB_PATH`) ou PostgreSQL (`BIZSENSE_TEST_POSTGRES_URL`).

### Rôle des migrations

Les migrations Alembic gèrent l'évolution du schéma de la base de données. Elles sont additives : ne jamais modifier une migration déjà appliquée.

### Commandes Alembic

```bash
cd backend
alembic heads                    # doit afficher une seule tête
alembic upgrade head             # applique toutes les migrations
alembic revision --autogenerate -m "description"  # crée une nouvelle migration
```

### Vérifier l'état des migrations (sans rien écrire)

```bash
cd backend
python -m scripts.migrate --check
```

- N'applique aucune migration : affiche la révision courante, la tête du code et l'écart.
- Renvoie `0` si la base est à jour, `1` si elle est en retard (à compléter par `python -m scripts.migrate`).
- Utile avant un déploiement ou pour diagnostiquer un `503` sur `/health/ready`.

### Préparer une base locale

- **SQLite** : automatique au démarrage (`DB_AUTO_MIGRATE=true`).
- **PostgreSQL local** : `docker compose up --build` (PostgreSQL 16 + backend).
- **Migration manuelle** : `python -m scripts.migrate` (utilisé en production par le `preDeployCommand` de Render).

### Précautions

- Ne jamais exécuter de migration sur la base de production sans `python -m scripts.migrate` et validation humaine.
- Ne jamais pointer `BIZSENSE_TEST_POSTGRES_URL` vers une base contenant des données réelles (les tests créent et suppriment des schémas).
- Vérifier la compatibilité SQLite (tests) et PostgreSQL (CI).
- `alembic heads` doit afficher une seule ligne ; sinon, corriger la chaîne avant tout upgrade.
- Un downgrade reste une décision manuelle, prise après sauvegarde.

Détails dans [`docs/POSTGRESQL.md`](docs/POSTGRESQL.md).

---

## Tests et qualité du code

### Tests backend

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest
```

- `BIZ_TEST_DB_PATH` isole la base de test et évite les verrous entre exécutions.
- Un seul pytest à la fois sur un même fichier SQLite.
- Providers simulés (pas d'appel réseau réel).
- Concurrence PostgreSQL :

```bash
export BIZ_TEST_USE_POSTGRES=1
export BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://bizsense:bizsense@localhost:5432/bizsense_test
.venv/bin/pytest -o addopts='' -q
```

### Tests frontend

```bash
npm test          # node --test (src/lib/__tests__ et src/admin/__tests__)
```

### Tests end-to-end (Playwright)

Parcours navigateur réels sur une pile locale isolée (API FastAPI + Vite + Chromium). Aucune donnée réelle, aucun service externe.

- **Prérequis** :
  - Node.js 20+ et dépendances frontend installées (`npm install`).
  - Playwright et Chromium : `npx playwright install chromium` (la dépendance `playwright` est déjà dans `devDependencies`).
  - Python 3.11+ avec l'environnement backend (`.venv`) et les dépendances installées.
  - Le binaire Python est configurable via la variable `PYTHON` (défaut `/home/nestor/.venv-nexa/bin/python`).
- **Configuration des URL** : le script démarre lui-même l'API sur `127.0.0.1:8011` et Vite sur `127.0.0.1:5180`. Les ports et la base sont surchargeables :
  - `E2E_API_PORT` (défaut 8011), `E2E_WEB_PORT` (défaut 5180), `E2E_DB_PATH` (défaut `/dev/shm/e2e_biz.db`).
  - Le frontend pointe vers l'API via `VITE_API_BASE_URL` (défini automatiquement par le script).
- **Commande exacte** :

```bash
bash e2e/run.sh
```

ou, avec un Python précis :

```bash
PYTHON=backend/.venv/bin/python bash e2e/run.sh
```

- **Ce que fait le script** : prépare une base SQLite jetable (`e2e/prepare-fixture.sh` : migrations Alembic puis `seed_demo_business.py` + compte super admin pilote), démarre l'API et Vite, attend leur disponibilité, exécute `e2e/pilot-e2e.mjs` (Playwright/Chromium), puis nettoie les processus.
- **Résultats attendus** : `12/12 parcours réussis` (M1–M8 commerçant, A1–A4 administration) et code de sortie `0`. Des captures d'écran sont générées dans `e2e/artifacts/`.
- **Limites** :
  - Le script suppose un environnement Linux (utilise `ss`, `/dev/shm`).
  - Les parcours E2E ne sont pas intégrés à la CI par défaut (exécution manuelle locale).
  - Ne pas lancer contre une base ou un service de production : la base est jetable et les comptes sont des fixtures.
  - Les chemins par défaut pointent vers un Python local (`/home/nestor/.venv-nexa/bin/python`) ; surcharger `PYTHON` selon votre installation.

### Build de production

```bash
npm run build     # build Vite -> dist
```

### Vérifications de qualité (CI)

Le workflow CI (`.github/workflows/ci.yml`) exécute :

- **Backend** : migration PostgreSQL vers head, vérification du schéma, audit des dépendances Python (`pip-audit`), tests (SQLite + PostgreSQL), tests de concurrence.
- **Frontend** : audit npm (`npm audit --omit=dev`), tests (`npm test`), build (`npm run build`).
- **Docker** : validation du compose et build de l'image backend.

### Commandes de test ciblées

```bash
cd backend
.venv/bin/pytest -o addopts='' -q app/tests/test_ai_gateway.py
.venv/bin/pytest -o addopts='' -q app/tests/test_migrations_chain.py
.venv/bin/pytest -o addopts='' -q app/tests/test_pagination_lists.py
```

---

## Workflow de collaboration Git

### Branches

| Branche | Rôle |
|---|---|
| `dev` | Branche de développement de référence (déploiement Render). |
| `feature/nom-fonctionnalite` | Nouvelle fonctionnalité. |
| `fix/nom-correction` | Correction de bug. |
| `docs/nom-documentation` | Documentation. |

### Procédure

1. **Synchroniser** sa branche locale avec `dev` :
   ```bash
   git checkout dev
   git pull origin dev
   ```
2. **Créer** une branche de travail :
   ```bash
   git checkout -b feature/nom-fonctionnalite
   ```
3. **Développer et tester** localement (backend + frontend).
4. **Faire des commits clairs** avec des messages descriptifs.
5. **Pousser** sa branche :
   ```bash
   git push origin feature/nom-fonctionnalite
   ```
6. **Ouvrir une Pull Request** vers `dev`.
7. **Attendre** les vérifications CI et la revue avant fusion.

### Règles

- Ne jamais pousser directement sur `dev` sans revue.
- Ne jamais modifier l'historique des commits partagés (pas de `--force`).
- Ne jamais committer de secrets, de dumps ou de bases de test.
- Un test qui échoue se corrige ou se documente ; il ne se supprime pas.

---

## Conventions de développement

### Organisation du code

- **Backend** : séparation en routes (`api/routes/`), modèles (`models/`), schémas (`schemas/`), services (`services/`). La logique métier est dans les services, pas dans les routes.
- **Frontend** : pages (`pages/`), composants (`components/`), logique (`lib/`), back-office (`admin/`).
- **Migrations** : une révision par changement de schéma, additives uniquement.

### Nommage

- Français pour le métier (montants en XOF, dates en UTC).
- `business_id` résolu côté serveur, jamais fourni par le client.
- Variables d'environnement en `UPPER_SNAKE_CASE`.

### Gestion des erreurs

- `extra="forbid"` sur les entrées sensibles (Pydantic).
- Réponses d'erreur standardisées avec `detail`.
- Pas de fuite d'information interne dans les messages d'erreur en production.

### Validation des entrées

- Validation par Pydantic (schémas) avant traitement.
- Contraintes de taille sur les corps HTTP (`MAX_REQUEST_BODY_BYTES`).
- Rate limiting sur les endpoints sensibles (connexion, OTP, webhook).

### Séparation des responsabilités

- Le backend calcule tous les soldes et montants.
- L'IA n'est jamais source de vérité financière.
- Les opérations financières sont idempotentes et auditées.

### Écriture des tests

- Providers simulés (pas d'appel réseau réel dans les tests).
- Isolation par base de données dédiée (`BIZ_TEST_DB_PATH`).
- Un test qui échoue se corrige ou se documente.

### Documentation des nouvelles fonctionnalités

- Mettre à jour `docs/ENDPOINTS.md` pour les nouvelles routes.
- Mettre à jour `docs/DATAMODEL.md` pour les changements de schéma.
- Documenter les nouvelles variables d'environnement dans `backend/.env.example` et `docs/ENVIRONMENT_VARIABLES.md`.

---

## Sécurité

- **Ne jamais committer** un fichier `.env` réel.
- **Ne jamais publier** de secrets, tokens, mots de passe ou identifiants.
- **Ne pas contourner** l'authentification ou les mécanismes de validation.
- **Ne pas exposer** de données personnelles (logs sanitisés).
- **Ne pas modifier** directement la base de production.
- **Ne pas effectuer** de déploiement sans autorisation.
- **Respecter** les mécanismes de validation des opérations financières (idempotence, audit, traçabilité).
- **Ne jamais utiliser** l'IA comme source de vérité pour les montants financiers.
- **En production**, le backend refuse une configuration incomplète (secret faible, CORS vide, SMTP absent, WhatsApp incomplet).
- **MFA obligatoire** pour les administrateurs en production.
- **Proxy Cloudflare** : le backend refuse tout appel direct en production sans `PROXY_SHARED_SECRET`.

---

## Déploiement

### Architecture de production

- **Frontend** : Cloudflare Pages (`https://bizsense-ai.pages.dev`).
- **Backend** : Render (Docker, instance persistante, plan `starter`, région Francfort).
- **Base de données** : Neon (PostgreSQL managé).
- **Branche de déploiement** : `dev`.

### Développement local vs production

| Aspect | Développement | Production |
|---|---|---|
| Frontend | Vite dev server (`localhost:5173`) | Cloudflare Pages (build statique) |
| Backend | Uvicorn local (`localhost:8000`) | Render (Docker) |
| Base de données | SQLite / PostgreSQL local | Neon PostgreSQL |
| E-mail | Console (logs) | SMTP ou Resend |
| WhatsApp | Simulé | Cloud API (Meta) |
| IA | Désactivée par défaut | Rodium (si configuré) |
| Migrations | Au démarrage (`DB_AUTO_MIGRATE=true`) | Avant déploiement (`scripts/migrate`) |

### Procédure de déploiement (résumé)

1. Créer la base Neon et appliquer les migrations (`python -m scripts.migrate`).
2. Déployer le backend sur Render (`preDeployCommand` vérifie et applique les migrations).
3. Vérifier `/health/ready`.
4. Renseigner `API_ORIGIN` sur Cloudflare Pages et redéployer le frontend.
5. Renseigner les secrets SMTP et WhatsApp si ces canaux sont utilisés.

Détails dans [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md), [`docs/PRODUCTION_ARCHITECTURE.md`](docs/PRODUCTION_ARCHITECTURE.md) et [`docs/CLOUDFLARE_PAGES.md`](docs/CLOUDFLARE_PAGES.md).

### Secrets

`backend/.env` n'est jamais versionné. `backend/.env.example` ne contient que des placeholders. Voir [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) pour la liste complète.

---

## Contribution

Pour contribuer au projet :

1. Lisez ce README et [`docs/DEVELOPER_SETUP.md`](docs/DEVELOPER_SETUP.md).
2. Installez l'environnement local (voir [Installation locale](#installation-locale)).
3. Créez une branche selon le workflow décrit ci-dessus.
4. Développez, testez et documentez vos changements.
5. Ouvrez une Pull Request vers `dev`.

### Informations manquantes

- Les noms, postes et coordonnées de l'équipe ne sont pas documentés dans le dépôt. Utilisez les canaux de communication de l'équipe pour les contacter.
- Aucune licence n'est présente dans le dépôt. Le statut légal du projet n'est pas défini.

---

## Licence et contact

Aucune licence n'est présente dans le dépôt au moment de la rédaction de ce document. Le projet ne doit pas être présenté comme open source sans licence vérifiée.

- **E-mail de contact/support** : non défini dans le dépôt (voir `VITE_CONTACT_EMAIL` et `PRIVACY_CONTACT_EMAIL`).
- **Numéro d'assistance** : non défini dans le dépôt (voir `VITE_SUPPORT_PHONE` et `SUPPORT_PHONE`).

---

## Références utiles

| Document | Contenu |
|---|---|
| [`docs/DEVELOPER_SETUP.md`](docs/DEVELOPER_SETUP.md) | Guide développeur détaillé |
| [`docs/ENDPOINTS.md`](docs/ENDPOINTS.md) | Routes et contrats API |
| [`docs/DATAMODEL.md`](docs/DATAMODEL.md) | Tables, relations et invariants financiers |
| [`docs/FINANCIAL_RULES.md`](docs/FINANCIAL_RULES.md) | Règles financières documentées |
| [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) | Toutes les variables, obligatoires ou non |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Docker, mise à jour, rollback, checklist production |
| [`docs/PRODUCTION_ARCHITECTURE.md`](docs/PRODUCTION_ARCHITECTURE.md) | Architecture de référence et variantes |
| [`docs/POSTGRESQL.md`](docs/POSTGRESQL.md) | PostgreSQL 16, pool, Alembic, migration |
| [`docs/BACKUP_AND_RESTORE.md`](docs/BACKUP_AND_RESTORE.md) | Sauvegarde, restauration, RPO/RTO |
| [`docs/CLOUDFLARE_PAGES.md`](docs/CLOUDFLARE_PAGES.md) | Pages, proxy `/api`, en-têtes, cache |
| [`docs/WHATSAPP_SETUP.md`](docs/WHATSAPP_SETUP.md) | Configuration Meta WhatsApp pas à pas |
| [`docs/DEMO_SCENARIO.md`](docs/DEMO_SCENARIO.md) | Scénario de démonstration et montants attendus |

---

*Dernière mise à jour : décembre 2026. Ce document est maintenu par l'équipe de développement.*