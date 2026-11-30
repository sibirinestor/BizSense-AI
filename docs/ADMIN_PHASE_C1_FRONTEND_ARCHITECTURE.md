# Phase C1 — Architecture frontend de l’administration BizSense AI

**Date :** 2026-11-26  
**Mode :** analyse et conception READ-ONLY. Aucun fichier source, test, configuration ou migration n’a été modifié.

## 1. État actuel du frontend

Le frontend est une SPA React/Vite monolithique avec une seule entrée `src/main.jsx` et un seul composant racine `src/App.jsx`.

- `src/App.jsx:152-158` monte `StoreProvider` puis `AppGate`.
- `AppGate` (`src/App.jsx:128-150`) ne connaît que trois états : `BootSplash`, landing/auth, espace marchand.
- Le routage est **hash-only** (`src/lib/router.jsx:17-51`) : `parseHash()` lit `window.location.hash`, vérifie que la valeur est une clé exacte de `ROUTES` (`src/lib/router.jsx:5-15`), sinon retombe sur `/`.
- L’espace marchand utilise `AppShell.jsx` + 9 pages chargées en `lazy()` (`src/App.jsx:10-30`).
- Aucune notion d’`admin`, de `permission`, de `role` RBAC ou de `superuser` n’existe dans `src/`, `public/` ou `index.html`. Le seul `user.role` frontend est le libellé figé `'Propriétaire'` (`src/lib/store.jsx:799`, `src/components/AppShell.jsx:252`, `src/data/demo.js:27`).
- `user.role` renvoyé par `/api/auth/me` (`backend/app/schemas/auth.py:77-95`) n’est jamais consommé par le frontend.

**Conséquence directe :** une URL `/admin/login` ou `#/admin/login` est aujourd’hui résolue en `/` → landing si anonyme, dashboard marchand si authentifié. Il faut donc un gate et un routeur indépendants.

## 2. Stack technique existante

| Élément | Version / fait |
|---|---|
| React / ReactDOM | 18.3.1 |
| Vite | 5.4.21 (`@vitejs/plugin-react` 4.7.0) |
| Type de module | ESM (`"type": "module"`) |
| Scripts | `dev`, `build`, `preview`, `test: node --test src/lib/__tests__/*.test.js` |
| Dépendances | React, ReactDOM uniquement |
| Dev dépendances | Vite, plugin React uniquement |
| Routeur | Aucun (implémentation maison dans `src/lib/router.jsx`) |
| State | Aucun (contexte React maison dans `src/lib/store.jsx`) |
| Styles | CSS natif, tokens dans `src/styles/tokens.css` |
| Tests | `node:test`, 38 tests, 3 fichiers, aucun DOM/jsdom/e2e |
| Build | `npm run build` → `dist/`, assets absolus `/assets/...` |

Aucune migration technologique n’est nécessaire : l’architecture existante peut accueillir l’administration sans nouvelle dépendance.

## 3. Architecture actuelle des routes

### 3.1 Routeur marchand

- `ROUTES` : `/`, `/transactions`, `/credits`, `/rapprochement`, `/analyses`, `/rapports`, `/whatsapp`, `/catalogue`, `/parametres`.
- `parseHash()` : `hash.replace(/^#/,'')`, split sur `?`, path accepté uniquement s’il est dans `ROUTES`, sinon `/`.
- `navigate(to)` : écrit `window.location.hash`, scroll en haut. Aucun `pushState`, aucun `popstate`.
- `readPublicView()` (`src/App.jsx:38-46`) : `#connexion` → Auth, `#accueil` → Landing, `?verify_token` / `?reset_token` → Auth, sinon Landing.

### 3.2 Points d’attention pour `/admin/*`

| URL | Comportement actuel |
|---|---|
| `/admin/login` | `parseHash()` voit un hash vide → `/` → Overview si authentifié, Landing sinon |
| `/#/admin/login` | path inconnu → `/` → Overview/Landing |
| `navigate('/admin/dashboard')` | écrit le hash, aucun changement de pathname |

### 3.3 Contrainte de déploiement

