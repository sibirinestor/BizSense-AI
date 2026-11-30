# Phase C4 — Audit de la gestion des commerçants

**Date :** 26 novembre 2026  \
**Mode :** AUDIT READ-ONLY. Aucun fichier source, test ou configuration n’a été modifié pendant cet audit.  \
**Périmètre :** backend `/api/admin/merchants`, frontend `src/admin/`, tests backend/frontend/E2E existants.

---

## 1. État réel du backend

### 1.1 Fichiers inspectés
- `backend/app/api/routes/admin_merchants.py`
- `backend/app/api/deps.py`, `backend/app/core/rbac.py`, `backend/app/core/security.py`
- `backend/app/services/admin_permission_service.py`, `admin_pii.py`, `admin_query_service.py`, `audit_service.py`
- `backend/app/models/merchant.py`, `backend/app/models/audit.py`
- `backend/app/api/routes/admin_auth.py`, `backend/app/main.py`
- Tests : `test_admin_supervision.py`, `test_admin_b3_pii.py`, `test_admin_b3_escalation.py`, `test_admin_b5_fixes.py`, `test_admin_auth.py`

### 1.2 Enregistrement et contrat
Le routeur est enregistré dans `backend/app/main.py` sous le préfixe `/api/admin/merchants`. Les endpoints n’ont pas de `response_model` Pydantic : les réponses sont des dictionnaires construits explicitement (`_merchant_dict`). Les seuls modèles de requête sont `MerchantStatusRequest` et `MerchantProfileRequest` avec `extra="forbid"`.

`GET /api/admin/auth/me` renvoie `permissions[]` triées, calculées via `effective_permissions()` ; les permissions non délégables ne peuvent pas être obtenues par override. Le token admin porte `type=admin_access`, `ver`, `jti`, et `get_current_admin_user` refuse un token marchand, un compte inactif et une version obsolète.

---

## 2. Matrice endpoints / permissions

| Endpoint | Permission | Paramètres / corps | Réponse réelle (champs clés) | Erreurs | Effets de bord | Audit |
|---|---|---|---|---|---|---|
| `GET /api/admin/merchants` | `admin:user:read` | `search`, `status` (`active\|suspended`), `date_from`, `date_to`, `page`, `page_size` | `items[]` + `pagination{page,page_size,total,pages}` | 401, 403 (+ `admin.rbac.denied`), 422 si date invalide | Aucun | Aucun en succès |
| `GET /api/admin/merchants/{id}` | `admin:user:read` | `user_id` path | Idem + `businesses[]`, `whatsapp_identities[]` masqués | 401, 403, 404 (`Merchant not found`) | Aucun | Aucun |
| `PATCH /api/admin/merchants/{id}/status` | `admin:user:write` | `{status:"active"\|"suspended", reason:3..500}` | Marchand mis à jour | 401, 403, 404, 422 | `is_active` modifié ; `admin_token_version += 1` ; `db.commit()` | `admin.merchant.status_changed` (metadata `status`, `reason`) |
| `PATCH /api/admin/merchants/{id}` | `admin:user:write` | `{display_name?, preferred_locale?}` | Marchand mis à jour | 401, 403, 404, 422, 400 (`No allowed field to update`) | Champs autorisés seulement ; `db.commit()` | `admin.merchant.profile_updated` (metadata `fields` triés) |
| `GET /api/admin/merchants/{id}/security-events` | `admin:user:read` | `page`, `page_size` | `items[]` + pagination ; champs `id,action,resource_type,resource_id,status,created_at` | 401, 403, 404 | Aucun | Aucun |
| `GET /api/admin/merchants/{id}/admin-actions` | `admin:user:read` | `page`, `page_size` | `items[]` + pagination ; champs `id,action,actor_role,status,created_at` | 401, 403 | Aucun | Aucun |
| `GET /api/admin/merchants/{id}/phone` | `get_current_admin_user` **et** `admin:pii:phone:read` | `reason` (query, validé par `clean_reason`) | `{user_id, phone_number, phone_e164, whatsapp_identities[]}` en clair | 401, 403 (+ audit `denied`), 404, 422 | `db.commit()` pour l’audit | `admin.pii.phone.read` avec `status=success\|denied` |

