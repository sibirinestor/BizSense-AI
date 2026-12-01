# BizSense AI

Frontend React + Vite et backend FastAPI. Le Web consomme l’API réelle : les transactions,
ventes, produits et catégories viennent de la base du commerce connecté. Un mode démonstration
distinct reste disponible avec des données fictives.

## Démarrage

### 1. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

- API : `http://127.0.0.1:8000`
- Documentation : `http://127.0.0.1:8000/docs`
- Santé : `GET /health`

### 2. Frontend (Vite)

À la racine du projet :

```bash
npm install
cp .env.example .env        # VITE_API_URL=http://127.0.0.1:8000
npm run dev
```

Le frontend écoute `http://localhost:5173`. Les origines `http://localhost:5173` et
`http://127.0.0.1:5173` sont déjà autorisées par le backend (CORS).

Si `VITE_API_URL` est absent, le client utilise `http://127.0.0.1:8000` (valeur de
développement documentée dans `src/lib/apiClient.js`).

## Connexion

Deux parcours, un seul compte : le même commerçant peut utiliser WhatsApp puis le Web.

### A. Numéro WhatsApp + code (parcours recommandé)

1. Ouvrir le frontend : onglet **Téléphone** sélectionné par défaut.
2. Saisir le numéro (format international, ex. `+228 90 00 12 34`) → **Recevoir mon code**.
   Le backend envoie un code à 6 chiffres sur WhatsApp (`WHATSAPP_PROVIDER /* OTP: cloud/meta vs simulated; pas de PHONE_VERIFICATION_PROVIDER */`).
3. Saisir le code → **Se connecter**. Aucun e-mail, aucun mot de passe.
4. Pour créer un compte : onglet **Créer un compte**, renseigner le numéro, le commerce,
   accepter les conditions, puis valider le code reçu sur WhatsApp.

Le numéro n'est **jamais** réputé vérifié avant la saisie du code. Le code est stocké
haché (HMAC-SHA256), expire en 10 minutes, est limité à 5 essais et un seul code est actif
à la fois.

### B. E-mail + mot de passe

1. Onglet **E-mail**, saisir l'adresse et le mot de passe.
2. À l'inscription, un e-mail de vérification est envoyé (jeton exposé en développement
   uniquement) ; le compte est activé via `POST /api/auth/verify`.
3. « Mot de passe oublié ? » envoie un lien valable 30 minutes, à usage unique. Un reset
   invalide les sessions émises auparavant.

Changement d'e-mail (`POST /api/auth/email/change`, mot de passe exigé) et de numéro
(`POST /api/auth/phone/change/request|confirm`, preuve du nouveau numéro exigée) : dans
les deux cas, l'ancienne preuve ne suit pas la nouvelle valeur.

Les pages privées ne s’affichent qu’après validation de `/api/auth/me` (pas seulement la
présence d’un jeton dans le navigateur). « Explorer la démonstration » ouvre le mode fictif,
clairement signalé par un bandeau.

### Démonstration depuis le backend

```bash
cd backend
export DATABASE_URL="postgresql+psycopg://..."
python scripts/seed_demo_business.py --reset
# Compte : demo@bizsense.example / DemoBizSense2026! (ou +22890000001)
```

Scénario, montants attendus et vérifications : `docs/DEMO_SCENARIO.md`.

### Sécurité du jeton

Le jeton JWT est conservé dans `localStorage` (`bizsense.auth.token`). Cela convient au
développement local, mais expose le jeton au JavaScript de la page en cas de XSS. En
production, préférer un cookie `httpOnly` + `Secure` + `SameSite`, et une politique CSP.

## Mode réel et mode démonstration

| Élément | Mode réel | Mode démonstration |
| --- | --- | --- |
| Source des données | API FastAPI | `src/data/demo.js` |
| Persistance | base du backend | `localStorage` local |
| Bandeau | — | bandeau « Démonstration » permanent |
| Créations | produits, catégories, ventes, opérations, confirmations/annulations | mêmes écrans, données fictives |
| Transactions | lues depuis l’API et créées via `POST /api/transactions` (soldes calculés par le backend) | créées localement |

Le store n’écrit jamais les données de démonstration dans la base : en mode réel, les
actions de démonstration sont refusées avec un message explicite.

## Domaines réellement connectés

