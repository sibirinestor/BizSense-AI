# Phase C2 — Fondations frontend et authentification administrateur

**Date** : 26 novembre 2026  
**Branche** : `dev`  
**HEAD** : `0b263749a8347fd7d9be6af2271b3c1e6f17274a`  
**Statut** : implémentée et testée localement, **non commitée, non déployée**.  
**Verdict** : **VALIDABLE POUR C2 SOUS RÉSERVE** des prérequis de déploiement de la section 10.  
**C3** : non commencée, en attente d’une autorisation explicite.

---

## 1. Objet et verdict

### 1.1 Périmètre réalisé

C2 installe uniquement les fondations de l’espace d’administration :

- un sous-arbre frontend isolé `src/admin/` ;
- un routeur `pathname` avec `pushState` / `popstate` ;
- un client API admin dédié ;
- une authentification et un contrôleur de session admin ;
- des routes protégées avec redirections ;
- une page de connexion responsive et accessible ;
- un tableau de bord **placeholder**, sans aucune métrique métier ;
- des tests unitaires et une vérification navigateur réelle.

### 1.2 Ce qui n’a pas été fait

- Aucun endpoint backend créé ou modifié.
- Aucune migration, aucun RBAC, aucun modèle backend modifié.
- Aucun dashboard métier, aucune donnée de commerçant chargée.
- Aucune configuration Render ou Cloudflare modifiée.
- Aucun déploiement, aucun commit, aucun push.
- Aucune donnée de production lue ou écrite.

### 1.3 Statut des preuves

| Élément | Statut |
|---|---|
| Backend FastAPI local + SQLite temporaire | **Live local** |
| Navigateur Chrome réel (CDP), réseau et localStorage réels | **Live local** |
| Build statique servi par `vite preview` | **Live local** |
| Tests unitaires avec `fetch` simulé | **Simulé** |
| Réponses invalides et permissions limitées via interception CDP | **Simulé** |
| Déploiement Render / Cloudflare | **Absent** |
| Dashboard métier | **Absent** — placeholder uniquement |
| Cookie HttpOnly, MFA, réinitialisation de mot de passe | **Absent** |

### 1.4 Verdict

Le code C2 est cohérent avec l’architecture C1, isolé du frontend marchand et couvert par les tests demandés. Aucun défaut P0/P1 de code n’a été relevé dans le périmètre C2.

La validation reste conditionnelle à des prérequis de déploiement non exécutés en C2 : variable `VITE_API_URL`, fallback SPA Cloudflare, CORS exact, en-têtes de sécurité et décision sur le stockage du jeton. Le stockage `localStorage` est accepté pour C2, mais reste un risque XSS documenté.

---

## 2. Décisions d’architecture

Les décisions de la phase C1 sont appliquées sans écart majeur :

1. **Gate admin dans `src/App.jsx`** : si `window.location.pathname` appartient à `/admin/*`, l’application rend `AdminApp` et **ne monte pas** `StoreProvider`. La session marchande n’est donc ni lue ni modifiée par l’administration.
2. **Sous-arbre autonome** : `src/admin/` possède son routeur, son client API, son contexte d’authentification, ses composants et son CSS namespacé `.admin-*`.
3. **Routeur `pathname`** : l’admin n’utilise pas le routeur `hash` marchand. Il s’appuie sur `history.pushState`, `history.replaceState` et `popstate`.
4. **Deux clients API internes** :
   - un client public pour `POST /api/admin/auth/login`, sans en-tête `Authorization` ;
   - un client authentifié pour `/api/admin/auth/me` et `/api/admin/auth/logout`, avec `Bearer` admin.
5. **Contrôleur de session en JavaScript pur** (`adminSession.js`) : testable avec `node --test`, sans React ni jsdom. Le contexte React ne fait que s’abonner à son état.
6. **Permissions côté interface uniquement** : `hasPermission` masque ou protège l’UI. Le backend reste l’autorité pour chaque opération.
7. **Jeton admin dédié** : clé `bizsense.admin.token`, jamais `bizsense.auth.token`.
8. **Aucune nouvelle dépendance UI** : React, les composants et icônes existants, et le CSS du projet sont réutilisés.
9. **Pas de cookie HttpOnly en C2** : le backend ne l’expose pas et C2 ne doit pas le modifier. Le choix est documenté comme risque résiduel.