### 2.1 Détails de recherche et de filtres
- `search` : recherche insensible à la casse sur `email`, `display_name` et nom d’un commerce possédé. **Aucune recherche par téléphone** (oracle supprimé en B5).
- `status` : filtre `User.is_active`. Les valeurs inconnues sont silencieusement ignorées (pas d’erreur).
- `date_from` / `date_to` : filtres sur `created_at`, format date ISO.
- `paginate()` borne `page >= 1` et `page_size` à `[1, 100]`. `pagination.pages` vaut au minimum 1.

### 2.2 Champs de `_merchant_dict`
`id`, `email`, `display_name`, `phone_number` (masqué), `phone_e164` (masqué), `phone_verified`, `is_active`, `is_verified`, `role`, `created_at`, `last_activity_at`, `business_count`, `operations_count`. Aucun mot de passe, hash, token, secret ni numéro complet.

`last_activity_at` = `max(Business.updated_at)` du marchand ; `operations_count` = nombre de `Transaction` sur ses commerces. Ce sont des données réelles.

---

## 3. État réel du frontend

### 3.1 Existant réutilisable
- `src/admin/router/adminRoutes.js` : route `/admin/merchants` avec `page:"merchants"`, `permission:"admin:user:read"`, `title:"Commerçants"`, `placeholder:true`.
- `src/admin/lib/adminNavigation.js` : entrée « Commerçants » visible uniquement avec `admin:user:read` ; `breadcrumbForPath()` connaît déjà le libellé.
- `src/admin/auth/AdminAuthContext.jsx` : expose `permissions`, `hasPermission()`, `api`, `status`, `admin`.
- `src/admin/api/adminApi.js` : `get(path, {signal})` authentifié avec `bizsense.admin.token`, AbortSignal, gestion 401 dédiée ; pas encore de méthode métier merchants.
- `src/admin/hooks/useAdminResource.js` : états `idle|loading|ready|error|refreshing`, AbortController, `reload()`.
- `src/admin/components/AdminShell.jsx`, `AdminSidebar`, `AdminHeader`, `AdminBreadcrumbs`, `AdminMobileNavigation`, `AdminUserMenu` : shell complet, responsive validé.
- `src/admin/components/AdminPanelState.jsx`, `AdminStatCard`, `AdminBarChart`, `AdminBreakdown` : primitives d’état et d’affichage.
- CSS `.admin-*` : `.admin-page`, `.admin-card`, `.admin-kv`, `.admin-status-pill`, `.admin-skeleton`, `.admin-btn`, `.admin-field`.

### 3.2 Manquant pour C4
- Page réelle `src/admin/pages/AdminMerchants.jsx` et `AdminMerchantDetail.jsx`.
- Route `/admin/merchants/:id` dans `matchAdminRoute` et `ADMIN_PLACEHOLDER_ROUTES` (à retirer du statut placeholder pour `merchants`).
- `AdminApp.jsx` doit router `page==='merchants'` vers la vraie page au lieu de `AdminPlaceholder`.
- Méthodes adminApi dédiées : `merchants(params)`, `merchant(id)`, `setMerchantStatus(id,{status,reason})`, `updateMerchantProfile(id,payload)`, `merchantSecurityEvents(id,params)`, `merchantAdminActions(id,params)`.
- Hook de query string (`useAdminQueryParams`) pour rendre filtres/pagination partageables.
- Composants table/filtres/pagination : classes `.admin-table*`, `.admin-filter*`, `.admin-pagination*` absentes du CSS.
- Modale de confirmation/justification avec validation miroir du backend (motif ≥ 3 caractères) : aucun composant `.admin-modal*` n’existe.
- Aucun test frontend ni E2E dédié aux commerçants.

