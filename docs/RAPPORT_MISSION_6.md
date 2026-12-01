# Rapport final — Mission 6

**Date :** 29 novembre 2026
**Objet :** sécurisation multi-tenant, tests d'isolation, fiabilisation PostgreSQL/CI, ordre déterministe et plan d'observabilité.
**Périmètre fonctionnel :** inchangé. Aucune route publique, aucun schéma, aucune migration et aucune règle métier du MVP n'ont été ajoutés ou supprimés.

---

## 1. Résultat d'ensemble

| Objectif | État | Preuve principale |
|---|---|---|
| 1. Scoping multi-tenant centralisé | Atteint | 7 listes migrées vers un helper SQL unique ; 7 tests d'isolation. |
| 2. Tests d'isolation | Atteint | Listes, filtres, identifiants directs, mutations, rapports/clôtures, cas inexistant vs non autorisé. |
| 3. CI PostgreSQL | Atteint localement, à confirmer sur GitHub | PostgreSQL 16 jetable, migration `0026`, schéma vérifié, 12 tests dédiés passed. |
| 4. Ordre déterministe | Atteint | `ORDER BY created_at ASC, id ASC`, deux sélections par défaut alignées, tests de stabilité. |
| 5. Observabilité | Audit et plan livrés | `docs/PLAN_OBSERVABILITE.md` ; aucun code d'observabilité ajouté. |

**Suite backend complète : 702 passed, 17 skipped.** Aucune régression observée sur le périmètre testé.

---

## 2. Changements réellement effectués

### Lot A — Helper de scoping

`backend/app/services/authorization_service.py` :

- `get_user_business_ids` est désormais ordonné par `Business.created_at ASC, Business.id ASC`.
- Ajout de `scope_to_authorized_businesses` :
  - vérifie un `business_id` explicite avant usage ;
  - filtre en SQL sur les commerces possédés ;
  - retourne `None` si l'utilisateur ne possède aucun commerce ;
  - ne fait jamais de requête globale suivie d'un filtrage Python.

### Lot B — Routes de collection migrées

| Fichier | Changement |
|---|---|
| `backend/app/api/routes/categories.py` | Liste filtrée par le helper ; suppression du helper local dupliqué. |
| `backend/app/api/routes/products.py` | Liste filtrée par le helper ; `category_id` et `include_inactive` conservés. |
| `backend/app/api/routes/sales.py` | Liste filtrée par le helper ; préchargement des lignes et tri conservés. |
| `backend/app/api/routes/transactions.py` | Liste filtrée par le helper ; tri conservé. |
| `backend/app/api/routes/pending_confirmations.py` | Liste filtrée par le helper ; filtres `conversation_id` et `status` conservés. |
| `backend/app/api/routes/conversations.py` | Liste filtrée par le helper ; tri conservé. |
| `backend/app/api/routes/audit.py` | Liste filtrée par le helper ; limite 1–200 conservée. |

### Lot C — Commerce par défaut

- `backend/app/services/conversation_service.py` : la résolution du marchand WhatsApp utilise `get_user_business_ids` au lieu d'un `ORDER BY created_at` non départagé.
- `backend/app/api/routes/whatsapp_status.py` : la génération d'un code de liaison sans `business_id` utilise le même ordre déterministe.
- Aucun commerce existant n'est réaffecté ; pour un utilisateur mono-commerce, le comportement est identique.

### Lot D — Tests d'isolation

Nouveau fichier : `backend/app/tests/test_phase16_multi_tenant_isolation.py` — **7 tests**.

Couverture :

- listes de transactions, ventes, catégories, produits et conversations ;
- filtres clients ne permettant pas d'élargir le périmètre ;
- `business_id` étranger indiscernable d'un identifiant inexistant (même 404) ;
- accès direct par identifiant à une transaction, une vente, une créance, une conversation, un compte et une clôture ;
- créations et mutations inter-commerces refusées sans écriture ;
- isolation des rapports et clôtures ;
- commerce par défaut = le plus ancien, ordre stable ;
- égalité de date départagée par l'identifiant ;
- absence de commerce : collection vide, pas de requête globale.

### Lot E — PostgreSQL et CI

`backend/app/tests/conftest.py` :

- mode explicite `BIZ_TEST_USE_POSTGRES=1` ;
- `DATABASE_URL` reçoit `BIZSENSE_TEST_POSTGRES_URL` ;
- erreur explicite si le drapeau est actif sans URL ;
- comportement SQLite par défaut inchangé.

`.github/workflows/ci.yml` :

- vérification de la révision `0026_suppliers_stock` et des tables attendues après migration ;
- exécution dédiée des 11 tests de concurrence et du test d'onboarding auparavant ignoré ;
- nettoyage `if: always()` des schémas temporaires `bizsense_conc_%`.

### Lot F — Documentation

- `docs/RAPPORT_SCOPING_MULTI_TENANT.md`
- `docs/RAPPORT_TESTS_POSTGRESQL_CI.md`
- `docs/PLAN_OBSERVABILITE.md`
- `docs/RAPPORT_MISSION_6.md` (ce document)

---

## 3. Tests exécutés

| Commande / périmètre | Résultat |
|---|---|
| Compilation `compileall app` | OK |
| Nouveau fichier d'isolation | **7 passed** |
| Routes, sécurité, catalogues, ventes, transactions, réconciliations, créances, IA et isolation | **96 passed** |
| WhatsApp, onboarding, conversations et isolation | **78 passed, 1 skipped** (skip PostgreSQL attendu) |
| Suite backend complète sous SQLite | **702 passed, 17 skipped** |
| PostgreSQL 16 : migrations + schéma | `0026_suppliers_stock`, **35 tables**, script de vérification OK |
| PostgreSQL 16 : 11 tests de concurrence + 1 test d'onboarding | **12 passed** |
| Parsing YAML du workflow | `YAML_OK ['backend', 'docker', 'frontend']` |