---

## 3. Fichiers livrés

### 3.1 Nouveaux fichiers `src/admin/` — 23 fichiers, 3 536 lignes

| Groupe | Fichiers | Rôle |
|---|---|---|
| Composition | `AdminApp.jsx` | Providers, routeur, table de routes, titre de document |
| Routeur | `router/adminRoutes.js`, `router/adminRouter.jsx` | Chemins, normalisation, `next` sûr, `pushState`/`popstate` |
| API | `api/adminApi.js` | Client admin, clé de jeton, login/me/logout, gestion 401 |
| Session | `auth/adminSession.js`, `auth/AdminAuthContext.jsx`, `auth/useAdminAuth.js` | Machine d’état, déduplication, courses, contexte React |
| Garde | `components/AdminProtectedRoute.jsx` | Redirections login/403, états chargement/erreur |
| UI | `components/AdminBrand.jsx`, `AdminGate.jsx`, `AdminLink.jsx`, `AdminResultPage.jsx`, `AdminShell.jsx` | Marque, portes de session, liens internes, pages de résultat, coquille |
| Pages | `pages/AdminLogin.jsx`, `AdminDashboard.jsx`, `AdminForbidden.jsx`, `AdminNotFound.jsx` | Connexion, placeholder C2, 403, 404 |
| Permissions | `lib/adminPermissions.js` | Rôles, libellés, vérification UI |
| Styles | `styles/admin.css` | Design system namespacé, responsive, focus, reduced-motion |
| Tests | `__tests__/adminApi.test.js`, `adminSession.test.js`, `adminRoutes.test.js`, `adminPermissions.test.js` | 36 tests unitaires |

### 3.2 Fichiers modifiés

| Fichier | Modification C2 |
|---|---|
| `src/App.jsx` | Gate `isAdminPathname` hors `StoreProvider`, import lazy `AdminApp`, fallback `AdminBoot` |
| `src/main.jsx` | Import global de `src/admin/styles/admin.css` |
| `package.json` | Script `test` étendu aux tests `src/admin/__tests__/*.test.js` |

> `src/App.jsx` contient également, dans le worktree, des modifications antérieures à C2 liées à la landing publique. La contribution C2 se limite au gate admin et à `AdminBoot`. Aucun fichier backend, migration, `render.yaml` ou configuration Cloudflare n’a été modifié par C2.

### 3.3 Livrable de documentation

- `docs/ADMIN_PHASE_C2_IMPLEMENTATION_REPORT.md` (ce document).

---

## 4. Flux d’authentification et de session

### 4.1 Démarrage

1. `App` lit `window.location.pathname`.
2. Si le chemin est `/admin` ou commence par `/admin/`, `AdminApp` est chargé en lazy.
3. `AdminRouterProvider` lit `pathname` + `search` et écoute `popstate`.
4. `AdminAuthProvider` crée le contrôleur, s’y abonne et appelle `start()`.
5. Si aucun jeton admin n’existe : état `anonymous`, aucun appel réseau.
6. Si un jeton existe : état `loading`, puis appel `GET /api/admin/auth/me`.
7. La réponse est normalisée : identifiant, e-mail, nom, rôle, état actif, permissions triées et dédupliquées.
8. Un rôle non admin, un compte désactivé ou une réponse incomplète est refusé.

### 4.2 États

| État | Signification | Rendu |
|---|---|---|
| `loading` | Jeton présent, `/me` en cours | Porte « Vérification de la session » |
| `anonymous` | Aucun jeton valide | Redirection vers `/admin/login` avec `next` |
| `authenticated` | Identité et permissions validées | Route protégée ou redirection 403 |
| `error` | Réseau, serveur ou réponse invalide, jeton conservé | Porte « Session indisponible » avec Réessayer / Se déconnecter |

### 4.3 Connexion

- Le client de connexion ne joint **jamais** d’en-tête `Authorization`.
- L’e-mail est normalisé (`trim` + minuscules) ; le mot de passe n’est pas modifié.
- La réponse doit contenir `access_token` non vide et `token_type === "admin_access"`.
- Un `401` reste un échec d’identifiants générique, jamais un message de session expirée.
- Un `429` est traduit en message de limitation de tentatives.
- Un `403` est traduit en refus d’accès.
- Une réponse hors contrat est rejetée sans stocker de jeton.
- Après stockage, `/me` confirme l’identité et les permissions avant l’ouverture du dashboard.

