# Rapport — tests PostgreSQL et CI

**Date :** 29 novembre 2026
**Périmètre :** tests conditionnels PostgreSQL, migrations Alembic, vérification du schéma, concurrence et onboarding.
**Principe :** aucune base distante, aucune base de production, aucun skip supprimé sans condition d'exécution réelle.

---

## 1. Résumé

La CI possédait déjà un service PostgreSQL 16, appliquait les migrations et fournissait `BIZSENSE_TEST_POSTGRES_URL`. Deux limites subsistaient :

1. `conftest.py` imposait SQLite à l'application avant l'import des modules, même lorsque PostgreSQL était disponible. Le test de course d'onboarding restait donc ignoré.
2. Le job ne vérifiait pas explicitement la révision Alembic ni les tables attendues après migration, et ne lançait pas les tests d'onboarding en mode PostgreSQL.

La Mission 6 ajoute :

- un mode de test PostgreSQL explicite (`BIZ_TEST_USE_POSTGRES=1`) ;
- une vérification de la révision et des tables après `alembic upgrade head` ;
- un passage dédié pour les 11 tests de concurrence et le test d'onboarding auparavant ignoré ;
- un nettoyage des schémas temporaires en fin de job.

**Résultat local :** PostgreSQL 16 jetable, migration `0026_suppliers_stock`, 35 tables, **12 tests PostgreSQL passed** ; suite backend complète **702 passed, 17 skipped**.

---

## 2. Audit des tests ignorés

La suite SQLite compte **17 tests ignorés** :

| Groupe | Nombre | Cause réelle |
|---|---:|---|
| `test_pg_financial_concurrency.py` | 11 | Le module est ignoré si `BIZSENSE_TEST_POSTGRES_URL` est absent. Il teste `SELECT ... FOR UPDATE` et les courses financières, impossibles à reproduire fidèlement sur SQLite. |
| `test_phase14b_onboarding_hardening.py::test_two_independent_connections_confirm_without_creating_two_accounts` | 1 | Ignoré si le moteur est SQLite : SQLite ne gère ni verrouillage de ligne ni montée en écriture concurrente comparable. |
| Tests de migration/identité conditionnels | 5 | Ignorés sans base PostgreSQL : `test_migration_0013_admin_foundation.py`, `test_migration_0014_user_role_values.py`, `test_phase11_identity_phase1.py`, `test_phase12_phone_verification.py`, `test_phase12b_security_hardening.py`. |

Aucun de ces skips n'a été retiré ou transformé en test artificiel. Le skip de l'onboarding reste correct en SQLite ; il ne s'exécute que lorsque PostgreSQL est réellement le moteur de l'application.

---

## 3. Ce que faisait la CI avant la mission

Le job `backend` de `.github/workflows/ci.yml` :

- démarrait un service `postgres:16` avec une base `bizsense_test` ;
- exécutait `alembic heads` pour vérifier une tête unique ;
- exécutait `alembic upgrade head` ;
- lançait `pytest -q` avec `BIZSENSE_TEST_POSTGRES_URL` défini.

Les tests qui ouvrent eux-mêmes une connexion PostgreSQL (concurrence, migrations, identité) s'exécutaient donc. En revanche, l'application de test restait construite sur SQLite par `conftest.py`. Le test de course d'onboarding, qui utilise les sessions de l'application, restait ignoré.

---

## 4. Changements réalisés

### 4.1 Mode PostgreSQL dans `conftest.py`

`backend/app/tests/conftest.py` accepte maintenant :

```bash
BIZ_TEST_USE_POSTGRES=1
BIZSENSE_TEST_POSTGRES_URL=postgresql+psycopg://...
```

Quand `BIZ_TEST_USE_POSTGRES=1` :

- `DATABASE_URL` reçoit `BIZSENSE_TEST_POSTGRES_URL` ;
- le fichier SQLite temporaire n'est ni créé ni supprimé ;
- si l'URL manque, une erreur explicite arrête la session de test.

Sans ce drapeau, le comportement historique reste identique : SQLite isolé, rapide, avec `BIZ_TEST_DB_PATH`.

### 4.2 Vérification du schéma migré

Après `alembic upgrade head`, le job vérifie :

- la révision unique `0026_suppliers_stock` dans `alembic_version` ;
- la présence des tables cœur : `users`, `businesses`, `transactions`, `sales`, `financial_accounts`, `daily_account_closes`, `webhook_events` ;
- la présence des tables du lot 0026 : `suppliers`, `supplier_debts`, `supplier_debt_payments`, `stock_movements`.

Le lot 0026 est ainsi vérifié comme migration appliquée, sans exposer Stocks & Suppliers dans les routes ou interfaces publiques.

### 4.3 Passage PostgreSQL dédié

Le job lance ensuite, avec l'application réellement connectée à PostgreSQL :

```bash
python -m pytest -o addopts='' -q \
  app/tests/test_pg_financial_concurrency.py \
  app/tests/test_phase14b_onboarding_hardening.py::test_two_independent_connections_confirm_without_creating_two_accounts
```

