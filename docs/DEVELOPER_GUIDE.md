# Guide développeur BizSense AI

Ce guide décrit comment travailler sur le dépôt au quotidien : lancer la pile,
comprendre les couches, ajouter une fonctionnalité au bon endroit, tester et
livrer sans casser les invariants financiers.

Voir aussi : [ARCHITECTURE.md](ARCHITECTURE.md),
[WEB_MODES.md](WEB_MODES.md), [TTS.md](TTS.md),
[BOT_ARCHITECTURE.md](BOT_ARCHITECTURE.md).

## 1. Environnement local

### Prérequis

- Python 3.11+ (3.12 en CI, 3.14 observé localement).
- Node.js 20+ et npm (20 en CI, 22 observé localement).
- PostgreSQL 16 pour la validation proche de la production (facultatif en dev).
- Docker / Docker Compose (facultatif).
- Playwright + Chromium pour les E2E (facultatif).

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

- API : `http://127.0.0.1:8000`
- OpenAPI : `http://127.0.0.1:8000/docs`
- Santé : `GET /health`
- Readiness : `GET /health/ready` (base + révision Alembic)
- SQLite locale : `backend/data/bizsense.db`, migrée au démarrage
  (`DB_AUTO_MIGRATE=true` en dev).

### Frontend

```bash
# à la racine
npm install
cp .env.example .env   # si absent
npm run dev            # http://127.0.0.1:5173
```

Le client (`src/lib/apiClient.js`) appelle `http://127.0.0.1:8000` en local quand
`VITE_API_BASE_URL` est vide. Sur un site publié, il reste en same-origin et
passe par le proxy Cloudflare `/api/*` : l'URL du backend n'est jamais figée
dans le bundle.

### Base PostgreSQL locale (optionnelle)

```bash
docker compose up --build
# PostgreSQL 127.0.0.1:5432 (bizsense/bizsense), API 127.0.0.1:8000
```

### Compte super administrateur

```bash
cd backend
python -m scripts.create_super_admin
```

Le script demande l'e-mail et le mot de passe (jamais en argument), refuse un
second super admin actif et n'écrit jamais le mot de passe dans les logs.
Back-office : `/espace-pilotage/login` (base configurable par
`VITE_ADMIN_BASE_PATH`).

### Données de démonstration

```bash
cd backend
python scripts/seed_demo_business.py --reset
```

- Refuse `APP_ENV=production`.
- Réutilise les services métier réels, pas d'`INSERT` direct.
- Crée « Boutique Démo Lomé » avec un utilisateur de démonstration dont le mot
  de passe est publié : jamais sur une base partagée ou réelle.

## 2. Cartographie du code

### Backend

```text
app/api/routes/      routes HTTP + dépendances FastAPI
app/schemas/         contrats Pydantic (entrée/sortie)
app/services/        logique métier, calculs, orchestration
app/models/          modèles SQLAlchemy
app/db/              session et base déclarative
app/core/            config, sécurité, RBAC, rate limit, fuseaux
app/messaging/       providers WhatsApp / Meta / Baileys / simulés
app/ai/              classification, extraction, réécriture
app/integrations/    clients externes (STT, e-mail…)
app/tests/           suite pytest
alembic/             migrations
scripts/             migrate, seed, backup, workers, vérifications
```

Règles :

- une route ne contient pas de règle financière : elle valide, délègue au
  service, rend la réponse ;
- un service ne dépend pas de FastAPI et reste testable sans HTTP ;
- aucun modèle ne calcule un montant officiel dans le navigateur ;
- toute écriture sensible est idempotente et auditée.

### Frontend

```text
src/main.jsx         point d'entrée
src/App.jsx          routes et layout marchand
src/lib/router.jsx   routeur par hash
src/lib/store.jsx    état applicatif, chargement, mode démo
src/lib/apiClient.js client HTTP, jeton, erreurs
src/lib/api.js       contrats d'appels par domaine
src/lib/adapters.js  normalisation backend → affichage
src/pages/           pages (conteneurs d'état)
src/components/      composants partagés (dont components/voice/)
src/admin/           back-office
```

Les pages restent des conteneurs. Les helpers purs vont dans `src/lib/` et sont
testés avec `node --test`.

## 3. Ajouter une fonctionnalité

| Besoin | Emplacement |
|---|---|
| Nouvelle route HTTP | `backend/app/api/routes/` + schéma dans `app/schemas/` |
| Nouvelle règle métier | `backend/app/services/` + test unitaire |
| Nouveau modèle | `backend/app/models/` + migration Alembic |
| Nouvelle page marchande | `src/pages/` + `src/App.jsx` + `src/lib/router.jsx` |
| Nouveau composant partagé | `src/components/` |
| Nouvel appel API | `src/lib/api.js` + test dans `src/lib/__tests__/` |
| Nouveau canal conversationnel | adaptateur dans `app/messaging/`, puis passage par `process_inbound_message()` |
| Nouveau provider IA | passer par `app/services/ai_gateway/` et la liste blanche |