### 4.4 Expiration, déconnexion et courses

- Tout `401` sur un appel authentifié déclenche `expireSession()` : purge du jeton admin, état `anonymous`, message d’expiration.
- La déconnexion appelle `POST /api/admin/auth/logout` avec le jeton admin, puis purge la session locale même si le réseau échoue.
- Un compteur de génération protège contre les courses login/logout et les réponses tardives.
- Chaque requête authentifiée capture le jeton qu’elle envoie réellement : un `401` tardif sur un ancien jeton ne purge jamais une session plus récente.
- `refreshSession()` déduplique les appels simultanés : une seule requête `/me` pour plusieurs demandes.
- Le contrôleur ne conserve ni n’expose le jeton dans son état public.

### 4.5 Permissions

- `hasPermission(permissions, permission)` vérifie l’appartenance stricte.
- `/admin/dashboard` exige `admin:dashboard:read`.
- Une permission manquante redirige vers `/admin/forbidden`.
- Le frontend ne constitue pas une frontière de sécurité : chaque appel backend devra rester protégé par le RBAC serveur en C3.

---

## 5. Stockage et isolation des jetons

### 5.1 Clé et clients

- Clé admin : **`bizsense.admin.token`**.
- Clé marchande : **`bizsense.auth.token`**.
- Le code de production de `src/admin/` ne lit ni n’écrit la clé marchande.
- Le client public de connexion utilise `getToken: () => null`.
- Le client authentifié lit uniquement le jeton admin et envoie `Authorization: Bearer <admin>`.
- Le stockage reste `localStorage`, car aucun cookie HttpOnly n’est disponible côté backend et C2 ne modifie pas le backend.

### 5.2 Preuves d’isolation

La vérification navigateur a utilisé un **vrai jeton marchand** obtenu par `POST /api/auth/login`, présent dans `bizsense.auth.token` pendant tout le parcours admin :

- connexion admin réussie → jeton marchand inchangé ;
- mauvais mot de passe admin → jeton marchand inchangé ;
- compte marchand refusé sur l’admin → jeton marchand inchangé ;
- expiration serveur du jeton admin → jeton marchand inchangé ;
- déconnexion admin → jeton marchand inchangé ;
- rechargement du dashboard admin → jeton marchand inchangé.

Côté backend local réel :

- un compte marchand est refusé par `POST /api/admin/auth/login` avec `401` ;
- un jeton marchand est refusé par `GET /api/admin/auth/me` avec `401` ;
- un `401` admin purge uniquement `bizsense.admin.token` ;
- aucun `StoreProvider` marchand n’est monté sur `/admin/*`, donc aucun appel `/api/auth/me` marchand n’est émis par l’admin.

### 5.3 Absence de fuite de jeton

- Aucun `console.log` de jeton dans `src/admin/` hors tests.
- Aucun jeton trouvé dans les captures, les logs Vite, les logs Uvicorn ou `e2e-results.json`.
- Les logs Uvicorn ne contiennent que les méthodes, chemins et statuts HTTP.
- Les erreurs UI ne reprennent jamais le contenu brut de la réponse d’authentification.

### 5.4 Risque résiduel

`localStorage` est accessible au JavaScript de la page. Une faille XSS sur l’origine admin pourrait exfiltrer le jeton. Ce risque est accepté pour C2, mais doit être traité avant une exposition production large :

- cookie `HttpOnly`, `Secure`, `SameSite` + protection CSRF côté backend ; ou
- conservation du Bearer + CSP stricte, désactivation des scripts inline, revue des dépendances.

---

## 6. Routes et navigation

### 6.1 Table des routes

| Route | Accès | Comportement |
|---|---|---|
| `/admin` | Public | Redirection vers `/admin/dashboard`, puis garde de session |
| `/admin/login` | Public | Connexion ; un admin déjà connecté est renvoyé vers `next` ou le dashboard |
| `/admin/dashboard` | Protégé + `admin:dashboard:read` | Placeholder C2, identité, rôle, permissions |
| `/admin/forbidden` | Protégé | Page 403 interne |
| `/admin/*` inconnu | Protégé | Page 404 interne, jamais l’espace marchand |
| Tout autre chemin | Marchand | Application marchande inchangée |