- Render (`render.yaml:92-105`) déclare un site statique `bizsense-web` avec `routes: [{type: rewrite, source: /*, destination: /index.html}]` : les deep links `/admin/...` sont donc servis par `index.html`.
- Le frontend public est aussi déployé sur Cloudflare Pages (`functions/api/[[path]].js`), mais **aucun `_redirects`, `404.html` ou `wrangler.toml` n’existe** : les deep links `/admin/...` peuvent renvoyer 404 sur Pages tant qu’une règle SPA n’est pas ajoutée.
- `VITE_API_URL` est injecté au build (`render.yaml:98-101`). Sans cette variable sur Pages, `resolveBaseUrl()` (`src/lib/apiClient.js:9-23`) retombe sur `http://127.0.0.1:8000` pour un domaine `pages.dev`. Deux options : définir `VITE_API_URL` au build, ou utiliser `VITE_API_URL=/api` pour passer par le proxy Cloudflare existant.

Ces deux points sont des **prérequis C2**, pas des refactorisations.

## 4. Inventaire des endpoints admin réellement disponibles

Tous les chemins ci-dessous existent dans `backend/app/api/routes/admin_*.py` et sont enregistrés dans `backend/app/main.py:171-199`.

| Méthode | Endpoint | Permission | Lecture / écriture | Particularités |
|---|---|---|---|---|
| POST | `/api/admin/auth/login` | Public | Écrit audit | 401 générique ; token `admin_access` |
| POST | `/api/admin/auth/logout` | Auth admin | Écrit | Incrémente `admin_token_version` |
| GET | `/api/admin/auth/me` | Auth admin | Lecture | `{id,email,display_name,role,is_active,permissions[]}` |
| GET | `/api/admin/dashboard` | `admin:dashboard:read` | Lecture | `totals` + `series`, données réelles |
| GET | `/api/admin/merchants` | `admin:user:read` | Lecture | `search` = e-mail, nom, commerce (pas téléphone) ; `status`, dates, pagination |
| GET | `/api/admin/merchants/{id}` | `admin:user:read` | Lecture | + businesses, identités masquées |
| PATCH | `/api/admin/merchants/{id}/status` | `admin:user:write` | Écriture | `status` + `reason` obligatoire |
| PATCH | `/api/admin/merchants/{id}` | `admin:user:write` | Écriture | `display_name`, `preferred_locale` uniquement |
| GET | `/api/admin/merchants/{id}/security-events` | `admin:user:read` | Lecture | Audit où l’utilisateur est acteur |
| GET | `/api/admin/merchants/{id}/phone` | `admin:pii:phone:read` | Lecture + audit | `reason` strict ; numéros complets ; 403/422 |
| GET | `/api/admin/merchants/{id}/admin-actions` | `admin:user:read` | Lecture | Audit `admin.*` sur la cible |
| GET | `/api/admin/businesses` | `admin:business:read` | Lecture | `search`, `city`, pagination |
| GET | `/api/admin/businesses/{id}` | `admin:business:read` | Lecture | + `owner_role` |
| GET | `/api/admin/businesses/{id}/phone` | `admin:pii:phone:read` | Lecture + audit | `reason` strict |
| GET | `/api/admin/transactions` | `admin:transaction:read` | Lecture | `type`/`type_filter`, `status`/`status_filter`, `channel`, dates, pagination |
| GET | `/api/admin/transactions/{id}` | `admin:transaction:read` | Lecture | Détail |
| GET | `/api/admin/whatsapp/status` | `admin:whatsapp:read` | Lecture | Identifiants masqués, compteurs, `note` |
| GET | `/api/admin/whatsapp/conversations` | `admin:whatsapp:read` | Lecture | Métadonnées, `participant` masqué |
| GET | `/api/admin/whatsapp/conversations/{id}` | `admin:conversation:read` | Lecture + audit | `reason` strict, corps rédigé, SUPER_ADMIN uniquement |
| GET | `/api/admin/integrations` | `admin:integration:read` | Lecture | `configured_unverified`, pas d’appel externe |
| GET | `/api/admin/audit-logs` | `admin:audit:read` | Lecture | Filtres action/acteur/type/statut/dates, métadonnées nettoyées |
| GET | `/api/admin/roles` | `admin:role:manage` | Lecture | Rôles + listes délégables / non délégables |
| GET | `/api/admin/roles/admins` | `admin:role:manage` | Lecture | Liste des comptes plateforme |
| POST | `/api/admin/roles/admins` | `admin:role:manage` | Écriture | `admin`/`support` seulement ; `super_admin` refusé |
| PATCH | `/api/admin/roles/admins/{id}` | `admin:role:manage` | Écriture | Rôle/actif ; protections dernière SUPER_ADMIN, auto-changement |
| POST | `/api/admin/roles/admins/{id}/revoke-sessions` | `admin:role:manage` | Écriture | Incrémente la version du token |
| PUT | `/api/admin/roles/permissions` | `admin:role:manage` | Écriture | Overrides ; permissions non délégables refusées |
| GET | `/api/admin/roles/permissions` | `admin:role:manage` | Lecture | Lignes d’override |
| GET | `/api/admin/settings` | `admin:settings:read` | Lecture | 9 clés autorisées, `note` secrets hors API |
| PATCH | `/api/admin/settings` | `admin:settings:write` | Écriture | Whitelist + typage ; audit |

