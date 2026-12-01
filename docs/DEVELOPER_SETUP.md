# BizSense AI - Guide développeur (DEVELOPER_SETUP)

**Date :** 30 novembre 2026

> Toutes les valeurs d'exemple sont fictives. `backend/.env` et `.env` ne sont jamais versionnés.

## 1. Prérequis

- Python 3.11+ (CI 3.12 ; environnement local observé 3.14) avec `venv`.
- Node.js 20 (CI) / 22 observé, `npm`.
- PostgreSQL 16 pour la validation proche de la production (SQLite isolé pour les tests).
- Docker (facultatif, pour `docker compose`).
- Chrome / Playwright (facultatif, E2E et captures).

## 2. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env             # valeurs fictives uniquement
uvicorn app.main:app --reload
```

- API : `http://127.0.0.1:8000` ; OpenAPI : `/docs` ; santé : `/health` ; readiness :
  `/health/ready` (vérifie PostgreSQL et la révision Alembic).
- Base locale SQLite `sqlite:///./data/bizsense.db` ; `alembic upgrade head` au démarrage si
  `DB_AUTO_MIGRATE=true` (défaut en développement).
- PostgreSQL local : `docker compose up --build` (PostgreSQL 16 + backend sur `127.0.0.1:5432`,
  identifiants de développement `bizsense/bizsense`).
- Scripts : `create_super_admin.py` (12 caractères minimum, refuse un second super admin),
  `seed_demo_business.py`, `backup_database.py`, `verify_backup.py`, `verify_production.py`,
  `migrate.py`, `bench_api.py`.
- Aucun secret réel dans le dépôt ; `backend/.env.example` ne contient que des placeholders.

### 2.1 Configuration minimale sans fournisseur payant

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

`AI_GATEWAY_ALLOWED_MODELS` vide est un état **sûr** : aucun appel IA n'est autorisé. Référence
complète : `ENVIRONMENT_CONFIGURATION.md`.

## 3. Frontend

```bash
npm install
cp .env.example .env             # VITE_API_URL=http://127.0.0.1:8000
npm run dev                      # http://localhost:5173
npm test                         # node --test
npm run build                    # build Vite -> dist
```

Production : `VITE_API_BASE_URL` vide, même origine `/api/*`, `VITE_ADMIN_BASE_PATH=/espace-pilotage`.

## 4. Tests

```bash
cd backend
BIZ_TEST_DB_PATH=/tmp/bizsense-tests.db .venv/bin/pytest -o addopts='' -q
```

- SQLite isolé ; `conftest.clean_database`, tampon `alembic_version` sur `expected_revision()`,
  providers simulés, aucune clé Rodium, `WHATSAPP_PROVIDER=simulated`,
  `TRANSCRIPTION_PROVIDER=none`.
- Un seul pytest à la fois sur un même fichier SQLite.
- Concurrence PostgreSQL :

```bash
export BIZ_TEST_USE_POSTGRES=1
export BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://bizsense:bizsense@localhost:5432/bizsense_test
.venv/bin/pytest -o addopts='' -q
```

Ne jamais pointer `BIZSENSE_TEST_POSTGRES_URL` vers une base contenant des données réelles : les
tests créent et suppriment des schémas.

Tests ciblés utiles :

```bash
.venv/bin/pytest -o addopts='' -q app/tests/test_ai_gateway.py
.venv/bin/pytest -o addopts='' -q app/tests/test_migrations_chain.py
.venv/bin/pytest -o addopts='' -q app/tests/test_pagination_lists.py
```

Aucun test ne contacte Meta, RodiumAI, OpenAI ni SMTP : les transports sont simulés
(`httpx.MockTransport`). Frontend : `npm test` ; E2E : `e2e/` + `e2e/run.sh`.

## 5. Migrations

```bash
alembic heads                    # doit afficher une seule tête
alembic upgrade head
alembic revision --autogenerate -m "description"
```

- Nouvelles révisions additives ; ne jamais modifier une migration appliquée.
- Ne jamais exécuter de migration sur la base de production sans `python -m scripts.migrate` et
  validation humaine.
- Vérifier la compatibilité SQLite (tests) et PostgreSQL (CI).
- Voir `TECHNICAL_DECISIONS.md` et `test_migrations_chain.py`.

## 6. Compte administrateur local

```bash
cd backend
python -m scripts.create_super_admin
```

La commande demande successivement l'adresse e-mail, le nom affiché et le mot de passe
(`getpass`). Le mot de passe n'est jamais passé en argument ni affiché.

## 7. Erreurs courantes

| Symptôme | Cause probable | Correction |
|---|---|---|
| `503` sur `/health/ready` | révision Alembic différente de la tête du code | `python -m scripts.migrate`, puis redémarrer |
| Feature IA silencieuse / `AIRequestRejected` | allowlist vide ou modèle non vérifié | renseigner `AI_GATEWAY_ALLOWED_MODELS` avec des paires vérifiées |
| `403` sur toutes les routes API en production | `PROXY_SHARED_SECRET` absent ou différent de Cloudflare | aligner Render et Cloudflare |
| `database is locked` | SQLite et écritures concurrentes | utiliser PostgreSQL pour les tests concurrents |
| `401` juste après connexion | cookie `Secure`/`SameSite` ou origine non autorisée | vérifier `CORS_ORIGINS` et le domaine |
| Code de vérification invisible | `PHONE_VERIFICATION_EXPOSE_CODE` désactivé ou environnement non local | activer uniquement en développement |
| `alembic heads` renvoie deux lignes | deux révisions sans parent commun | corriger la chaîne avant tout upgrade |
| Build frontend en échec | `node_modules` absent ou version Node trop ancienne | `npm install`, Node 20+ |

## 8. Conventions

- Français métier ; montants entiers XOF ; dates UTC ; `business_id` résolu côté serveur.
- `extra="forbid"` sur les entrées sensibles ; idempotence et audit pour les écritures.
- Aucun provider IA réel dans les tests ; aucun appel payant sans autorisation.
- Aucun secret, dump, base de test, capture d'artefact ou cache dans Git.
- Un test qui échoue se corrige ou se documente ; il ne se supprime pas.