### Migration Alembic

```bash
cd backend
alembic heads
alembic revision --autogenerate -m "description"
alembic upgrade head
python -m scripts.migrate --check   # ne modifie rien
```

- Une migration par changement, jamais de modification d'une migration déjà
  appliquée.
- Vérifier la compatibilité SQLite (tests) et PostgreSQL (CI).
- `alembic heads` doit afficher une seule tête.

## 4. Tests

### Frontend

```bash
npm test        # node --test
npm run build   # build Vite
```

### Backend

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest -q
```

- `BIZ_TEST_DB_PATH` isole la base ; ne pas lancer deux pytest sur le même
  fichier SQLite.
- Providers simulés : aucun appel réseau réel.
- La suite complète est longue (≈ 1900 tests). Pendant le développement,
  cibler les fichiers concernés :

```bash
.venv/bin/pytest -q app/tests/test_lot2_financial_corrections.py
.venv/bin/pytest -q app/tests/test_ai_gateway.py
```

### Concurrence PostgreSQL

```bash
BIZ_TEST_USE_POSTGRES=1 \
BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://bizsense:bizsense@localhost:5432/bizsense_test \
.venv/bin/pytest -o addopts='' -q
```

Ne jamais pointer cette variable vers une base contenant des données réelles :
les tests créent et suppriment des schémas.

### E2E Playwright

```bash
PYTHON=backend/.venv/bin/python bash e2e/run.sh
```

Le script prépare une base jetable, démarre l'API (8011) et Vite (5180), joue
les parcours puis nettoie. Ne jamais lancer contre un environnement réel.

## 5. Authentification et sécurité

- Navigateur : cookie de session `HttpOnly` + jeton CSRF pour les requêtes
  mutantes ; `Authorization: Bearer <JWT>` reste accepté.
- Clients non navigateur : Bearer JWT.
- Admin : session séparée, MFA obligatoire en production.
- Webhook Meta : signature HMAC vérifiée ; secret obligatoire en production.
- Proxy Cloudflare : `PROXY_SHARED_SECRET` partagé ; le backend refuse les
  appels directs sans ce secret.
- Erreurs : pas de fuite interne, `detail` standardisé, `extra="forbid"` sur
  les entrées sensibles.

## 6. Conventions

- Français pour le métier (XOF, `Africa/Lome`), anglais pour le code générique.
- `business_id` résolu côté serveur, jamais fourni librement par le client.
- Migrations additives, pas de réécriture d'historique.
- Pas de secret dans le dépôt, les logs, les tests ou la documentation.
- Un test qui échoue se corrige ou se documente ; il ne se supprime pas.
- Les imports de ré-export intentionnels (ex. `PURPOSE_LOGIN` dans
  `otp_service.py`, `app.models` dans `db/session.py`) ne sont pas du code mort.

## 7. Diagnostic rapide

| Symptôme | Piste |
|---|---|
| `/health/ready` renvoie 503 | base inaccessible ou révision Alembic en retard (`python -m scripts.migrate --check`) |
| 401 / 403 répétés | cookie de session expiré, CSRF absent, ou rôle insuffisant |
| 422 sur une route | contrat Pydantic (`extra="forbid"`, champ manquant) |
| Assistant répond « IA non configurée » | `*_PROVIDER=none` ou liste blanche vide |
| Voix web muette | voix système absente ou synthèse bloquée avant interaction (voir [TTS.md](TTS.md)) |
| WhatsApp ne répond pas | provider simulé, webhook non signé, ou gateway non liée |
| Tests lents / verrous SQLite | un seul pytest à la fois, `BIZ_TEST_DB_PATH` unique |

## 8. Checklist avant Pull Request

- [ ] Les tests ciblés passent ; la CI ou la suite locale est verte.
- [ ] `npm run build` passe si le frontend change.
- [ ] Les nouvelles routes et les schémas sont documentés dans `ENDPOINTS.md`.
- [ ] Les changements de schéma ont une migration et `DATAMODEL.md` est à jour.
- [ ] Les nouvelles variables sont dans `backend/.env.example` et
  `ENVIRONMENT_VARIABLES.md`.
- [ ] Aucun secret, dump, base ou identifiant réel dans le diff.
- [ ] Les invariants financiers (confirmation, idempotence, audit, portée
  commerce) sont respectés.