### 6.2 Comportements vérifiés

- Visiteur non authentifié sur `/admin/dashboard` → `/admin/login?next=%2Fadmin%2Fdashboard`.
- Visiteur non authentifié sur `/admin` → login avec `next=/admin/dashboard`.
- Visiteur non authentifié sur `/admin/inconnu` → login avec `next=/admin/inconnu`.
- Admin connecté sur `/admin/login` → dashboard.
- Rafraîchissement du dashboard → session conservée et `/me` revérifié.
- Route inconnue → 404 admin, titre de document mis à jour.
- Précédent → dashboard ; Suivant → 404 ; retour → dashboard.
- `/admin/../marchand` et les encodages équivalents ne sont pas reconnus comme admin.
- `next` ne peut jamais sortir de `/admin/` : URL absolues, `//host`, `..`, `%2e%2e`, `/admin/login` et valeurs non textuelles retombent sur le dashboard.
- La query string interne est conservée.

### 6.3 Routeur

- `pushState` pour la navigation interne, `replaceState` pour les redirections.
- `popstate` pour précédent/suivant.
- Aucun rechargement complet lors d’un clic interne simple.
- `AdminLink` conserve les clics modifiés (nouvel onglet, Ctrl/Cmd, etc.).
- Le titre du document est mis à jour par route.
- Le routeur admin refuse toute destination hors `/admin/`.

---

## 7. Interface, accessibilité et responsive

### 7.1 Connexion

- Panneau de marque vert profond et carte blanche, cohérents avec l’identité BizSense.
- Deux colonnes sur desktop, empilement sur mobile.
- Champs avec `label` associé, `autocomplete` adapté, focus initial sur l’e-mail.
- Bouton afficher/masquer le mot de passe avec `aria-label` et `aria-pressed` dynamiques. L’icône est cohérente avec l’action : œil ouvert quand le mot de passe est masqué, œil barré quand il est visible.
- Erreurs dans un conteneur `role="alert"` relié aux champs par `aria-describedby`.
- Message d’expiration dans un conteneur `role="status"`.
- États désactivés et focus visibles.
- `prefers-reduced-motion` respecté pour les transitions et le spinner.
- Aucun débordement horizontal mesuré à 1440 px et à 390 px.

### 7.2 Dashboard placeholder

Le dashboard affiche uniquement :

- le nom et l’e-mail de l’administrateur ;
- le rôle ;
- le nombre et la liste des permissions effectives ;
- un encadré explicite « Tableau de bord métier à venir » ;
- un rappel que C2 n’installe que l’authentification, la session et le routage.

Aucune métrique, aucun commerçant, aucune donnée financière n’est chargée.

### 7.3 Limites UI

- Pas d’audit automatisé axe/Lighthouse ; les contrôles sont des vérifications DOM et des captures.
- Pas de test lecteur d’écran manuel.
- Pas de menu de navigation mobile au-delà du dashboard, puisque C2 ne contient qu’une seule route métier.
- Le CSS admin utilise les jetons globaux (`tokens.css`) et le reset (`base.css`) ; le namespace `.admin-*` empêche toute fuite visuelle vers le marchand.

---

## 8. Tests et preuves réelles

### 8.1 Tests unitaires

Commande : `npm test`  
Résultat réel : **74 tests réussis, 0 échec** — 38 tests existants + **36 nouveaux tests admin**.  
Journal : `/tmp/opencode/c2-e2e/npm-test.txt`.

| Fichier | Tests | Couverture |
|---|---:|---|
| `src/admin/__tests__/adminApi.test.js` | 10 | Contrat de connexion, absence d’Authorization, 401/403, 429, réseau, réponse invalide, isolation, logout, 401 tardif sur ancien jeton |
| `src/admin/__tests__/adminSession.test.js` | 16 | Chargement initial, session valide/expirée/403, réseau, réponse invalide, rôle marchand, concurrence, login, logout, 401 tardif |
| `src/admin/__tests__/adminRoutes.test.js` | 6 | Sous-arbre, normalisation, routes, query, `next` sûr, lien de connexion |
| `src/admin/__tests__/adminPermissions.test.js` | 4 | Rôles, libellés, permissions, libellés inconnus |

