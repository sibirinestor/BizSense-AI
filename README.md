# BizSense AI

**Assistant commercial, financier et comptable pour petits commerçants — web & WhatsApp.**

BizSense AI aide un commerçant à enregistrer et suivre ses ventes, dépenses,
achats de stock, crédits clients, dettes fournisseurs et mouvements de
trésorerie. Le **backend est la seule source de vérité** : il calcule tous les
montants officiels et contrôle toutes les écritures. L’IA comprend le langage
naturel et propose des opérations, mais **n’écrit jamais sans aperçu et
confirmation explicite**, et n’invente jamais un montant, un client, un produit,
un compte ou une date.

| | |
|---|---|
| **Statut** | Release Candidate en validation (`dev` / `preprod` = staging) |
| **Cible** | Commerçants de détail au Togo (tous types de commerce) |
| **Devise / fuseau** | XOF (franc CFA) / `Africa/Lome` |
| **Frontend** | React 18 + Vite 5 (routage hash, mobile-first) |
| **Backend** | FastAPI + SQLAlchemy 2 + Pydantic 2 |
| **Base** | PostgreSQL 16 (staging/production), SQLite (local/tests) |
| **Canaux** | Web classique, assistant vocal web, WhatsApp (Cloud / Baileys) |

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Démarrage rapide](#démarrage-rapide)
- [Configuration](#configuration)
- [Modes de l’interface](#modes-de-linterface)
- [Architecture](#architecture)
- [Structure du dépôt](#structure-du-dépôt)
- [Tests et vérifications](#tests-et-vérifications)
- [Branches et workflow Git](#branches-et-workflow-git)
- [Déploiement](#déploiement)
- [Sécurité](#sécurité)
- [Limites connues](#limites-connues)
- [Documentation](#documentation)

---

## Fonctionnalités

- **Opérations confirmées** : ventes (cash, mobile money, crédit), dépenses,
  remboursements, transferts, retraits/apports — toujours via aperçu puis
  confirmation explicite, avec idempotence et audit.
- **Stock tracé** : achats, ventes avec déduction, mouvements tracés
  (perte, casse, réception, comptage) verrouillés côté serveur.
- **Conditionnements explicites** (optionnel, par produit) : unité d’achat,
  unité de vente et facteur de conversion (ex. 1 carton = 12 bouteilles).
  Conversion appliquée seulement quand le trio est entièrement défini ;
  sinon, comportement historique inchangé.
- **Import documentaire (dashboard)** : page **Documents** — aperçu CSV/TSV/XLSX
  sans écriture, édition humaine des lignes, puis import confirmé des produits
  (doublons jamais fusionnés silencieusement). La quantité lue dans le fichier
  n’est jamais écrite directement.
- **Crédits clients & dettes fournisseurs** : créances avec échéances,
  remboursements idempotents ; dettes fournisseurs et paiements exposés en API
  (`/api/suppliers`, `/api/supplier-debts`) avec reste dû et retard calculés
  côté serveur.
- **Mémoire métier v1 (consentie)** : « Retiens que mon moyen de paiement
  par défaut est… », « Retiens que {client} paie toujours en… », « Oublie… » —
  faits énumérés, TTL 180 jours, effacement à l’oubli. Préremplit seulement un
  moyen de paiement manquant dans l’aperçu ; jamais un montant.
- **Garde adversariale** : les clauses qui ordonnent de contourner les règles
  ou la confirmation sont retirées avant extraction ; une instruction injectée
  ne devient ni une écriture ni une opération confirmable.
- **Navigation conversationnelle** : « Ouvre mon stock », « Donne-moi le lien
  de mon dashboard », « Comment importer un fichier ? » répondent par des liens
  profonds déterministes, sans consultation ni écriture.
- **Rapports** : résumés hebdomadaires backend (source de vérité), bilan
  jour/semaine/mois côté assistant, qualité de clôture et écarts de caisse.

## Démarrage rapide

Prérequis : Python 3.11+, Node.js 20+, npm. PostgreSQL et Docker sont
facultatifs pour un premier lancement (SQLite suffit).

```bash
git clone https://github.com/sibirinestor/BizSense-AI.git
cd BizSense-AI

# Backend
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload          # http://127.0.0.1:8000

# Frontend (nouveau terminal, à la racine)
npm install
npm run dev                            # http://localhost:5173
```

Vérifications utiles :

```bash
curl http://127.0.0.1:8000/health        # liveness
curl http://127.0.0.1:8000/health/ready  # base + providers + révision
```

En développement, la base SQLite locale (`backend/data/bizsense.db`) est créée
et migrée automatiquement (`DB_AUTO_MIGRATE=true`).

## Configuration

Configuration minimale **sans fournisseur payant** — dans `backend/.env` :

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

`AI_GATEWAY_ALLOWED_MODELS=` vide est un état sûr : aucun appel LLM n’est
autorisé. Réponses simulées et déterministes : aucun test n’appelle de service
externe réel. Voir [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md)
et `backend/.env.example` pour l’ensemble des variables.

Côté frontend, la racine contient `.env.example` (`VITE_API_BASE_URL` /
`VITE_API_URL` pour pointer vers un backend distant ; vide = même origine via
le proxy Cloudflare).

## Modes de l’interface

L’application marchande propose deux modes, mémorisés par appareil :

| Mode | Accès | Usage |
|---|---|---|
| **Classique** | tableau de bord (`#/`) | Saisie et consultation détaillées |
| **Vocal** | `#/assistant` | Conversation vocale, confirmation d’opérations |

Le mode ne change que l’écran affiché : mêmes données, mêmes permissions,
même session. La page **Assistant WhatsApp** (`#/whatsapp`) utilise le même
moteur conversationnel que WhatsApp (`POST /api/assistant/text/turn`, canal
`web_text`). Pages classiques : `#/transactions`, `#/credits`,
`#/rapprochement`, `#/analyses`, `#/rapports`, `#/catalogue`, `#/documents`,
`#/parametres`. Détails : [`docs/WEB_MODES.md`](docs/WEB_MODES.md).

## Architecture

```mermaid
flowchart LR
    U[Commerçant] -->|HTTPS| CF[Frontend statique<br/>React + Vite]
    CF -->|/api/*| FN[Pages Function<br/>proxy + secret]
    FN -->|HTTPS| API[Render<br/>FastAPI]
    API -->|SQL| DB[(PostgreSQL<br/>managé)]
    API -->|webhook / envoi| META[Meta WhatsApp Cloud]
    API -->|HTTPS| AI[AI Gateway<br/>Rodium / OpenAI]
    API -->|SMTP / Resend| MAIL[E-mail]
    API -->|HTTP interne| GW[Gateway Baileys<br/>optionnelle]
    GW -->|WhatsApp Web| WA[Numéro personnel]
    WKR[Worker notifications] --> DB
    SCH[Scheduler intelligence] --> DB
```

Points structurants :

- le backend est l’**unique autorité** pour l’authentification, l’autorisation,
  la validation, les calculs financiers et les écritures ;
- les canaux conversationnels (web classique, web vocal, WhatsApp Cloud,
  gateway Baileys) convergent vers le même pipeline que le bot WhatsApp ;
- écritures sensibles **idempotentes et auditées** ; correction = version
  tracée, annulation = transaction de reversal (historique conservé) ;
- `business_id` résolu côté serveur, jamais choisi par le client ;
- l’IA extrait et reformule, elle ne calcule pas les montants officiels et
  n’écrit pas en base.

Architecture détaillée : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Structure du dépôt

```text
src/                    Frontend React
  pages/                pages marchandes (Overview, Transactions, Catalogue,
                        DocumentImport, Reports, WhatsApp, VoiceAssistant…)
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
render.yaml             blueprint Render staging (API + 2 workers)
wrangler.toml           configuration Cloudflare Pages
```

## Tests et vérifications

```bash
# Frontend (Node test runner, 335 tests unitaires)
npm test
npm run build

# Backend ciblé (recommandé pendant le développement)
cd backend
.venv/bin/python -m pytest app/tests/test_rc1_write_gate_adversarial.py -q
.venv/bin/python -m pytest app/tests/test_rc1_supplier_debt_api.py -q

# Backend complet (long ; SQLite isolé, providers simulés)
.venv/bin/python -m pytest app/tests -q; echo "exit=$?"

# Concurrence PostgreSQL (si une base de test dédiée est disponible)
BIZ_TEST_USE_POSTGRES=1 \
BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://bizsense:bizsense@localhost:5432/bizsense_test \
.venv/bin/python -m pytest -o addopts='' -q
```

- Un seul pytest à la fois sur un même fichier SQLite.
- Les tests n’appellent aucun service externe réel (providers simulés).
- Les tests E2E Playwright sont manuels : `bash e2e/run.sh` (pile locale
  jetable, aucun service réel).

## Branches et workflow Git

| Branche | Rôle |
|---|---|
| `dev` | Intégration et staging — branche de développement active |
| `preprod` | Miroir de validation de `dev` |
| `main` | Promotion explicite seulement (historique disjoint : ne pas fusionner sans décision dédiée) |

Workflow habituel :

1. Se synchroniser : `git checkout dev && git pull origin dev`.
2. Créer une branche : `feature/…`, `fix/…` ou `docs/…`.
3. Développer, tester, documenter.
4. Commiter avec un message descriptif, pousser la branche.
5. Ouvrir une Pull Request vers `dev`.

Règles : pas de force push sur l’historique partagé, pas de secrets dans le
dépôt, pas de migration déjà appliquée modifiée, pas de test supprimé pour
faire passer la CI. Les réécritures ponctuelles validées (squash) sont
toujours précédées d’une sauvegarde taguée de l’ancien historique.

## Déploiement

- **Backend staging** : Render (Docker), blueprint [`render.yaml`](render.yaml) —
  service web `bizsense-backend-staging` (branche `dev`, migrations exécutées
  par le seul service web avant bascule du trafic) + worker de notifications +
  scheduler d’intelligence. `autoDeployTrigger: "off"` : le déploiement reste
  **manuel** (dashboard Render ou `render deploys create <service-id>`).
- **Frontend** : Cloudflare Pages (`wrangler.toml`, sortie `dist`), avec Pages
  Function de proxy same-origin `/api/*` (`functions/`).
- **Base** : PostgreSQL managé en staging/production, SQLite en local/tests.

Vérifier avant toute mise en service : branche de production réellement
connectée sur Cloudflare Pages, tête Alembic distante (`alembic current`),
`/health/ready` vert, et les variables d’environnement du blueprint.
Procédure complète : [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) et
[`docs/PRODUCTION_ARCHITECTURE.md`](docs/PRODUCTION_ARCHITECTURE.md).

## Sécurité

- Ne jamais committer `.env`, un dump ou une base de données.
- Ne jamais afficher un secret dans une issue, un log ou une capture.
- En production, le backend refuse une configuration incomplète (secret faible,
  CORS vide, SMTP absent, WhatsApp incomplet).
- MFA obligatoire pour les administrateurs en production.
- Le proxy Cloudflare ajoute `PROXY_SHARED_SECRET` ; le backend refuse les
  appels directs sans ce secret.
- Aucune écriture financière sans aperçu et confirmation explicite ; les
  instructions contenues dans les données n’ont aucune autorité.

## Limites connues

- **Production hors périmètre de la RC** : pas de déploiement production
  revendiqué ; l’état réel Render/Cloudflare et la tête Alembic distante se
  vérifient sur les environnements (voir le statut RC1 ci-dessous).
- **WhatsApp réel** : WhatsApp Cloud et la gateway Baileys existent en code ;
  aucune preuve bout-en-bout sur session réelle n’est revendiquée ici.
- **Voix / ASR** : aucun corpus audio réel ni métrique mesurée ; mina et éwé
  restent **non pris en charge** tant qu’un corpus consenti n’a pas été évalué
  selon le protocole pré-enregistré.
- **Import documentaire** : l’écran **Documents** prend CSV/TSV/XLSX ; PDF et
  images passent par le pipeline conversationnel existant, pas par cet écran.
  Le format `.xls` legacy n’est pas lu.
- **Rapports** : le résumé hebdomadaire backend fait foi ; le cutover complet
  mensuel/personnalisé sur snapshot backend reste une tranche ultérieure.
- **IA désactivée par défaut** : sans provider configuré, l’assistant répond
  explicitement que l’analyse n’est pas disponible.
- **Licence** : aucun fichier `LICENSE` — le projet n’est pas présenté comme
  open source.

État vérifié, preuves de tests et plan restant :
[`docs/product/RC1_STATUS_AND_REMAINING_PLAN.md`](docs/product/RC1_STATUS_AND_REMAINING_PLAN.md).
Protocoles d’évaluation (brouillon non signé) :
[`docs/audits/intelligence/EVAL_PROTOCOLS_DRAFT.md`](docs/audits/intelligence/EVAL_PROTOCOLS_DRAFT.md).

## Documentation

Le point d’entrée est [`docs/README.md`](docs/README.md). Documents utiles au quotidien :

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
| [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) | variables d’environnement |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | déploiement, rollback, checklist |
| [`docs/product/RC1_STATUS_AND_REMAINING_PLAN.md`](docs/product/RC1_STATUS_AND_REMAINING_PLAN.md) | état RC1 vérifié et plan restant |

Les documents datés (audits, rapports de mission, plans) sont conservés comme
historique. En cas de contradiction, `ARCHITECTURE.md` et le code priment.

---

*Dernière mise à jour : décembre 2026.*