Aucun endpoint ne permet de supprimer un compte, une transaction ou un journal. Aucun endpoint n’expose de token, mot de passe, code OTP ou secret.

## 5. Architecture cible

### 5.1 Principe

Un **sous-arbre applicatif indépendant** `src/admin/` est monté uniquement lorsque `window.location.pathname.startsWith('/admin')`. Le flux marchand reste inchangé pour toutes les autres URLs.

```mermaid
flowchart LR
  B[ navigateur ] --> G{ pathname commence par /admin ? }
  G -- oui --> AA[ AdminApp ]
  G -- non --> A[ App marchande existante ]
  AA --> AR[ AdminRouter pathname ]
  AA --> AAuth[ AdminAuthProvider ]
  AA --> AShell[ AdminShell ]
  AR --> AP[ Pages admin ]
  AAuth --> AAPI[ adminApi + bizsense.admin.token ]
  AAPI --> BE[ /api/admin/* ]
  A --> Store[ StoreProvider marchand ]
  Store --> API[ api.js + bizsense.auth.token ]
  API --> BE2[ /api/* marchand ]
```

### 5.2 Gate racine

Modification minimale de `src/App.jsx` :

```jsx
export default function App() {
  if (window.location.pathname.startsWith('/admin')) {
    return <AdminApp />
  }
  return (
    <StoreProvider>
      <AppGate />
    </StoreProvider>
  )
}
```

Le debug autorisé dans cette phase : ce gate est la seule modification de `App.jsx` prévue ; aucune logique marchande n’est déplacée.

### 5.3 Routeur admin

- `src/admin/AdminRouter.jsx` : routeur pathname avec `history.pushState` + `popstate`.
- Table de routes dans `src/admin/adminRoutes.js`, avec pour chaque route `{path, component, permission}`.
- `navigate(to)` conserve la query string pour les filtres de liste.
- `/admin/login` est publique ; toutes les autres routes passent par `AdminGuard`.
- 404 admin → `AdminNotFound`, 403 → `AdminForbidden`.

Routes :

| Path | Page |
|---|---|
| `/admin/login` | `AdminLogin` |
| `/admin/dashboard` | `AdminDashboard` |
| `/admin/merchants` | `AdminMerchants` |
| `/admin/merchants/:id` | `AdminMerchantDetail` |
| `/admin/businesses` | `AdminBusinesses` |
| `/admin/businesses/:id` | `AdminBusinessDetail` |
| `/admin/transactions` | `AdminTransactions` |
| `/admin/transactions/:id` | `AdminTransactionDetail` |
| `/admin/whatsapp` | `AdminWhatsApp` |
| `/admin/integrations` | `AdminIntegrations` |
| `/admin/audit-logs` | `AdminAuditLogs` |
| `/admin/roles` | `AdminRoles` |
| `/admin/settings` | `AdminSettings` |