Correspondance avec les exigences :

| Exigence | Preuve | Statut |
|---|---|---|
| Connexion réussie | Unitaire + navigateur réel | **Réussi** |
| Connexion échouée | Unitaire + navigateur réel | **Réussi** |
| Compte non autorisé | Unitaire (rôle/403) + navigateur (compte marchand refusé 401) | **Réussi** |
| Session expirée | Unitaire + révocation serveur réelle puis 401 au reload | **Réussi** |
| 401 / 403 | Unitaire + navigateur (401 réel, 403 page/permission) | **Réussi** |
| Déconnexion | Unitaire + navigateur, révocation serveur vérifiée | **Réussi** |
| Isolation des jetons | Unitaire + vrai jeton marchand conservé pendant tout le parcours admin | **Réussi** |
| Routage | Unitaire + navigateur | **Réussi** |
| Précédent / Suivant | Navigateur | **Réussi** |
| Rafraîchissement | Navigateur | **Réussi** |
| Erreur réseau | Unitaire + navigateur hors ligne | **Réussi** |
| Réponse invalide | Unitaire + interception CDP | **Réussi** |
| Chargement initial | Unitaire (`loading` avant `/me`) | **Réussi** |
| Appels simultanés | Unitaire (déduplication `refreshSession`, `401` tardif sur ancien jeton) | **Réussi** |

### 8.2 Vérification navigateur réelle

Environnement :

- Google Chrome **156.0.8078.47**, headless, CDP port `9222` ;
- frontend Vite `127.0.0.1:5174` ;
- backend FastAPI `127.0.0.1:8001` ;
- SQLite temporaire : `/tmp/opencode/c2-e2e/bizsense.db` ;
- compte `super_admin` et compte marchand de test locaux ;
- script CDP : `/tmp/opencode/c2-e2e/e2e-cdp.mjs` ;
- résultats : `/tmp/opencode/c2-e2e/e2e-results.json`.

> Le port 5173 était déjà occupé par un serveur Vite présent avant la validation finale. Il n’a pas été arrêté ni utilisé pour cette validation. La vérification a utilisé 5174, avec CORS local explicitement limité aux origines de test.

Résultat réel : **75 vérifications réussies, 0 échec**.

Points vérifiés :

- redirection initiale et conservation de `next` ;
- libellés, focus, bouton de révélation, absence de débordement ;
- mauvais mot de passe, message générique, pas de faux message d’expiration ;
- compte marchand refusé à la connexion admin ;
- jeton marchand refusé sur `/api/admin/auth/me` ;
- connexion réussie, dashboard placeholder, 13 permissions, titre de document ;
- absence de page marchande montée sur `/admin/*` ;
- jeton admin sous `bizsense.admin.token`, jeton marchand intact ;
- absence d’`Authorization` sur la requête de connexion ;
- `Bearer` admin exclusif sur `/me` ;
- persistance après reload ;
- redirection d’un admin connecté hors de `/admin/login` ;
- 404 interne, précédent/suivant ;
- révocation serveur réelle, expiration au reload, message explicite, purge du seul jeton admin ;
- reconnexion, nouvelle session, déconnexion UI, révocation serveur ;
- routes protégées après déconnexion ;
- la landing marchande monte toujours (titre public, aucun écran admin) ;
- erreur réseau réelle avec message actionnable et aucun jeton créé ;
- réponse d’authentification invalide interceptée, refusée sans jeton ;
- permissions insuffisantes interceptées → `/admin/forbidden` ;
- session admin nettoyée, aucun jeton marchand résiduel ;
- connexion utilisable à 390 px sans débordement ;
- aucune exception React non gérée ;
- aucune erreur console inattendue.

Une seule requête réseau en échec a été enregistrée : `net::ERR_INTERNET_DISCONNECTED` pendant le test hors ligne volontaire. Aucun autre échec réseau.

Captures :

