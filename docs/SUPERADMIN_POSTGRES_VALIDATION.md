# SUPERADMIN — Validation PostgreSQL de la migration 0038

**Date :** 2026-12-10 · **Branche auditée :** `fix/backup-script-versioning` (HEAD `ea61d20`, working tree non commité)
**Verdict de ce document : PASS** (avec la limite notée §5 sur le nettoyage de l'instance jetable).

## 1. Environnement de test (isolé, jetable)

- PostgreSQL **18.7** local (`/usr/lib/postgresql/18/bin`), instance jetable créée par `initdb` dans `/tmp/pg_superadmin_test`, port **55438**, authentification `trust` locale uniquement pour l'audit.
- Base dédiée : `superadmin_test` (créée explicitement ; aucune base existante touchée, le port 5432 de l'hôte n'a jamais été sollicité pour écrire).
- Aucune migration n'a été exécutée sur une base de production ou partagée.

## 2. Chaîne de migrations exécutée

```bash
DATABASE_URL="postgresql+psycopg://sa_test@127.0.0.1:55438/superadmin_test" \
PYTHONPATH=. .venv/bin/alembic upgrade 0037_ai_pricing_units
DATABASE_URL=... .venv/bin/alembic upgrade head
DATABASE_URL=... .venv/bin/alembic downgrade 0037_ai_pricing_units
DATABASE_URL=... .venv/bin/alembic upgrade head
```

Résultats :

| Étape | Résultat | Preuve |
|---|---|---|
| `upgrade 0037_ai_pricing_units` depuis base vide | **PASS** — chaîne complète 0001→0037 appliquée sans erreur | sortie Alembic « Running upgrade … -> 0037_ai_pricing_units » |
| `upgrade head` (0037→0038) | **PASS** — « Running upgrade 0037_ai_pricing_units -> 0038_superadmin » | `alembic_version = 0038_superadmin` |
| `downgrade 0037_ai_pricing_units` | **PASS** — les 3 tables disparaissent (`count = 0` dans `information_schema.tables`) | requête de contrôle |
| re-`upgrade head` après downgrade | **PASS** — réappliquée proprement | sortie Alembic |

## 3. Schéma réel constaté (PostgreSQL 18)

### subscription_plans

| Colonne | Type | Nullable | Défaut |
|---|---|---|---|
| id | varchar(36) PK | non | — |
| code | varchar(64) | non | index **UNIQUE** `ix_subscription_plans_code` |
| name | varchar(80) | non | — |
| price_xof | integer | non | — |
| period | varchar(16) | non | — |
| is_active | boolean | non | — |
| limits_json / features_json / description | text | non | — |
| trial_days / version | integer | non | — |
| created_by_user_id | varchar(36) | **oui** | — |
| created_at / updated_at | timestamptz | non | — |

### business_subscriptions

`id` PK · `business_id` varchar(36) non-null indexé · `plan_id` varchar(36) **nullable** indexé · `plan_code` varchar(64) · `status` varchar(16) indexé · `source` varchar(16) · `plan_snapshot_json` text · `started_at`/`current_period_end` timestamptz (fin nullable) · `amount_xof` integer · `notes` text · `assigned_by_user_id` nullable · timestamps.

### platform_announcements

`id` PK · `title` varchar(120) · `body` text · `kind`/`target` varchar · `status` varchar(16) indexé · `created_by_user_id` nullable · `published_at` nullable · timestamps.

Le schéma créé par la migration est **exactement** celui déclaré par les modèles ORM (`backend/app/models/admin_extra.py`) : mêmes types, mêmes nullabilités, mêmes index. Aucune colonne manquante, aucune table orpheline.

## 4. Points de conception validés

- **Pas de FK** entre `business_subscriptions` et `businesses`/`subscription_plans` : chaînes simples, cohérent avec les tests SQLite (`create_all`) et avec la politique « plan supprimé logiquement » (désactivation par `is_active`, jamais de suppression physique référencée).
- **Unicité du code de plan** portée par un index UNIQUE en base : le doublon est rejeté par PostgreSQL, pas seulement par le code applicatif.
- **Snapshot texte** (`plan_snapshot_json`) : un changement de prix postérieur ne réécrit pas l'historique (prouvé par test, cf. `SUPERADMIN_SUBSCRIPTION_AUDIT.md`).
- **Réversibilité** : downgrade = drop des 3 tables, sans effet sur les 37 migrations précédentes ; re-upgrade propre.

## 5. Limites et nettoyage

- **PASS WITH LIMITATIONS** sur l'environnement : l'instance jetable `/tmp/pg_superadmin_test` (port 55438) doit être arrêtée (`pg_ctl stop`) et supprimée après l'audit ; tant qu'elle tourne, elle consomme des ressources locales. Aucun impact produit (instance `/tmp`, base nommée `superadmin_test`).
- Les tests fonctionnels (endpoints) ont été exécutés sur SQLite via `create_all` (suite `test_admin_superadmin_hardening.py`) ; la couche SQLAlchemy utilisée est identique sur PostgreSQL pour les requêtes simples de ces endpoints (select/paginate/ilike). Un passage complet de la suite hardening avec `BIZ_TEST_USE_POSTGRES=1` est recommandé avant déploiement (voir `SUPERADMIN_PRODUCTION_HARDENING.md`).

## 6. Commandes de reproduction

```bash
/usr/lib/postgresql/18/bin/initdb -D /tmp/pg_superadmin_test -U sa_test --auth=trust
/usr/lib/postgresql/18/bin/pg_ctl -D /tmp/pg_superadmin_test -o "-p 55438 -k /tmp -h 127.0.0.1" start
psql -h 127.0.0.1 -p 55438 -U sa_test -d postgres -c "CREATE DATABASE superadmin_test;"
cd backend && DATABASE_URL="postgresql+psycopg://sa_test@127.0.0.1:55438/superadmin_test" \
  PYTHONPATH=. .venv/bin/alembic upgrade head
```


## Mise à jour post-audit (0039 + passe suite PostgreSQL)

- Migration `0039_subscription_active_uniqueness` validée sur PostgreSQL 18 jetable : upgrade 0038→0039 crée `uq_business_subscriptions_active_business` (UNIQUE partiel WHERE status IN trial/active/past_due), downgrade →0038 le supprime (compte 0), re-upgrade le recrée (compte 1), `alembic_version = 0039_subscription_active_uniqueness`.
- Passe suite Super Admin sur PostgreSQL réel (`BIZ_TEST_USE_POSTGRES=1`, base jetable dédiée) : `test_admin_superadmin.py` + `test_admin_superadmin_hardening.py` → **32/32 verts, EXIT 0** (SQLite également 32/32).
- Frontend après séparation des lots : `npm test` 274 pass / 0 fail ; `npm run build` succès (`AdminApp` 205,76 kB).