### 3.3 Tests frontend existants
| Fichier | Tests | Couverture |
|---|---:|---|
| `adminApi.test.js` | 15 | contrat login, 401/403,429, réseau, signal, endpoints dashboard/intégrations/whatsapp/audit |
| `adminDashboard.test.js` | 7 | validation payload, erreurs, libellés |
| `adminNavigation.test.js` | 7 | groupes, permissions, active, breadcrumb |
| `adminPermissions.test.js` | 4 | rôles et permissions |
| `adminRoutes.test.js` | 7 | routes, query, `next`, placeholders |
| `adminSession.test.js` | 16 | états, courses, login/logout |

Total frontend : **94 tests unitaires réussis** (38 `src/lib` + 56 `src/admin`). E2E C3 final : **57/57**, 3 répétitions, mais aucun scénario merchants.

---

## 4. Fonctionnalités cibles — faisabilité

| # | Fonctionnalité | Faisable avec l’existant ? | Notes |
|---|---|---|---|
| 1 | Liste paginée | Oui | `GET /merchants` + `useAdminResource` ; pagination backend déjà fournie |
| 2 | Recherche et filtres | Oui | `search`, `status`, `date_from`, `date_to` : tous implémentés |
| 3 | Fiche commerçant | Oui | `GET /merchants/{id}` ; route `:id` à ajouter côté frontend |
| 4 | Informations autorisées | Oui | Champs `_merchant_dict` + listes masquées ; ne jamais afficher `phone` en clair |
| 5 | Statut actif/suspendu | Oui | `is_active` + badge `.admin-status-pill--ok/--warn` |
| 6 | Suspension justifiée | Oui | `PATCH /status` avec `reason` ≥ 3 ; UI doit exiger la saisie |
| 7 | Réactivation justifiée | Oui | Même endpoint avec `status:"active"` |
| 8 | Historique d’administration | Oui | `GET /admin-actions` (et `security-events`, mais sémantique différente : acteur = marchand) |
| 9 | Chargement/erreur/vide | Oui | `useAdminResource` + `AdminPanelState` + skeleton existant |
| 10 | Responsive | Oui | shell responsive validé à 390/768/1280/1440 ; à étendre aux tables |
| — | Lecture téléphone complète | **Hors C4** | Endpoint existe mais permission non délégable + motif strict ; ne pas l’ajouter sans décision |
| — | Suppression de compte | **Aucun endpoint** | Ne pas proposer dans C4 |

---

## 5. Risques de sécurité

| Niveau | Risque | Preuve / impact | Traitement recommandé |
|---|---|---|---|
| Élevé | Affichage PII par défaut | Les endpoints liste/fiche renvoient des numéros **masqués** ; la route `/phone` renvoie le clair | C4 n’appelle jamais `/phone` ; n’afficher que les valeurs masquées. Toute évolution PII = décision séparée |
| Moyen | Justification faible pour suspension | `MerchantStatusRequest.reason` : `min_length=3` seulement, contrairement à `clean_reason` (15 caractères utiles) pour les PII | Ne pas modifier le backend en C4 ; prévoir une validation UI plus stricte sans durcir faussement la sécurité serveur |
| Moyen | `admin-actions` sans contrôle de cible | Aucun `db.get(User, user_id)` ni vérification `role == MERCHANT_OWNER` ; requête par `resource_id` arbitraire | Ne pas présenter comme « fiche marchand sûre » ; documenter comme journal d’actions par identifiant. Signaler au backlog backend |
| Moyen | Courses suspension/réactivation | Deux `PATCH /status` concurrents : dernier commit gagne, deux audits success | Désactiver les actions pendant la requête ; gérer l’état `refreshing` ; ne pas promettre de verrou backend |
| Moyen | Effet WhatsApp incomplet | `whatsapp_link_service.consume_link_code()` vérifie `user.is_active`, mais aucun contrôle `is_active` trouvé dans `whatsapp_webhook.py` / `message_processor.py` pour les messages entrants d’une identité existante | Signaler comme risque résiduel à valider côté backend, hors périmètre C4 |
| Faible | `admin_token_version += 1` sur un marchand | Les tokens marchand sont de type `access` et n’utilisent pas `ver` ; l’effet réel de suspension passe par `get_current_active_user` | Ne pas afficher « sessions révoquées » dans l’UI ; dire « accès suspendu » |
| Faible | Filtres invalides | `status` inconnu est ignoré ; `date_from > date_to` renvoie une liste vide | Validation UI et messages neutres ; backend reste autorité |
| Faible | `:id` non validé frontend | ID arbitraire → 404 backend | Afficher « introuvable », pas de détails ; ne pas construire d’URL hors `/admin/` |
| Information | Rôle SUPPORT | Peut lire (`admin:user:read`) mais pas écrire (`admin:user:write` absent) ; ADMIN et SUPER_ADMIN peuvent écrire | Masquer les boutons pour SUPPORT ; backend refuse et journalise toute tentative |