- Authentification : `POST /api/auth/register`, `/api/auth/login`, `/api/auth/verify`,
  `/api/auth/resend-verification`, `/api/auth/forgot-password`, `/api/auth/reset-password`,
  `GET /api/auth/me`. Livraison SMTP configurable (`EMAIL_PROVIDER=smtp`) ou mode console
  de développement ; les réponses de renvoi/reset sont génériques.
- Produits et catégories : CRUD avec désactivation.
- Ventes : création, confirmation, annulation d'une vente en attente, lecture.
- Transactions : `POST /api/transactions` (création d’une vente comptoir, dépense,
  achat de stock, paiement fournisseur, retrait ou transfert interne ; idempotence,
  mise à jour atomique du solde et audit), `GET /api/transactions`,
  `POST /api/transactions/{id}/correct` (correction tracée, montant/catégorie/description,
  audit avant/après) et `POST /api/transactions/{id}/cancel` (annulation tracée, statut
  conservé, soldes inversés). Les opérations liées à une vente à crédit ou une créance
  passent par leur flux dédié. Le formulaire « Ajouter une transaction » du mode réel
  utilise ces endpoints ; aucun solde n’est calculé par le navigateur.
- Comptes financiers : soldes théoriques recalculés, déclarations, clôtures quotidiennes.
- Créances : liste, remboursements partiels, reste dû et retards calculés par le backend.
- Analyses IA : `POST /api/ai/explain-reconciliation`, `GET /api/ai/analyses` ; l'écran
  Analyses lance l'analyse d'une clôture et affiche faits vérifiés, hypothèses, données
  manquantes et historique. Le provider externe (`rodium`) doit être configuré ; sinon
  l'écran affiche une indisponibilité explicite, sans inventer d'analyse.
- Rapports : `GET /api/reports/weekly-summary` (solde de départ, ventes encaissées et à
  crédit, remboursements, dépenses, frais Mobile Money, retraits, argent attendu, solde
  réel déclaré, écarts, créances, causes possibles, questions de contrôle et statut
  `COMPLET` / `PARTIEL` / `INSUFFISANT`). Les règles sont documentées dans
  `docs/FINANCIAL_RULES.md`. L'écran Rapports et l'écran Analyses l'affichent.
- Assistant : `POST /api/simulate/whatsapp` (canal web authentifié) et webhook Meta
  `GET/POST /webhooks/whatsapp` (signature, déduplication, texte et audio). Les questions
  d'interprétation utilisent la dernière clôture et RodiumAI si le provider est configuré ;
  les montants restent calculés et validés par le backend.
- Statut du canal : `GET /api/whatsapp/status` (sans secret).
- Liaison WhatsApp : `POST /api/whatsapp/link-code` génère un code temporaire à usage
  unique ; le commerçant envoie ensuite `lier CODE` depuis WhatsApp. Aucun numéro n'est
  associé à un compte existant sans ce code vérifié.
- Transcription : abstraction `none | simulated | openai` compatible avec une API
  `/audio/transcriptions`; le webhook télécharge le média Meta avec authentification.

## Limites connues

- **SMTP externe** : le transport SMTP est validé localement ; aucun fournisseur externe
  (SPF/DKIM/délivrabilité) n'a encore été testé.
- **WhatsApp réel** : le code d'ingestion est présent et testé avec des transports simulés
  (signature, déduplication, filtre du `phone_number_id`, MIME `audio/ogg; codecs=opus`).
  Aucun test avec un compte Meta réel n'a été effectué (identifiants absents).
- **RodiumAI** : le contrat, l'analyse de clôture Web et la réponse conversationnelle
  existent ; aucun appel réel n'a été effectué sans clé. Sans provider, le chat répond
  explicitement que l'analyse IA n'est pas configurée.
- **Transcription** : client OpenAI et erreurs testés avec un transport simulé, premier vocal
  traité après l'accueil ; aucun audio réel transcrit sans clé. Mina et Éwé ne sont pas validés.
- **Déclaration de solde par chat** : elle n'est pas enregistrée comme transaction ; le bot
  oriente vers Rapprochement pour éviter toute confusion avec une dépense.
- **PostgreSQL** : migrations et parcours API validés sur PostgreSQL 16 ; la suite
  automatisée tourne sur SQLite pour l'isolation.
- **Association d'un numéro WhatsApp à un compte Web existant** : par code à usage unique
  (page « Assistant WhatsApp »). Sans liaison, un premier contact crée un espace distinct.
  Configuration Meta pas à pas : `docs/WHATSAPP_SETUP.md`.
- **Profil du commerce** : `GET /api/auth/me` ne renvoie pas encore le nom du commerce.

