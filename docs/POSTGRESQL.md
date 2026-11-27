# PostgreSQL et migrations Alembic

## Choisir une base pour la démonstration (budget 0 FCFA)

Comparatif des offres gratuites vérifiées en novembre 2026 :

| Fournisseur | Stockage gratuit | Fin de l'offre | Inactivité | Sauvegardes incluses |
| --- | --- | --- | --- | --- |
| **Neon** | 1 Go par projet (20 Go/compte), 100 CU-heures/projet/mois | Aucune | Compute suspendu après 5 min, réveil à la requête suivante | Fenêtre de restauration 6 h, pas de sauvegarde planifiée |
| Supabase | 500 Mo, 2 projets actifs | Aucune | Projet **mis en pause après 7 jours** d'inactivité | Aucune sur le plan gratuit |
| Render (offre gratuite) | 1 Go, 256 Mo de RAM | **Expire 30 jours après création**, puis 14 jours pour passer payant avant suppression | Non | Aucune |

**Recommandation pour le pilote à budget 0 : Neon.** C'est la seule offre gratuite qui
n'expire pas et qui reste accessible après une période creuse (réveil automatique), avec
une région Europe (Francfort) proche du Togo. Render gratuit convient à une démonstration
de quelques jours, **jamais** à un pilote : la base et toutes les données sont supprimées
après 44 jours.

### Créer la base Neon (5 minutes)

1. <https://neon.com> → *Sign up* (GitHub ou e-mail), aucune carte bancaire.
2. *Create project* → région **AWS eu-central-1 (Frankfurt)**, version PostgreSQL **16**.
3. *Connection string* → copier l'URL `postgresql://...?sslmode=require`.
4. La convertir pour l'application : `postgresql+psycopg://...?sslmode=require`.
5. Appliquer les migrations : `cd backend && DATABASE_URL="..." alembic upgrade head`.
6. Vérifier : `curl -s https://<backend>/health/ready` doit renvoyer `200`.

Limites à accepter explicitement : 100 CU-heures/mois (une instance 0,25 CU tourne donc
~400 h), suspension après 5 min sans requête (première requête ~1 s plus lente), pas de
sauvegarde fournisseur au-delà de 6 h d'historique. D'où le workflow
`.github/workflows/backup.yml` : il exporte la base chaque nuit hors du fournisseur.

### Ce qu'il faut changer dans `render.yaml`

Remplacer la base Render gratuite par une base Neon et injecter `DATABASE_URL` comme
secret Render (`sync: false`). Sinon, à J+30 la base expire et à J+44 les données sont
supprimées.

## Version de référence

**PostgreSQL 16** est la version validée (16.16 lors de la validation du LOT 5.2). Les
migrations et les parcours API y ont été testés en upgrade, downgrade et re-upgrade, y
compris la normalisation des rôles. SQLite reste le moteur des tests unitaires rapides ;
il ne remplace pas une validation PostgreSQL.

## Créer une base

```sql
-- En tant que superutilisateur
CREATE ROLE bizsense LOGIN PASSWORD 'mot-de-passe-fictif';
CREATE DATABASE bizsense OWNER bizsense ENCODING 'UTF8';
```

Puis, en tant que `bizsense` :

```sql
CREATE SCHEMA IF NOT EXISTS public AUTHORIZATION bizsense;
```

Le schéma est géré exclusivement par Alembic : aucune table n'est créée à la main.

## Chaîne de connexion

```
DATABASE_URL=postgresql+psycopg://bizsense:mot-de-passe-fictif@127.0.0.1:5432/bizsense
```

- `psycopg` 3 est le pilote installé (`psycopg[binary]==3.2.13`).
- `postgres://` et `postgresql://` sont réécrits en `postgresql+psycopg://` au chargement.
- Sur un hébergeur managé, ajoutez les paramètres exigés (`?sslmode=require` pour Supabase).
- N'exposez jamais la base sur Internet : le port 5432 doit rester privé (réseau interne,
  VPC, tunnel SSH ou liste d'adresses autorisées).

## Pool de connexions

