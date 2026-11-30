# Rapport — scoping multi-tenant des collections

**Date :** 29 novembre 2026
**Périmètre :** routes marchand qui retournent des collections, accès direct par identifiant et sélection du commerce par défaut.
**Principe :** aucune route, aucun schéma, aucune règle métier du MVP n'a été ajouté ou supprimé. Les contrats existants (paramètres, permissions, codes HTTP, ordre de tri) sont conservés.

---

## 1. Résumé

Le défaut corrigé était une duplication du filtrage par commerce dans plusieurs routeurs. Chaque route construisait sa requête, puis appliquait séparément :

- la vérification d'un `business_id` explicite ;
- le filtrage sur les commerces possédés ;
- le cas particulier d'un utilisateur sans commerce.

Cette duplication rendait une omission facile lors de l'ajout d'une route. Elle pouvait aussi produire des requêtes globales suivies d'un filtrage tardif, ou un `first()` non ordonné pour choisir le commerce par défaut.

La Mission 6 ajoute un helper unique, `scope_to_authorized_businesses`, et migre les listes qui agrègent plusieurs commerces possédés. Les routes mono-commerce existantes gardent volontairement leur contrat : elles résolvent un commerce, vérifient son accès, puis filtrent en SQL.

**Résultat :** 7 routeurs de collection migrés, 1 helper central, 1 ordre par défaut explicite, 7 tests d'isolation, suite backend complète à **702 passed, 17 skipped**.

---

## 2. Audit de l'existant

### 2.1 Listes qui agrègent plusieurs commerces

Ces routes acceptent un `business_id` optionnel. Sans identifiant, elles doivent retourner les données de **tous** les commerces possédés par l'utilisateur, et uniquement ceux-là.

| Route | Modèle | Filtres/contrat conservés | État |
|---|---|---|---|
| `GET /api/categories` | `Category` | tri `created_at desc` | migré |
| `GET /api/products` | `Product` | `category_id`, `include_inactive`, tri `created_at desc` | migré |
| `GET /api/sales` | `Sale` | lignes préchargées, tri `sale_date desc, created_at desc` | migré |
| `GET /api/transactions` | `Transaction` | tri `created_at desc` | migré |
| `GET /api/pending-confirmations` | `PendingConfirmation` | `conversation_id`, `status`, tri `created_at desc` | migré |
| `GET /api/conversations` | `Conversation` | tri `updated_at desc` | migré |
| `GET /api/audit` | `AuditLog` | `limit` 1–200, tri `created_at desc` | migré |

Avant la mission, ces sept routes répétaient le même bloc :

```python
stmt = select(Model).order_by(...)
if business_id:
    require_business_access(db, current_user, business_id)
    stmt = stmt.where(Model.business_id == business_id)
else:
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        return []
    stmt = stmt.where(Model.business_id.in_(business_ids))
```

### 2.2 Listes mono-commerce, conservées

Ces routes ne sont pas des agrégats multi-commerces : sans identifiant, elles ciblent le commerce par défaut, et avec un identifiant, elles ciblent ce commerce après vérification. Leur contrat est donc préservé.

| Route | Résolution | Protection |
|---|---|---|
| `GET /api/financial-accounts` | `resolve_business_id` | 404 si commerce absent/non possédé |
| `GET /api/reconciliations` | `resolve_business_id` | compte vérifié dans le commerce résolu |
| `GET /api/reconciliations/report` | `resolve_business_id` | rapport limité au commerce résolu |
| `GET /api/reports/weekly-summary` | `resolve_business_id` | résumé limité au commerce résolu |
| `GET /api/customers` | `resolve_business_id` | liste limitée au commerce résolu |
| `GET /api/receivables` | `resolve_business_id` | liste limitée au commerce résolu |
| `GET /api/ai/analyses` | `resolve_business_id` | liste limitée au commerce résolu |

Les accès directs associés (`/api/receivables/{id}`, `/api/reconciliations/{id}`, `/api/ai/analyses/{id}`) parcourent uniquement les identifiants de commerces possédés. Un identifiant appartenant à un autre propriétaire retourne **404**, sans révéler son existence.

### 2.3 Routes administratives

`/api/admin/*` interroge légitimement plusieurs commerces. Ces routes sont protégées par le RBAC administrateur et ne sont pas des routes marchand. Elles n'ont pas été migrées vers le helper, car leur périmètre est volontairement global.

### 2.4 Routes WhatsApp et webhooks

Le webhook Meta et le simulateur résolvent le commerce à partir de l'identité WhatsApp ou de la conversation, pas d'une liste fournie par le client. Les routes de conversation et de confirmations en attente sont désormais, elles, filtrées par le helper.

---

## 3. Mécanisme commun

### 3.1 `scope_to_authorized_businesses`

Ajout dans `backend/app/services/authorization_service.py` :

```python
def scope_to_authorized_businesses(
    stmt: Select,
    *,
    model: type[Any],
    db: Session,
    user: User,
    business_id: str | None,
) -> Select | None:
    ...
```

Comportement :

1. **`business_id` explicite** : `require_business_access` est appelé avant toute utilisation. Un commerce inexistant ou appartenant à un autre propriétaire produit le même 404. La requête est ensuite filtrée sur `model.business_id == business_id`.
2. **Sans `business_id`** : `get_user_business_ids` retourne les commerces possédés. La requête est filtrée en SQL avec `model.business_id.in_(business_ids)`.
3. **Aucun commerce possédé** : le helper retourne `None`. Chaque route retourne une collection vide, sans exécuter de requête globale.

Le filtrage est toujours appliqué **avant** l'exécution, dans la clause `WHERE`. Il n'y a pas de `SELECT` global suivi d'un filtrage Python.