Le paramètre de route `:id` est comparé aux paramètres du backend (`user_id`, `business_id`, `transaction_id`, `conversation_id`).

## 6. Arborescence frontend proposée

```text
src/admin/
  AdminApp.jsx
  AdminRouter.jsx
  adminRoutes.js
  components/
    AdminShell.jsx
    AdminGuard.jsx
    AdminToasts.jsx
    AdminStatCard.jsx
    AdminTable.jsx
    AdminFilters.jsx
    AdminReasonModal.jsx
    AdminConfirmModal.jsx
    AdminStateViews.jsx
    AdminKeyValueList.jsx
  context/
    AdminAuthContext.jsx
  hooks/
    useAdminApi.js
    useAdminResource.js
    useAdminQueryParams.js
  lib/
    adminApi.js
    adminPermissions.js
    adminFormat.js
  pages/
    AdminLogin.jsx
    AdminDashboard.jsx
    AdminMerchants.jsx
    AdminMerchantDetail.jsx
    AdminBusinesses.jsx
    AdminBusinessDetail.jsx
    AdminTransactions.jsx
    AdminTransactionDetail.jsx
    AdminWhatsApp.jsx
    AdminIntegrations.jsx
    AdminAuditLogs.jsx
    AdminRoles.jsx
    AdminSettings.jsx
    AdminForbidden.jsx
    AdminNotFound.jsx
  styles/
    admin.css
  __tests__/
    adminRouter.test.js
    adminPermissions.test.js
    adminReason.test.js
```

Fichiers existants concernés : `src/App.jsx` (gate), `src/main.jsx` (import de `admin.css`), éventuellement `package.json` (script de test élargi au glob `src/admin/__tests__/*.test.js`). Aucun composant marchand n’est réécrit.

## 7. Parcours utilisateur

1. Visite `/admin/dashboard` sans session → redirection vers `/admin/login?next=/admin/dashboard`.
2. Login : e-mail + mot de passe → `POST /api/admin/auth/login`.
3. Token `admin_access` stocké dans `bizsense.admin.token` → `GET /api/admin/auth/me` pour obtenir `role` et `permissions`.
4. `AdminGuard` autorise la route si la permission requise est présente dans `/me`, sinon `AdminForbidden`.
5.Navigation latérale par groupes : **Supervision** (dashboard, commerçants, commerces, transactions), **Opérations** (WhatsApp, intégrations), **Sécurité** (audit, rôles, paramètres).
6. Actions sensibles :
   - suspension → modale avec motif obligatoire puis `PATCH .../status` ;
   - numéro complet → modale `AdminReasonModal` (motif ≥15 caractères utiles) puis `GET .../phone` ; le numéro n’est affiché que dans la modale et n’est pas mis en cache ;
   - lecture conversation → même motif strict, réservé à SUPER_ADMIN ; contenu rédigé par le backend ;
   - révocation de sessions / changement de rôle / override / paramètre → `AdminConfirmModal`.
7. 401 backend → nettoyage du token admin et retour login. 403 → écran « accès refusé » sans détails internes.
8. Logout → `POST /api/admin/auth/logout`, purge du token local, retour login.

```mermaid
sequenceDiagram
  participant U as Administrateur
  participant F as AdminApp
  participant A as adminApi
  participant B as Backend /api/admin
  U->>F: /admin/login + identifiants
  F->>A: POST /auth/login
  A->>B: email/password
  B-->>A: admin_access + expires_in
  A-->>F: token stocké bizsense.admin.token
  F->>A: GET /auth/me
  A->>B: Bearer admin_access
  B-->>F: role + permissions
  F->>F: AdminGuard + navigation filtrée
  U->>F: action sensible
  F->>U: modale motif/confirmation
  F->>A: requête avec reason
  A->>B: Bearer + reason
  B-->>F: données ou audit denied
```

## 8. Matrice des permissions

Le backend est l’autorité absolue. Le frontend utilise `permissions[]` de `/api/admin/auth/me` uniquement pour masquer les actions et protéger l’UX.