- `/tmp/opencode/c2-e2e/01-login-desktop.png`
- `/tmp/opencode/c2-e2e/02-dashboard.png`
- `/tmp/opencode/c2-e2e/03-expired.png`
- `/tmp/opencode/c2-e2e/04-forbidden.png`
- `/tmp/opencode/c2-e2e/05-landing.png`
- `/tmp/opencode/c2-e2e/06-login-mobile.png`

### 8.3 Contrat backend réellement observé

| Vérification | Résultat réel |
|---|---|
| `POST /api/admin/auth/login` avec identifiants valides | `200`, `token_type: "admin_access"`, `expires_in: 86400`, rôle `super_admin` |
| `GET /api/admin/auth/me` avec jeton admin | `200`, identité et **13 permissions** |
| Mauvais mot de passe | `401` |
| Compte marchand sur la connexion admin | `401` |
| Jeton marchand sur `/api/admin/auth/me` | `401` |
| `POST /api/admin/auth/logout` | `200`, puis ancien jeton refusé en `401` |

Aucun contrat API n’a été inventé : seuls les endpoints admin d’authentification existants ont été consommés. Le tableau de bord métier n’appelle aucun endpoint.

### 8.4 Build de production local

- Commande : `npm run build` → **succès**, 83 modules.
- `vite preview` sur `127.0.0.1:4173` :
  - `/`, `/admin`, `/admin/login`, `/admin/dashboard`, `/admin/inconnu`, `/admin/forbidden` → `200 text/html` ;
  - le formulaire admin est rendu depuis le chunk compilé ;
  - le CSS admin est chargé ;
  - aucun écran marchand n’est monté sur `/admin/dashboard` ;
  - 7 vérifications réussies, 0 échec.

Cela valide le fallback SPA de **Vite preview**, pas celui de Cloudflare Pages. Le rewrite Render `/* → /index.html` existe déjà et n’a pas été modifié.

### 8.5 Limites des tests

- Les tests unitaires utilisent un `fetch` simulé ; ils ne remplacent pas le navigateur.
- L’e2e CDP est réel mais local, non intégré à une CI.
- Aucun test multi-navigateurs, aucun test sur appareil physique.
- La landing marchande n’a fait l’objet que d’un smoke test (montage, titre, absence d’écran admin, débordement), pas d’une régression marchande complète.
- Aucun audit axe/Lighthouse ni test lecteur d’écran.
- Aucun test de charge ou de sécurité dynamique.
- La suite backend complète n’a pas été rejouée en C2, le backend n’ayant pas été modifié. Le backend local a servi uniquement de contrat réel pour l’auth.
- Le rate limit `429` est couvert unitairement ; il n’a pas été déclenché en live pour ne pas polluer les audits locaux.
- La permission manquante et la réponse invalide ont été provoquées par interception CDP ; elles sont donc **simulées** au niveau du réseau, tout en exerçant le vrai code frontend.

---

## 9. Build et impact bundle

Dernier build réel :

- **83 modules** transformés ;
- `dist/assets/index-CxDufXdh.js` : **261,92 kB** (gzip **78,87 kB**) ;
- `dist/assets/AdminApp-AeConE9k.js` : **23,51 kB** (gzip **7,00 kB**), chargé en lazy ;
- `dist/assets/index-BOM3Try7.css` : **98,52 kB** (gzip **18,42 kB**) ;
- build en **1,37 s** ;
- aucune nouvelle dépendance npm.

`src/admin/styles/admin.css` pèse **23,6 kB** brut et est importé globalement dans `main.jsx`. Le CSS admin n’est donc pas séparé du bundle marchand, mais tous ses sélecteurs sont namespacés `.admin-*`. Une séparation CSS pourra être étudiée en C3 si le budget de performance l’exige.

### Point de vigilance `VITE_API_URL`

`adminApi.js` réutilise `resolveBaseUrl` :

- en développement, l’URL par défaut est `http://127.0.0.1:8000` ;
- sur un hôte `*.onrender.com`, le fallback est le backend Render public ;
- sur un domaine personnalisé Cloudflare **sans `VITE_API_URL`**, le fallback localhost ne convient pas.

Le build de vérification a été produit sans `VITE_API_URL`, pour `vite preview` uniquement. **Il ne doit pas être déployé tel quel sur Cloudflare Pages.** Le build de déploiement devra définir explicitement `VITE_API_URL` (backend Render direct ou proxy `/api`), puis être revalidé.