### 5.1 Autorité serveur et IDOR
Tous les endpoints merchants utilisent `require_admin_permission(...)` sauf `/phone` qui combine `get_current_admin_user` et `has_admin_permission(db, admin, admin:pii:phone:read)`. `get_current_admin_user` rejette explicitement `role == merchant_owner`, un compte inactif et une version de token obsolète. Les endpoints qui lisent une fiche ou modifient un statut vérifient l’existence et le rôle `MERCHANT_OWNER` (404 générique). `/admin-actions` fait exception (voir ci-dessus). Aucune suppression n’est exposée.

---

## 6. Tests existants et lacunes

### 6.1 Tests backend existants
- `test_admin_supervision.py` : liste avec recherche, absence de `hashed_password`/`password`, refus marchand, suspension avec motif court rejeté (422) puis accepté.
- `test_admin_b3_pii.py` : ADMIN/SUPPORT ne voient que des numéros masqués ; recherche par téléphone sans oracle ; `/phone` refusé pour SUPPORT avec audit `denied` ; motif valide requis et audit `success` ; données non modifiées.
- `test_admin_b3_escalation.py` : `admin:pii:phone:read` non délégable ; pas d’auto-promotion ni de création de SUPER_ADMIN.
- `test_admin_b5_fixes.py` : suppression de l’oracle téléphone, validation des motifs, non-délégation des conversations.
- `test_admin_auth.py` : token marchand refusé sur route admin et réciproquement ; connexion admin refusée pour un compte marchand.

### 6.2 Lacunes de test
- Aucun test de **réactivation** avec justification et audit.
- Aucun test de filtres `date_from`/`date_to`, ni de borne `page_size > 100`.
- Aucun test de concurrence suspension/réactivation.
- Aucun test sur l’absence de contrôle de cible de `/admin-actions`.
- Aucun test frontend unitaire/E2E pour liste, fiche, filtres, pagination, suspension, réactivation ou histoire d’actions.

---

## 7. Architecture frontend recommandée

### 7.1 Routes
- Conserver `/admin/merchants` (page liste, `admin:user:read`).
- Ajouter `/admin/merchants/:user_id` (page fiche, `admin:user:read`).
- Retirer `merchants` de `ADMIN_PLACEHOLDER_ROUTES` et ajouter un `matchAdminRoute` explicite avec `page:'merchants-detail'` et extraction de l’identifiant.
- `AdminApp` : rendre `AdminMerchants` / `AdminMerchantDetail` dans `AdminShell` sous `AdminProtectedRoute`.