| Section | SUPER_ADMIN | ADMIN | SUPPORT | MERCHANT_OWNER |
|---|---|---|---|---|
| Connexion admin | ✅ | ✅ | ✅ | ❌ (401 générique) |
| Dashboard | Lecture | Lecture | Lecture | ❌ |
| Commerçants — liste/fiche | Lecture | Lecture | Lecture | ❌ |
| Commerçants — suspension/réactivation | ✅ avec motif | ✅ avec motif | ❌ | ❌ |
| Commerçants — profil non sensible | ✅ | ✅ | ❌ | ❌ |
| Commerçants — numéros complets | ✅ avec motif + audit | ❌ | ❌ | ❌ |
| Commerces — liste/fiche | Lecture | Lecture | Lecture | ❌ |
| Commerces — numéros complets | ✅ avec motif + audit | ❌ | ❌ | ❌ |
| Transactions — liste/fiche | Lecture | Lecture | ❌ | ❌ |
| Transactions — modification | ❌ (aucune route) | ❌ | ❌ | ❌ |
| WhatsApp — statut/conversations (métadonnées) | Lecture | Lecture | Lecture | ❌ |
| WhatsApp — contenu des messages | ✅ avec motif + audit | ❌ | ❌ | ❌ |
| Intégrations | Lecture | Lecture | Lecture | ❌ |
| Journaux d’audit | Lecture | Lecture | ❌ | ❌ |
| Rôles / admins / overrides | Lecture + écriture | ❌ | ❌ | ❌ |
| Paramètres plateforme | Lecture + écriture | ❌ | ❌ | ❌ |

Permissions non délégables à afficher comme verrouillées dans l’UI : `admin:role:manage`, `admin:settings:write`, `admin:pii:phone:read`, `admin:conversation:read`. Elles sont fournies par `GET /api/admin/roles` (`non_delegable_admin_permissions`).

Aucune suppression n’est proposée : aucun endpoint admin ne supprime de donnée.

## 9. Architecture d’authentification

- **Token dédié** : `bizsense.admin.token`, jamais `bizsense.auth.token`.
- **Type** : `admin_access`, vérifié par le backend ; un token marchand ne peut pas accéder à l’admin et inversement.
- **Claims** : `sub`, `exp`, `iat`, `type`, `ver`, `jti`, `pwd`. Le frontend ne décode pas le token pour prendre de décision de sécurité ; il utilise `/me`.
- **401** : `createApiClient.onUnauthorized` propre à l’admin → clear token + reset état + redirection login.
- **403** : `ApiError.status === 403` → `AdminForbidden`, message générique, aucun permettre de contournement.
- **Révocation** : logout backend incrémente `admin_token_version` ; toute requête avec `ver` obsolète renvoie 401 « Administrative session revoked ».
- **Expiration** : `expires_in` renvoyé en secondes ; le frontend peut afficher une session expirée mais ne doit pas transformer le JWT local en autorité.
- **Stockage** : `localStorage` reste la seule option compatible sans modifier le backend (pas de cookie httpOnly côté API). Risque documenté ; atténuations : clé séparée, aucun token dans URL/logs/state global, purge au logout, pas de persistance des numéros complets. Une migration vers cookies httpOnly nécessiterait une évolution backend hors périmètre C.

## 10. Stratégie de gestion des données

- Un `adminApi` construit avec `createApiClient({baseUrl, getToken: readAdminToken, onUnauthorized})` (`src/lib/apiClient.js:119-191`) ; aucun appel à `src/lib/api.js`.
- `useAdminResource(endpoint, {params, deps})` : état `{data, loading, error}`, rechargement manuel, `AbortController` si simple à intégrer, aucune bibliothèque de data-fetching.
- Filtres de liste synchronisés avec la query string via `useAdminQueryParams`, pour rendre les URLs partageables et respecter `page`/`page_size`.
- Tables : `page`, `page_size`, `total`, `pages` fournis par le backend ; `page_size` plafonné à 100 côté backend, l’UI propose 25/50/100.
- Formats : `adminFormat.js` réutilise `formatNumber`/`formatDate` de `src/lib/format.js` ; montants FCFA sans recalcul côté client.
- Erreurs : `ApiError.data.detail` est affiché tel quel car déjà traduit en français par `apiClient.js:66-91` ; aucun `console.log` de token ou payload sensible.
- Aucune donnée fictive : si une métrique est absente, afficher « indisponible » ou 0 réel tel que fourni par le backend.