---

## 10. Risques, limites et prérequis de déploiement

### 10.1 Risques classés

| Niveau | Risque | État / traitement |
|---|---|---|
| **P1 déploiement** | `VITE_API_URL` absent sur un domaine Cloudflare personnalisé | Bloquant tant que la variable de build n’est pas définie |
| **P1 déploiement** | Fallback `/admin/*` Cloudflare non vérifié | Le fallback Render existe ; Cloudflare doit être testé avant mise en ligne |
| **P1 déploiement** | CORS production non vérifié pour l’origine admin exacte | À configurer sans wildcard ; le test local a utilisé 5174 |
| **P1 sécurité résiduelle** | Jeton admin en `localStorage`, donc exposé en cas de XSS | Accepté en C2 ; décision cookie HttpOnly ou CSP stricte en C3/C4 |
| **P2** | Pas de cookie HttpOnly / pas de CSRF | Aucun cookie utilisé ; à traiter si le stockage change |
| **P2** | Pas de MFA ni de réinitialisation de mot de passe admin | Hors périmètre C2 ; à planifier |
| **P2** | Pas de délai d’inactivité dédié | Le jeton expire côté serveur (24 h observé) ; l’expiration n’est détectée qu’au prochain appel |
| **P2** | Pas de CSP ni d’en-têtes de sécurité frontend | À définir au déploiement |
| **P3** | Pas de synchronisation immédiate entre onglets | Le prochain appel sans jeton déclenche l’expiration ; pas de test multi-onglets |
| **P3** | Un admin sans `admin:dashboard:read` finit sur 403 | Attendu en C2 ; C3 devra définir une route d’accueil selon permissions |
| **P3** | Pas de menu mobile au-delà du dashboard | Suffisant pour une seule route ; à revoir avec les modules C3 |
| **P3** | CSS admin non séparé | Impact limité ; à optimiser si nécessaire |
| **P3** | Pas d’error boundary pour un échec de chargement du chunk admin | À ajouter avec les routes métier |

### 10.2 Points favorables

- Messages de connexion génériques : pas d’énumération de comptes.
- Rate limit backend conservé ; `429` traduit côté UI.
- Jetons admin et marchand de types distincts, validés par le backend.
- Révocation de session par version côté serveur.
- `/me` revérifié à chaque chargement.
- Aucun jeton journalisé.
- Aucune donnée métier chargée dans le placeholder.
- Le backend reste l’autorité ; l’UI ne sécurise rien à elle seule.

### 10.3 Checklist avant tout déploiement

1. Définir `VITE_API_URL` dans l’environnement de build Cloudflare/Render.
2. Vérifier le fallback SPA `/admin/*` sur l’hébergement réel.
3. Ajouter l’origine exacte du frontend à `CORS_ORIGINS` du backend.
4. Vérifier HTTPS, HSTS, cache de `index.html` et des assets.
5. Définir une CSP compatible avec l’application et les médias existants.
6. Décider du stockage de session (localStorage + CSP ou cookie HttpOnly + CSRF).
7. Rejouer la vérification navigateur sur staging.
8. Prévoir un plan de rollback.
9. Ne pas déployer en production sans autorisation explicite.

Aucune de ces actions n’a été exécutée en C2.

---

## 11. Git, hygiène et données

### 11.1 État Git

- Branche : `dev`.
- HEAD : `0b263749a8347fd7d9be6af2271b3c1e6f17274a`.
- Snapshot initial : `/tmp/opencode/c2-git-before.txt` (86 lignes).
- Snapshot final : `/tmp/opencode/c2-git-after.txt`.
- **Aucun commit, aucun push, aucun déploiement.**

Nouveaux fichiers attendus par C2 :

- 23 fichiers sous `src/admin/` ;
- ce rapport.

Fichiers modifiés attendus par C2 :

- `package.json` ;
- `src/App.jsx` (gate admin, en plus de modifications landing préexistantes) ;
- `src/main.jsx` (import CSS admin, en plus de l’import landing préexistant).

### 11.2 Modifications hors périmètre observées