Le helper reste volontairement petit : il ne gère ni la pagination, ni les jointures, ni les règles métier. Les routes conservent leurs propres filtres et leur ordre de tri, ce qui évite une abstraction générique difficile à comprendre.

### 3.2 Ordre des commerces

`get_user_business_ids` est désormais ordonné explicitement :

```sql
ORDER BY businesses.created_at ASC, businesses.id ASC
```

Conséquences :

- le commerce par défaut reste le plus ancien, ce qui correspond au comportement historique attendu ;
- en cas d'égalité de date, l'identifiant départage de façon stable ;
- un utilisateur mono-commerce est inchangé ;
- aucun commerce existant n'est réaffecté.

Deux sélections de commerce par défaut qui ne passaient pas par ce helper ont été alignées :

- `backend/app/services/conversation_service.py`, lors de la résolution d'un marchand WhatsApp ;
- `backend/app/api/routes/whatsapp_status.py`, lors de la génération d'un code de liaison sans `business_id`.

Ces deux endroits sélectionnaient auparavant `ORDER BY created_at ASC` sans départage. Leur comportement reste le même pour un commerce unique ; seul le cas d'égalité devient déterministe.

---

## 4. Tests d'isolation ajoutés

Fichier : `backend/app/tests/test_phase16_multi_tenant_isolation.py` — **7 tests**.

| Test | Ce qu'il prouve |
|---|---|
| `test_collection_routes_only_return_the_authenticated_business` | Les listes transactions, ventes, catégories, produits et conversations ne retournent que le commerce A. Un filtre `category_id` du commerce B ne contourne pas le scoping. |
| `test_explicit_foreign_business_filter_is_indistinguishable_from_missing` | Un `business_id` étranger et un identifiant inexistant produisent exactement le même 404, y compris sur les rapports, clôtures, comptes, créances, clients et analyses IA. |
| `test_direct_identifiers_from_another_business_are_blocked` | Les accès directs à une transaction, une vente, une créance, une conversation, un compte et une clôture du commerce B retournent 404 pour A. |
| `test_creation_and_mutation_cannot_target_another_business` | Les créations de transaction/catégorie/vente et les corrections/annulations ciblant B sont refusées sans écriture. |
| `test_default_business_is_the_oldest_and_selection_is_stable` | Le commerce le plus ancien est sélectionné par défaut ; l'ordre est stable entre deux appels. |
| `test_default_business_ties_use_stable_identifier_order` | À date de création égale, l'ordre est départagé par l'identifiant, pas par le plan SQL. |
| `test_scope_helper_refuses_an_unscoped_query_without_business` | Sans commerce possédé, le helper retourne `None` au lieu de laisser passer une requête globale. |

Les tests utilisent deux utilisateurs réellement enregistrés, deux commerces et des données créées par les routes publiques autant que possible. Les créances sont insérées directement en base pour isoler le cas de l'accès direct.

---

## 5. Compatibilité et non-régression

- Les noms et types des paramètres de requête sont inchangés.
- Les permissions RBAC des routes sont inchangées.
- Les tris existants sont conservés.
- Les réponses 404 pour commerce absent et commerce non autorisé restent identiques.
- Les listes sans commerce possédé continuent de retourner `[]`.
- Aucune migration, aucun modèle et aucun schéma de réponse n'a été modifié.

Tests exécutés après les changements :

- fichier d'isolation seul : **7 passed** ;
- sous-ensemble routes, sécurité, catalogues, ventes, réconciliations, créances, IA et isolation : **96 passed** ;
- WhatsApp, onboarding, conversations et isolation : **78 passed, 1 skipped** (le skip est le test de course réservé à PostgreSQL) ;
- suite backend complète : **702 passed, 17 skipped**.

---

## 6. Limites restantes

1. **Les listes mono-commerce ne sont pas devenues des agrégats multi-commerces.** C'est volontaire : les transformer changerait le contrat de `/api/financial-accounts`, `/api/reconciliations`, `/api/receivables`, etc.
2. **Certains accès directs parcourent les commerces possédés un par un** (`receivables`, `reconciliations/{id}`, `ai/analyses/{id}`). Le nombre de commerces est faible et la boucle ne sort jamais du périmètre possédé, mais ce n'est pas une requête unique.
3. **Aucune pagination n'a été ajoutée** aux listes qui n'en avaient pas. La mission conserve les contrats existants ; ajouter une pagination serait une évolution fonctionnelle séparée.
4. **Les tests d'isolation sont applicatifs**, pas des tests de charge ou de sécurité réseau. Ils vérifient le comportement des routes avec deux propriétaires, pas la résistance à une attaque par force brute.
5. **Les routes administratives restent globales par conception.** Une compromission d'un compte administrateur n'est pas couverte par ce scoping marchand ; elle relève du RBAC et de l'audit administrateur.

---

## 7. Fichiers modifiés pour ce lot

- `backend/app/services/authorization_service.py`
- `backend/app/api/routes/categories.py`
- `backend/app/api/routes/products.py`
- `backend/app/api/routes/sales.py`
- `backend/app/api/routes/transactions.py`
- `backend/app/api/routes/pending_confirmations.py`
- `backend/app/api/routes/conversations.py`
- `backend/app/api/routes/audit.py`
- `backend/app/services/conversation_service.py`
- `backend/app/api/routes/whatsapp_status.py`
- `backend/app/tests/test_phase16_multi_tenant_isolation.py` (nouveau)

Des modifications sans rapport avec cette mission étaient déjà présentes dans l'arbre de travail (routes administratives, corrections/annulations de transactions, support, etc.). Elles n'ont pas été incluses dans ce lot et ne sont pas revendiquées ici.