### 7.2 Couches
- `src/admin/lib/adminMerchants.js` (pur) : normalisation payload, libellés de statut, validation locale du motif, formats date/nombre. Tests `node:test`.
- `src/admin/api/adminApi.js` : ajouter les 6 méthodes merchants ; double vérification `typeof id === 'string'` ; query construite avec `URLSearchParams` ; jamais de PII en clair.
- `src/admin/hooks/useAdminQueryParams.js` : synchroniser `search/status/page/page_size/date_from/date_to` avec `location.search` via `navigate()` (pas de `window.location` direct).
- `src/admin/components/` : `AdminTable`, `AdminFilters`, `AdminPagination`, `AdminReasonModal`/`AdminConfirmModal`, `AdminStateViews`. Namespace `.admin-*` strict ; réutiliser `Icon`, tokens CSS et reduced-motion.
- `src/admin/pages/AdminMerchants.jsx`, `AdminMerchantDetail.jsx` : `useAdminResource` + états vides/erreur/chargement ; boutons conditionnés par `hasPermission('admin:user:write')`.

### 7.3 Règles d’affichage
- Statut : `is_active === true` → « Actif » ; sinon « Suspendu ». Ne pas inventer d’autres statuts.
- Téléphones : uniquement les valeurs masquées renvoyées par le backend ; libellé explicite « numéro masqué ».
- Actions : suspension/réactivation uniquement si `admin:user:write` ; motif obligatoire ; bouton désactivé pendant la requête.
- Histoire : distinguer « événements où le marchand est acteur » (`security-events`) et « actions d’administration visant ce compte » (`admin-actions`).

---

## 8. Découpage recommandé de C4

1. **C4.1 — Contrat et routes** : helpers purs + validation payload, méthodes `adminApi`, routes liste/fiche, tests unitaires.
2. **C4.2 — Liste** : tableau paginé, recherche, filtre statut, query string, états chargement/vide/erreur.
3. **C4.3 — Fiche** : identité autorisée, commerces, identités masquées, compteurs réels.
4. **C4.4 — Actions de statut** : modale motif, suspension/réactivation, rafraîchissement après mutation, garde-fou `admin:user:write`, messages d’erreur 403/422/404.
5. **C4.5 — Historique et finition** : `admin-actions`, `security-events`, responsive tables, E2E complet, documentation C4.

---

## 9. Critères d’acceptation vérifiables

- `npm test` ≥ 94 tests, aucun échec ; nouveaux tests C4 inclus.
- `npm run build` réussi avec namespace `.admin-*` sans collision marchande.
- E2E : liste réelle, recherche par e-mail/nom/commerce, filtre statut, pagination, fiche, suspension avec motif, réactivation avec motif, 403 pour SUPPORT sur les actions d’écriture, 404 sur identifiant inconnu.
- Aucun numéro complet ni hash/token visible dans l’UI ou les logs.
- 390 / 768 / 1280 / 1440 px sans débordement horizontal.
- Landing marchande et session marchande inchangées (jetons séparés).
- Aucun appel à `/api/admin/merchants/{id}/phone` dans C4.
- Aucune action de suppression proposée.
- Aucun changement backend, migration, Render, Cloudflare, commit ou déploiement.

---

## 10. Verdict

**PRÊT À IMPLÉMENTER C4**, sous réserve de respecter les limites suivantes : pas de lecture PII, pas de suppression de compte, pas de modification backend pendant la phase. Les API nécessaires existent et sont protégées ; le frontend dispose du shell, du routeur, du client admin et des primitives d’état. Les artefacts manquants sont uniquement les pages, helpers, composants de table/filtre/modale et tests C4.

Points à porter au backlog (sans correction pendant cet audit) : validation faible du motif de statut, absence de contrôle de cible sur `/admin-actions`, absence de garde `is_active` prouvée sur le traitement webhook entrant, concurrence suspension/réactivation.

**État Git :** branche `dev`, HEAD `0b263749a8347fd7d9be6af2271b3c1e6f17274a`, 142 entrées `git status --short --untracked-files=all`. Aucun fichier modifié ni créé par cet audit hormis le présent rapport. Aucun commit, push ou déploiement. C5 non commencée.