Le moteur applicatif est construit dans `backend/app/db/session.py` (`QueuePool`, réglable
par variables d'environnement) :

| Paramètre | Variable | Valeur actuelle |
| --- | --- | --- |
| `pool_size` | `DB_POOL_SIZE` | 5 |
| `max_overflow` | `DB_MAX_OVERFLOW` | 5 |
| `pool_timeout` | `DB_POOL_TIMEOUT_SECONDS` | 30 s |
| `pool_recycle` | `DB_POOL_RECYCLE_SECONDS` | 300 s |
| `pool_pre_ping` | *(toujours actif en PostgreSQL)* | activé |

Deux réglages sont explicitement posés : `future=True` et `hide_parameters=True` (les
paramètres SQL, donc les données des commerçants, ne sont pas journalisés). Alembic utilise
`NullPool` : une connexion par exécution de migration, refermée ensuite.

Ces valeurs ne s'appliquent qu'à PostgreSQL : SQLite garde ses valeurs par défaut.

Conséquences à connaître :

- `pool_pre_ping` vérifie la connexion avant de la réutiliser : une connexion fermée par
  Neon (compute suspendu après 5 min d'inactivité) ou par un redémarrage du serveur est
  transparente pour la requête suivante.
- `pool_recycle=300` referme les connexions plus longtemps inactives : cela évite de
  réutiliser une connexion coupée par un intermédiaire réseau.
- Le plan gratuit Neon limite les connexions simultanées. Avec `DB_POOL_SIZE=5` et
  `DB_MAX_OVERFLOW=5`, une instance ouvre au plus 10 connexions ; n'ajoutez pas de worker
  uvicorn supplémentaire sans augmenter la limite côté Neon. Chaque worker ouvre son
  propre pool.

### Migrations contrôlées

Le démarrage ne migre plus automatiquement en production (`DB_AUTO_MIGRATE=false`).
La migration est exécutée **une fois**, avant la bascule du trafic :

```bash
python -m scripts.migrate --check   # code 1 si la base est en retard, n'écrit rien
python -m scripts.migrate           # applique jusqu'à head
```

Sur Render, `preDeployCommand: python -m scripts.migrate` exécute cette étape avant le
démarrage de la nouvelle version. En local et en CI, `DB_AUTO_MIGRATE` reste à `true`.

## Migrations : chaîne et ordre

L'ordre est imposé par la chaîne Alembic ; ne jamais appliquer une révision isolée.

```
<base> → 0001_task1_task2_schema → 0002_task6_catalog_categories_products
      → 0003_task7_sales_and_sale_lines → 0004_p0_foundations
      → 0005_p0_accounts_declarations → 0006_p0_receivable_sale_link
      → 0007_p0_daily_closes → 0008_p0_ai_analyses → 0009_wa_link_codes
      → 0010_whatsapp_webhook_events → 0011_phase1_identity_canonicalization
      → 0012_phase2_phone_verification → 0013_admin_foundation
      → 0014_normalize_user_role_values   (tête actuelle)
```

`0014` dépend de `0013` : monter directement à `head` exécute l'ordre correct.

## Commandes

Depuis `backend/`, avec le `DATABASE_URL` cible exporté (ou présent dans `.env`) :

```bash
alembic current                 # révision appliquée
alembic heads                   # tête attendue par le code
alembic history                 # chaîne complète
alembic upgrade head            # appliquer jusqu'à la tête
alembic downgrade 0013_admin_foundation   # revenir à la révision précédente
alembic upgrade head --sql      # script SQL, sans connexion (contrôle)
```

**Vérification obligatoire avant et après un déploiement :** `alembic current` doit être
égal à `alembic heads`. Un écart signifie que le code tourne sur un schéma inconnu.

`alembic.ini` contient une URL SQLite de secours, mais `alembic/env.py` impose toujours la
valeur de `DATABASE_URL` : c'est cette variable qui détermine la base migrée.

Sur PostgreSQL, `env.py` crée ou élargit `alembic_version.version_num` en `VARCHAR(128)`
avant de migrer : les identifiants de révision du dépôt dépassent les 32 caractères par
défaut d'Alembic. Sur SQLite, les migrations utilisent le mode `batch` (reconstruction de
table) et désactivent temporairement les clés étrangères.

## Migration automatique au démarrage

`init_db()` (`backend/app/db/session.py`) exécute `alembic upgrade head` à chaque démarrage
du backend. C'est pratique en développement et sur un service mono-instance, mais :

- plusieurs instances démarrant simultanément peuvent lancer la migration en parallèle ;
- un démarrage ne doit pas être le seul mécanisme de mise à jour du schéma.

En production, exécutez la migration comme **étape de release explicite** (job ou commande
`docker run --rm ... alembic upgrade head`) avant de basculer le trafic, puis démarrez les
instances applicatives.

## Migration 0014 — rôles utilisateurs

**Contexte.** `users.role` est une colonne `String(32)` dont le défaut serveur a longtemps
été `merchant_owner` (minuscules), tandis que le modèle SQLAlchemy `SAEnum(..., native_enum=False)`
persistait les **noms** des membres (`MERCHANT_OWNER`, `ADMIN`, `SUPPORT`, `SUPER_ADMIN`).
Les deux représentations ont donc pu coexister, et une ligne écrite dans l'autre forme
provoquait un `LookupError` à la lecture.

**Normalisation.** `0014` applique les conversions suivantes, puis pose le défaut serveur
`merchant_owner` :

| Valeur historique | Valeur après 0014 |
| --- | --- |
| `MERCHANT_OWNER` | `merchant_owner` |
| `ADMIN` | `admin` |
| `SUPPORT` | `support` |
| `SUPER_ADMIN` | `super_admin` |

**Nouveau comportement du modèle.** `backend/app/models/merchant.py` déclare désormais
`values_callable=lambda enum: [member.value for member in enum]` : SQLAlchemy écrit et lit
les **valeurs** (`merchant_owner`), cohérentes avec l'API, avec `RolePermissionOverride.role`
et avec le défaut serveur.

**`server_default` attendu.** `'merchant_owner'::character varying` (forme PostgreSQL). La
migration ne réinjecte pas le défaut inspecté — sa forme dialectale casserait le quoting —
et se contente de poser le nouveau défaut.

**Ordre de déploiement, impératif :**

1. sauvegarde de la base ;
2. `alembic upgrade head` (donc `0014`) ;
3. démarrage du code utilisant `values_callable`.

Inverser 2 et 3 laisse le nouveau code lire des valeurs en majuscules : `LookupError` sur
`/api/auth/me`, la connexion et les listes Admin.

**Rollback.** `0014` est réversible techniquement (`downgrade` réécrit les noms en
majuscules), mais **incompatible avec le nouveau modèle** tant que le code `values_callable`
tourne. Un rollback de migration doit donc être accompagné du retour au code précédent,
dans la même fenêtre :

```bash
# 1. redéployer d'abord l'image applicative précédente (sans values_callable)
# 2. puis rétrograder le schéma
alembic downgrade 0013_admin_foundation
```

Ne rétrogradez jamais `0014` seul sur un service en cours d'exécution avec le nouveau code.

## Inventaire avant migration

Sur la base cible, relevez la répartition réelle des rôles (aucune donnée personnelle) :

```sql
SELECT role, count(*) FROM users GROUP BY role ORDER BY role;
```

Attendu : uniquement des valeurs en minuscules sur une base déjà normalisée ; un mélange
signalé par `0014` est normal, il sera corrigé.

## Vérifications après migration

```sql
-- tête Alembic
SELECT version_num FROM alembic_version;

-- aucune valeur en majuscules ne doit subsister
SELECT count(*) FROM users WHERE role <> lower(role);

-- défaut serveur
SELECT column_default FROM information_schema.columns
WHERE table_name = 'users' AND column_name = 'role';

-- tables et contraintes clés
SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';
SELECT conname, contype FROM pg_constraint
WHERE conrelid = 'users'::regclass ORDER BY conname;
```

## Tests

```bash
cd backend
# Suite rapide (SQLite)
PYTHONPATH=. pytest

# Tests PostgreSQL réels
export BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://bizsense:mot-de-passe-fictif@127.0.0.1:5432/bizsense_test'
PYTHONPATH=. pytest app/tests/test_migration_0014_user_role_values.py \
                   app/tests/test_migration_0013_admin_foundation.py

# Suite complète avec PostgreSQL (aucun test ignoré)
PYTHONPATH=. pytest
```

Sans `BIZSENSE_TEST_POSTGRES_URL`, les tests PostgreSQL sont **ignorés** : un rapport qui
les compte comme réussis est faux. Utilisez une base de test dédiée et jetable, jamais une
base contenant des données de commerçants.