- De nombreuses modifications backend, migrations, tests admin B, landing publique et médias étaient déjà présentes dans le worktree avant C2. Elles n’ont pas été touchées.
- `backend/app/tests/test_phase1_simulation.py`, `backend/app/services/transaction_extraction.py` et `backend/app/tests/test_phase2_extraction.py` n’apparaissaient pas modifiés dans le snapshot initial, puis apparaissent modifiés pendant la session (tests « small talk » et extraction de dépenses orales). Aucune commande C2 n’écrit dans ces fichiers. Ces modifications concurrentes/extérieures ont été laissées intactes et ne sont pas incluses dans la validation C2.
- Aucun fichier backend n’a été modifié par C2.

### 11.3 Processus et données

- Uvicorn temporaire `127.0.0.1:8001` : arrêté.
- Vite temporaire `127.0.0.1:5174` : arrêté.
- `vite preview` `127.0.0.1:4173` : arrêté.
- Chrome headless CDP `9222` : arrêté, profil temporaire supprimé.
- Le Vite déjà présent sur `127.0.0.1:5173` n’a pas été arrêté ; il n’a pas été utilisé pour la validation finale.
- Base SQLite de test conservée pour inspection locale : `/tmp/opencode/c2-e2e/bizsense.db`. Aucune base de production n’a été utilisée.
- Aucun secret ou jeton trouvé dans les logs, captures ou résultats de tests.

---

## 12. Recommandation C3

### 12.1 Décision

**C2 est prêt pour revue et validation.**  
**Le déploiement production reste No-Go** jusqu’à la checklist de la section 10.

C3 ne doit pas commencer sans autorisation explicite.

### 12.2 Ordre recommandé pour C3

1. **Valider le déploiement de C2 sur un environnement de staging** : variable d’API, fallback SPA, CORS, cache, CSP, smoke test admin.
2. **Trancher la stratégie de session** :
   - conserver `localStorage` avec CSP stricte et rotation ; ou
   - passer à un cookie `HttpOnly`/`Secure`/`SameSite` avec protection CSRF, ce qui exige une modification backend hors C2.
3. **Construire le dashboard métier** avec des contrats backend existants uniquement, permission par permission, sans données simulées présentées comme réelles.
4. **Ajouter les fonctions de sécurité admin** : MFA, réinitialisation de mot de passe, délai d’inactivité, synchronisation multi-onglets.
5. **Intégrer les e2e dans une CI** avec Playwright, plutôt qu’un script CDP ad hoc.
6. **Ajouter une error boundary admin** et, si nécessaire, séparer le CSS admin.
7. **Définir une route d’accueil selon les permissions** pour les admins sans `admin:dashboard:read`.

### 12.3 Go / No-Go

| Portée | Décision |
|---|---|
| Revue de code C2 | **Go** |
| Tests locaux C2 | **Go** — 74/74 unitaires, 75/75 navigateur, build OK |
| Staging C2 | **À planifier** avec la checklist |
| Production C2 | **No-Go** tant que les prérequis P1 ne sont pas levés |
| C3 | **En attente d’autorisation explicite** |

---

## Annexe — Commandes et artefacts

```bash
# Tests unitaires
npm test
# → 74 tests, 74 réussis, 0 échec

# Build
npm run build
# → 83 modules, succès

# Serveur de développement utilisé pour l'e2e
VITE_API_URL=http://127.0.0.1:8001 npm run dev -- --host 127.0.0.1 --port 5174

# Prévisualisation du build
npm run preview -- --host 127.0.0.1 --port 4173

# Vérification navigateur (Chrome CDP déjà lancé)
node /tmp/opencode/c2-e2e/e2e-cdp.mjs
# → 75 vérifications, 0 échec

# Vérification du build servi
node /tmp/opencode/c2-e2e/preview-check.mjs
# → 7 vérifications, 0 échec
```

Artefacts locaux :

- `/tmp/opencode/c2-e2e/e2e-results.json`
- `/tmp/opencode/c2-e2e/npm-test.txt`
- `/tmp/opencode/c2-e2e/npm-build.txt`
- `/tmp/opencode/c2-e2e/*.png`
- `/tmp/opencode/c2-git-before.txt`
- `/tmp/opencode/c2-git-after.txt`