## Tests et build

```bash
npm test          # tests du client API, des adaptateurs et des agrégations (node --test)
npm run build     # build de production Vite
```

Tests backend (409 tests au 25/11/2026) :

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest
```

`BIZ_TEST_DB_PATH` isole la base de test et évite les verrous entre exécutions.
N’exécutez qu’une seule instance pytest à la fois sur un même fichier SQLite.

Références utiles : [`docs/ENDPOINTS.md`](docs/ENDPOINTS.md) (routes et contrats) et
[`docs/DATAMODEL.md`](docs/DATAMODEL.md) (tables, relations et invariants financiers).

## Docker

`docker compose up --build` démarre PostgreSQL 16 et le backend sans fichier `.env` :
les variables de développement sûres sont définies dans `docker-compose.yml`. Si
`backend/.env` existe, Pydantic le charge et les valeurs du compose restent prioritaires.

PostgreSQL n'écoute que sur `127.0.0.1:5432` et le backend expose `/health` et
`/health/ready`. Les identifiants `bizsense/bizsense` sont réservés au développement.
Au démarrage, le backend applique `alembic upgrade head`.

## Documentation d'exploitation

| Document | Contenu |
| --- | --- |
| [`docs/PRODUCTION_ARCHITECTURE.md`](docs/PRODUCTION_ARCHITECTURE.md) | Architecture de référence et variantes Render / Supabase + Render / VPS |
| [`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md) | Toutes les variables, obligatoires ou non, avec exemples fictifs |
| [`docs/POSTGRESQL.md`](docs/POSTGRESQL.md) | PostgreSQL 16, pool, Alembic, migration 0014 et ordre de déploiement |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Docker, mise à jour, rollback et checklist de mise en production |
| [`docs/BACKUP_AND_RESTORE.md`](docs/BACKUP_AND_RESTORE.md) | Sauvegarde, restauration, rétention, RPO/RTO et reprise après incident |
| [`docs/GO_LIVE.md`](docs/GO_LIVE.md) | Activation du canal WhatsApp en production |
| [`docs/CLOUDFLARE_PAGES.md`](docs/CLOUDFLARE_PAGES.md) | Pages, proxy `/api`, en-têtes, cache et migration vers un domaine personnalisé |

## Déploiement

Architecture : **frontend Cloudflare Pages** (`https://bizsense-ai.pages.dev`),
**backend Render** (Docker, instance persistante), **PostgreSQL Neon**.

### Frontend (Cloudflare Pages)

`VITE_API_BASE_URL` est lue **au moment du build**. En production elle reste **vide** :
le navigateur appelle `/api/*` sur la même origine et la Function
`functions/api/[[path]].js` relaie vers le backend. L'origine réelle du backend est
stockée côté Pages dans `API_ORIGIN` — aucune URL Render n'est figée dans le bundle.

```bash
npm ci && npm run build   # VITE_API_BASE_URL vide, VITE_ADMIN_BASE_PATH=/espace-pilotage
```

Sans variable en local, le client appelle `http://127.0.0.1:8000`.

### Render (`render.yaml`)

Le blueprint ne déclare plus qu'un service : `bizsense-backend` (Docker, branche `dev`,
plan `starter`, région Francfort). Le site statique Render a été retiré au profit de
Cloudflare Pages.

La branche de déploiement est `dev` pour l'instant. En fusionnant vers `main`, mettez à
jour `branch:` dans `render.yaml`.

Les valeurs marquées `sync: false` doivent être renseignées dans Render. Ordre conseillé :

1. créer la base Neon et appliquer les migrations (`python -m scripts.migrate`) ;
2. déployer `bizsense-backend` (`preDeployCommand` vérifie et applique les migrations) ;
3. vérifier `/health/ready` ;
4. renseigner `API_ORIGIN` sur Cloudflare Pages et redéployer le frontend ;
5. renseigner les secrets SMTP et WhatsApp si ces canaux sont utilisés.

`APP_ENV=staging` n'active pas les contrôles de démarrage réservés à la production.
Pour un déploiement réel, passer `APP_ENV=production` afin que le backend refuse une
configuration incomplète (secret faible, CORS vide, SMTP absent, WhatsApp incomplet).

### Secrets

`backend/.env` n'est jamais versionné. `backend/.env.example` ne contient que des
placeholders. Après toute exposition accidentelle d'une clé (WhatsApp, Rodium, OpenAI,
SMTP), révoquez-la puis générez-en une nouvelle.