## 11. Direction UI/UX

Identité admin distincte mais cohérente :

- Fond blanc cassé / crème very light (`--admin-bg:#f7f6f2`), surface blanche, vert profond `#0d4a3e` comme primaire, lime `#d9f65e` en accent rare (badges, actions principales), texte `--ink`.
- Typographie : `Plus Jakarta Sans` pour l’UI, `Prompt` pour les titres de page. Espacement compact, filets fins, rayons 12–14 px, pas de dégradé décoratif.
- Sidebar fixe 248 px, groupes de navigation, badge de rôle en bas, indicateur de session. Topbar avec fil d’Ariane, recherche globale non prioritaire, menu profil.
- Tableaux denses mais lisibles : colonnes triables non promises si le backend ne trie pas, pagination en bas, états vides explicites, skeleton pendant chargement.
- Cartes statistiques sobres : label capitalisé, nombre Prompt, pied de carte discret. Aucune graphique inventé : les `series` du dashboard sont de simples barres issues des 7 jours backend.
- Mobile/tablette : sidebar en tiroir, cartes empilées, tableaux avec scroll horizontal, actions sensibles en bas de fiche.
- Accessibilité : focus visible, `aria-label` sur icônes, modales avec piège de focus (réutiliser le pattern de `ui.jsx:104-163`), contraste AA, reduced-motion.
- Réutilisation : `tokens.css`, primitives de `base.css`, `Icon`, `PageHeader`, `Stat`, `Segmented`, `SearchField`, `Toggle`, `Modal`, `EmptyState`, `Skeleton`, `Pagination`, `Popover`, `MoneyChart`. `Toasts` doit être remplacé par `AdminToasts` car `ui.jsx:168` dépend de `useStore()`.

## 12. Composants nécessaires

| Composant | Responsabilité |
|---|---|
| `AdminShell` | Sidebar + topbar + slot + toasts + état mobile |
| `AdminGuard` | Vérifie `/me` et la permission de route ; gère 401/403 |
| `AdminRouter` | Navigation pathname, query params, 404 |
| `AdminToasts` | Notifications discrètes sans `useStore` |
| `AdminTable` | Table générique avec colonnes déclaratives et état vide |
| `AdminFilters` | Champs de filtres + reset + synchronisation URL |
| `AdminStatCard` | Carte KPI sobre |
| `AdminReasonModal` | Motif PII/conversation avec validation locale identique au backend |
| `AdminConfirmModal` | Confirmation des actions sensibles |
| `AdminStateViews` | Loading, empty, error, forbidden |
| `AdminKeyValueList` | Détails fiche commerçant/commerce/transaction |

Aucun de ces composants ne doit importer `src/lib/store.jsx`, `AppShell.jsx`, `modals.jsx` ou `Archived.jsx`.

## 13. Stratégie de tests

- Conserver les 38 tests existants verts.
- Ajouter des tests purs `node:test` dans `src/admin/__tests__` :
  - `adminRouter.test.js` : parsing de `/admin/*`, query params, fallback 404 ;
  - `adminPermissions.test.js` : correspondance rôle → sections, permissions non délégables masquées ;
  - `adminReason.test.js` : strip, longueur ≥15, placeholders, répétitions — miroir de `clean_reason()` backend ;
  - `adminApi.test.js` : clé de token séparée, 401 handler, messages d’erreur.
- Étendre le script `test` au glob `src/admin/__tests__/*.test.js` en C2 ; aucune nouvelle dépendance.
- Pas de tests composant/DOM dans un premier temps (aucun jsdom présent). Un e2e Playwright pourrait être ajouté plus tard uniquement si le besoin est justifié.
- Validation manuelle C7 : matrix des rôles, deep links `/admin/*`, mobile, 401/403, modales de motif, logout, révocation.