Cela couvre :

- les 11 tests de concurrence financière ;
- le test de double confirmation d'onboarding, qui reste ignoré en SQLite mais s'exécute ici.

La suite SQLite complète continue de tourner dans le même job, avec `BIZSENSE_TEST_POSTGRES_URL` pour les tests qui ouvrent leur propre connexion.

### 4.4 Nettoyage

Une étape `if: always()` supprime les schémas temporaires `bizsense_conc_%` créés par les tests de concurrence. Le conteneur de service GitHub Actions est de toute façon détruit à la fin du job. Aucune commande ne vise une base distante.

---

## 5. Vérification locale réelle

### 5.1 Environnement

- image Docker `postgres:16` ;
- conteneur jetable `bizsense-pg-m6` ;
- port local `55432` ;
- base `bizsense_test`, utilisateur et mot de passe de test `bizsense` ;
- aucune connexion à Neon, Render ou à la production.

### 5.2 Migrations et schéma

```bash
DATABASE_URL='postgresql+psycopg://bizsense:bizsense@127.0.0.1:55432/bizsense_test' \
  .venv/bin/python -m alembic upgrade head
```

Résultat : `EXIT=0`, dernière migration `0026_suppliers_stock`.

```bash
DATABASE_URL='postgresql+psycopg://bizsense:bizsense@127.0.0.1:55432/bizsense_test' \
  .venv/bin/python -m alembic current
```

Résultat : `0026_suppliers_stock (head)`.

Le script de vérification du workflow, exécuté localement, affiche :

```text
schema OK: 0026_suppliers_stock, 35 tables
```

### 5.3 Tests PostgreSQL

Commande :

```bash
BIZ_TEST_USE_POSTGRES=1 \
BIZSENSE_TEST_POSTGRES_URL='postgresql+psycopg://bizsense:bizsense@127.0.0.1:55432/bizsense_test' \
.venv/bin/python -m pytest -o addopts='' -q \
  app/tests/test_pg_financial_concurrency.py \
  app/tests/test_phase14b_onboarding_hardening.py::test_two_independent_connections_confirm_without_creating_two_accounts
```

Résultat : **12 passed** en 33,03 s (nouvelle exécution après les derniers changements).

### 5.4 Suite complète

```bash
BIZ_TEST_DB_PATH=/dev/shm/m6_final.db \
.venv/bin/python -m pytest -o addopts='' -q
```

Résultat final : **702 passed, 17 skipped** en 272,27 s.

Les 17 skips sont ceux décrits en section 2 ; ils restent légitimes en SQLite.

### 5.5 Validation du workflow

Le fichier `.github/workflows/ci.yml` a été parsé avec PyYAML :

```text
YAML_OK ['backend', 'docker', 'frontend']
```

Cette validation vérifie la syntaxe YAML, pas l'exécution réelle sur GitHub Actions.

---

## 6. Garanties apportées

- PostgreSQL 16, version cohérente avec le service existant.
- Toutes les migrations Alembic sont appliquées avant les tests.
- La révision et les tables attendues sont vérifiées.
- Les tests de concurrence et d'onboarding concernés s'exécutent réellement, pas seulement les tests qui ouvrent leur propre connexion.
- Le mode SQLite par défaut reste inchangé pour le développement local.
- Aucune base de production n'est utilisée.
- Les schémas temporaires sont nettoyés.

---

## 7. Limites et points de vigilance

1. **Le workflow n'a pas été exécuté sur GitHub Actions.** La vérification locale porte sur PostgreSQL 16 et sur le YAML ; elle ne prouve pas le comportement du runner GitHub (réseau, disponibilité du service, cache pip).
2. **La version Python diffère** : la CI utilise Python 3.12, l'exécution locale Python 3.14. Les tests sont compatibles sur les deux versions connues, mais seule la version locale a été exécutée ici.
3. **La suite complète ne tourne pas sur PostgreSQL.** Seuls les tests critiques de concurrence et d'onboarding y sont rejoués. Une régression propre à PostgreSQL sur une autre route ne serait pas détectée par ce job.
4. **Le test d'onboarding reconstruit le schéma** via les fixtures après la migration. La vérification du schéma a lieu avant les tests ; elle ne garantit pas que les fixtures laissent la base dans l'état migré, ce qui est sans conséquence sur un conteneur jetable.
5. **Aucun appel Meta réel** n'est effectué : le fournisseur WhatsApp reste simulé dans les tests.
6. **Le nettoyage ne supprime que les schémas de concurrence.** Les tables publiques recréées par les fixtures restent dans le conteneur, détruit avec le job.

---

## 8. Fichiers modifiés

- `.github/workflows/ci.yml`
- `backend/app/tests/conftest.py`
- `backend/app/tests/test_phase16_multi_tenant_isolation.py` (nouveau, exécuté en SQLite)

Aucun test existant n'a été affaibli, contourné ou supprimé.