Les 17 skips SQLite restent légitimes : 11 tests de concurrence PostgreSQL, 1 test de course d'onboarding, 5 tests de migration/identité conditionnels.

**Non exécuté :** frontend, build et E2E. Aucun fichier frontend n'a été modifié pendant cette mission ; les résultats de référence (176/176, build réussi, E2E 20/20) ne sont ni reproduits ni revendiqués ici.

---

## 4. Limites restantes

1. **Le workflow GitHub n'a pas été exécuté sur GitHub Actions.** La validation est locale : PostgreSQL 16 réel, YAML parsé, mais pas de preuve d'exécution sur le runner.
2. **La CI dédiée ne rejoue que les tests critiques sur PostgreSQL**, pas toute la suite. Une régression PostgreSQL spécifique à une autre route resterait invisible.
3. **La version Python diffère** : CI 3.12, exécution locale 3.14.
4. **Les endpoints mono-commerce conservent leur contrat** : `/api/financial-accounts`, `/api/reconciliations`, `/api/reports`, `/api/receivables`, `/api/customers` et `/api/ai/analyses` ne sont pas devenus des agrégats multi-commerces. C'est volontaire.
5. **Certains accès directs parcourent les commerces possédés un par un** ; le nombre reste faible et la boucle ne sort jamais du périmètre autorisé.
6. **Aucune pagination nouvelle** n'a été ajoutée aux listes qui n'en avaient pas.
7. **Aucun test Meta réel** : le fournisseur WhatsApp reste simulé ; aucun identifiant Meta n'était disponible.
8. **Aucun accès à Neon, Render ou à la production** n'a été effectué.
9. **L'observabilité n'est pas implémentée** : seuls l'audit et la feuille de route sont livrés.

---

## 5. Régressions

**Aucune régression détectée** par les tests exécutés :

- la suite complète passe avec 702 tests réussis ;
- les contrats de paramètres, permissions, tris et codes HTTP sont conservés ;
- les tests historiques des routes migrées passent ;
- les tests WhatsApp et onboarding passent.

Cette affirmation est limitée aux tests exécutés. Le frontend, le build, les E2E et l'exécution réelle sur GitHub Actions n'ont pas été rejoués.

---

## 6. Décisions de conception

1. **Un seul helper pour les listes agrégées.** Les routes mono-commerce n'ont pas été forcées dans l'abstraction : cela aurait changé leur contrat.
2. **Filtrage SQL avant exécution.** Aucun filtrage global n'est laissé à Python.
3. **`None` plutôt qu'une exception pour l'absence de commerce.** Les listes retournent `[]`, comme avant.
4. **404 identique pour absent et non autorisé.** Aucune fuite d'existence.
5. **Ordre `created_at, id`.** Le commerce le plus ancien reste le défaut ; l'identifiant rend les égalités stables.
6. **PostgreSQL uniquement là où il apporte une garantie réelle.** Le mode par défaut reste SQLite pour la rapidité locale.
7. **Pas de fournisseur d'observabilité.** La feuille de route privilégie les logs standard et les métriques dérivées de la base.

---

## 7. Fichiers touchés par la mission

**Code :**

- `backend/app/services/authorization_service.py`
- `backend/app/services/conversation_service.py`
- `backend/app/api/routes/categories.py`
- `backend/app/api/routes/products.py`
- `backend/app/api/routes/sales.py`
- `backend/app/api/routes/transactions.py`
- `backend/app/api/routes/pending_confirmations.py`
- `backend/app/api/routes/conversations.py`
- `backend/app/api/routes/audit.py`
- `backend/app/api/routes/whatsapp_status.py`
- `backend/app/tests/conftest.py`
- `backend/app/tests/test_phase16_multi_tenant_isolation.py` (nouveau)
- `.github/workflows/ci.yml`

**Documentation :**

- `docs/RAPPORT_SCOPING_MULTI_TENANT.md`
- `docs/RAPPORT_TESTS_POSTGRESQL_CI.md`
- `docs/PLAN_OBSERVABILITE.md`
- `docs/RAPPORT_MISSION_6.md`

Des modifications antérieures, sans rapport avec cette mission, restent présentes dans l'arbre de travail (routes administratives, support, corrections/annulations de transactions, etc.). Elles n'ont pas été défaites, ni revendiquées comme faisant partie de ce lot.

---

## 8. État Git

- Aucun commit.
- Aucun push.
- Aucun merge, rebase, cherry-pick, reset, clean ou stash.
- Aucun worktree supprimé.
- Aucun déploiement.
- Aucun accès à Neon, Render ou à la production.

---

## 9. Suites recommandées

1. Exécuter le workflow sur une branche de test GitHub pour confirmer le runner, le service PostgreSQL et le nettoyage.
2. Décider si les listes mono-commerce doivent un jour devenir multi-commerces ; ce serait une évolution de contrat, pas un correctif de sécurité.
3. Implémenter O1–O3 du plan d'observabilité (request ID, logs JSON, rédaction) avant l'ouverture du canal WhatsApp réel.
4. Ajouter éventuellement une pagination aux listes les plus volumineuses, avec un contrat explicite et des tests de compatibilité.