## 14. Risques techniques

| Risque | Impact | Mitigation / phase |
|---|---|---|
| Deep links `/admin/*` sur Cloudflare Pages | 404 avant chargement de l’SPA | Ajouter `public/_redirects` (`/* /index.html 200`) en C2 ; Render possède déjà la rewrite |
| `VITE_API_URL` absent sur Pages | Appel vers `127.0.0.1:8000` | Définir la variable au build ou `VITE_API_URL=/api` pour le proxy Cloudflare |
| Token dans `localStorage` | Vol de session XSS | Clé dédiée, purge au logout, pas de token en URL/logs ; cookies httpOnly nécessiterait backend |
| Permissions côté client | Faux sentiment de sécurité | Backend autorité ; UI masque seulement |
| Numéros complets en cache | Fuite PII | Modale éphémère, audit serveur, aucun state global |
| Corps conversation | Données privées | Réservé SUPER_ADMIN, `reason`, rédaction backend |
| `backend_api` marqué `available` | Statut trompeur | Afficher le statut brut et la `note` backend ; ne pas inventer de check |
| Rate limiting admin en mémoire (P2 backend) | Multi-workers | Risque production documenté, hors C1/C2 |
| 2FA absente | Session admin vulnérable | Reporté en B2 par décision validée ; ne pas afficher comme disponible |

## 15. Plan de réalisation

| Phase | Contenu | Gate |
|---|---|---|
| **C2** | Gate `App.jsx`, import `admin.css`, `AdminApp`, `AdminRouter`, `adminApi`, token store, `AdminAuthContext`, login/logout/me, `AdminGuard`, `_redirects` si Pages, tests admin purs | `npm test`, `npm run build`, login/401/403 manuels |
| **C3** | `AdminShell`, navigation, `AdminToasts`, `AdminDashboard`, cartes et séries réelles, responsive | Revue UI desktop/tablette/mobile |
| **C4** | Commerçants et commerces (listes, fiches, filtres, suspension, PII modale), transactions (liste/fiche, filtres, pagination) | Tests RBAC + PII + filtres |
| **C5** | WhatsApp (statut, conversations, motif), intégrations (statuts non vérifiés) | Audit des accès conversation |
| **C6** | Audit logs, rôles/permissions (non délégables), paramètres whitelist, confirmations | Test last SUPER_ADMIN et overrides |
| **C7** | Sécurité frontend, tests complets, build, documentation, revue finale | Autorisation avant déploiement |

Ajuster si l’inspection C2 révèle un meilleur découpage ; ne jamais traverser plusieurs phases dans une seule modification massive.

## Fichiers concernés par C2

- `src/App.jsx` — gate `/admin`.
- `src/main.jsx` — import `src/admin/styles/admin.css`.
- `src/admin/AdminApp.jsx`, `AdminRouter.jsx`, `adminRoutes.js`.
- `src/admin/lib/adminApi.js`, `adminPermissions.js`, `adminFormat.js`.
- `src/admin/context/AdminAuthContext.jsx`.
- `src/admin/components/AdminShell.jsx`, `AdminGuard.jsx`, `AdminToasts.jsx`, `AdminStateViews.jsx`.
- `src/admin/pages/AdminLogin.jsx`, `AdminForbidden.jsx`, `AdminNotFound.jsx`.
- `src/admin/styles/admin.css`.
- `src/admin/__tests__/*.test.js`.
- `public/_redirects` — si nécessaire pour Cloudflare Pages.
- `package.json` — élargissement du script de test.

## Conclusion

Le frontend existant suffit : React 18, Vite, contexte natif, primitives CSS et composants UI propres permettent une administration professionnelle sans dépendance supplémentaire. La condition de succès est l’isolation stricte du sous-arbre `src/admin/`, du token `bizsense.admin.token` et du routeur pathname, avec le backend comme seule autorité. Ce document ne lance pas la Phase C2.
