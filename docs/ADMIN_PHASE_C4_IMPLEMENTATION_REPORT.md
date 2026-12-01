# Phase C4 — Implémentation frontend de la gestion des commerçants

**Date :** 26 novembre 2026  \
**Mode :** implémentation frontend commandée, sous-étape **C4.1** uniquement.  \
**Rapport d’audit de référence :** `docs/ADMIN_PHASE_C4_AUDIT.md`.

---

## 1. Périmètre C4.1 — contrats, routes, validations

C4.1 pose les fondations du module sans encore construire les pages complètes :

- contrats typés des endpoints `/api/admin/merchants` ;
- validation du motif administratif (≥ 15 caractères significatifs) ;
- routes `/admin/merchants` et `/admin/merchants/:user_id` ;
- méthodes dédiées dans le client admin ;
- tests unitaires de non-régression.

Aucune page de liste/fiche/aucune action UI n’est encore fonctionnelle : les deux routes rendent encore le placeholder existant tant que C4.2/C4.3 ne sont pas réalisées.

---

## 2. Fichiers créés et modifiés

| Fichier | Statut | Rôle |
|---|---|---|
| `src/admin/lib/adminMerchants.js` | créé | Normalisation des payloads, validation du motif, query, statuts, identifiants |
| `src/admin/__tests__/adminMerchants.test.js` | créé | 7 tests unitaires du contrat |
| `src/admin/api/adminApi.js` | modifié | `merchants`, `merchant`, `setMerchantStatus`, `merchantSecurityEvents`, `merchantAdminActions` |
| `src/admin/__tests__/adminApi.test.js` | modifié | 5 tests des nouvelles méthodes |
| `src/admin/router/adminRoutes.js` | modifié | Routes réelles liste/fiche ; `merchants` retiré des placeholders |
| `src/admin/__tests__/adminRoutes.test.js` | modifié | Tests des routes liste/fiche et de la sécurité de l’identifiant |
| `src/admin/components/AdminBreadcrumbs.jsx` | modifié | Libellé « Fiche commerçant » |

Aucun fichier backend, migration, Render, Cloudflare ou test existant supprimé. Aucun commit/push/déploiement.

---

## 3. Contrats implémentés

### 3.1 `adminMerchants.js`
- `cleanMerchantReason()` : ≥ 15 caractères significatifs, rejet des répétitions et motifs factices ; plus exigeant que le `min_length=3` du backend.
- `normalizeMerchant()`, `normalizeMerchantDetail()`, `normalizeMerchantList()`, `normalizeAuditPage()` : échec en `ApiError(502, 'Réponse du serveur invalide…')` sur payload incomplet ou non numérique.
- `buildMerchantQuery()` : seules les clés réellement exposées `search`, `status`, `date_from`, `date_to`, `page`, `page_size`.
- `isValidMerchantId()` : segment sûr `[A-Za-z0-9_-]+`.
- Libellés : `active → Actif`, `suspended → Suspendu`.

### 3.2 `adminApi.js`
| Méthode | Endpoint | Particularité |
|---|---|---|
| `merchants(params, options)` | `GET /api/admin/merchants?…` | Query filtrée ; Bearer admin ; `signal` |
| `merchant(userId, options)` | `GET /api/admin/merchants/{id}` | ID validé puis encodé |
| `setMerchantStatus(userId,{status,reason},options)` | `PATCH /api/admin/merchants/{id}/status` | `status` dans `active\|suspended` ; motif nettoyé ; confirmation serveur requise |
| `merchantSecurityEvents(userId,params,options)` | `GET /api/admin/merchants/{id}/security-events` | Pagination |
| `merchantAdminActions(userId,params,options)` | `GET /api/admin/merchants/{id}/admin-actions` | Pagination |

### 3.3 Routes
- `/admin/merchants` → `page:'merchants'`, permission `admin:user:read`, `placeholder:false`.
- `/admin/merchants/:user_id` → `page:'merchants-detail'`, permission `admin:user:read`, `param:{name:'user_id',value}`, `placeholder:false`.
- Les segments `..`, `%2e%2e`, slash imbriqués ou identifiants invalides ne produisent jamais une fiche.

---

## 4. Tests réellement exécutés (C4.1)

| Commande | Résultat |
|---|---|
| `npm test` | **108 tests réussis, 0 échec** — 38 existants `src/lib` + 70 `src/admin` (dont 12 nouveaux C4.1) |
| `npm run build` | **Succès**, chunk admin `AdminApp-Dc0D2XcZ.js` 48,64 kB (gzip 13,79), bundle `index-5Vw_Je1o.js` 264,46 kB, CSS inchangé `index-BUSxIQFg.css` |

Journaux : `/tmp/opencode/c4-1-test.txt`, `/tmp/opencode/c4-1-build.txt`.

### 4.1 Tests C4.1 concernés
- contrats de liste/fiche/historique et `401` → purge du seul jeton admin ;
- `PATCH` avec motif trop court ou statut inconnu rejeté côté client ;
- query sans paramètre non autorisé ;
- routes dynamiques sûres et refus des segments traversed ;
- normalisation des réponses réelles (numéros déjà masqués conservés tels quels).

Aucun test supprimé ni affaibli. Aucune assertion E2E modifiée.

---

## 5. Points de vigilance à documenter avant la finalisation C4

Ces points sont relevés ici ; ils ne sont pas corrigés pendant C4 et ne doivent pas être masqués par des contrôles visuels :

| Point | État à ce jour |
|---|---|
| Suspension vs WhatsApp entrant | `consume_link_code()` vérifie `user.is_active`, mais aucun contrôle équivalent n’a été trouvé dans `whatsapp_webhook.py`/`message_processor.py` pour un message entrant d’une identité déjà liée. À confirmer par une sonde contrôlée avant la fin de C4. |
| Suspension vs sessions Web | `get_current_active_user()` renvoie 403 sur un compte inactif ; le jeton marchand n’est pas révoqué par `admin_token_version`. Une réactivation restaure l’accès sans nouveau login. À confirmer par test. |
| `/admin-actions` et `resource_id` | Endpoint sans vérification d’existence/rôle de la cible ; champs exposés non sensibles mais journal par identifiant arbitraire. À documenter comme risque résiduel backend. |
| Actions concurrentes | Deux `PATCH /status` concurrents : dernier commit gagne, deux audits `success`. UI devra désactiver le bouton pendant la requête sans prétendre à un verrou serveur. |
| Écart de validation | Frontend ≥ 15 caractères significatifs ; backend `min_length=3` pour le motif de statut. Ne pas présenter le contrôle UI comme une garantie serveur. |

Si un défaut backend est confirmé, un rapport séparé sera produit sans modification du backend dans C4.

---

## 6. État Git et verdict C4.1

- Branche `dev`, HEAD `0b263749a8347fd7d9be6af2271b3c1e6f17274a`.
- `git status --short --untracked-files=all` : 145 entrées après C4.1 (143 après l’audit, 142 avant). Les modifications backend listées sont antérieures et n’ont pas été touchées.
- Aucun commit, push, déploiement, migration ou changement d’infrastructure.
- C4.1 **terminée** : contrats, routes et validations prêts ; **C4.2 (liste) non commencée**, en attente de validation.

---

## 7. C4.2 — Liste des commerçants

### 7.1 Fichiers créés et modifiés

| Fichier | Statut | Rôle |
|---|---|---|
| `src/admin/pages/AdminMerchants.jsx` | créé | Page liste : filtres, tableau, pagination, états |
| `src/admin/hooks/useMerchantQueryParams.js` | créé | Synchronisation des filtres avec la query string |
| `src/admin/components/AdminTable.jsx` | créé | Tableau générique namespace `.admin-table*` |
| `src/admin/components/AdminPagination.jsx` | créé | Pagination et taille de page |
| `src/admin/components/index.js` | modifié | Export des deux nouveaux composants |
| `src/admin/AdminApp.jsx` | modifié | Route réelle `page==='merchants'` rendue dans `AdminShell` |
| `src/admin/components/AdminBreadcrumbs.jsx` | modifié | Fil d’Ariane « Fiche commerçant » |
| `src/admin/hooks/useAdminResource.js` | modifié | Option `deps` pour recharger quand les filtres changent |
| `src/admin/lib/adminMerchants.js` | modifié | `parseMerchantQuery`, `merchantHref`, `merchantDetailHref`, `merchantsErrorMessage` |
| `src/admin/__tests__/adminMerchants.test.js` | modifié | 3 nouveaux tests (query, href, messages) |
| `src/admin/styles/admin.css` | modifié | Styles `.admin-filters`, `.admin-table*`, `.admin-pagination*`, responsive |

### 7.2 Fonctionnalités réellement implémentées

- Tableau des champs fournis par l’API : nom, e-mail, statut, nombre de commerces, nombre d’opérations, téléphone **masqué**, date d’inscription, lien vers la fiche.
- Recherche textuelle sur `search`, filtre `status` (actif/suspendu), filtres `date_from`/`date_to`.
- Pagination réelle : `page`, `page_size`, page précédente/suivante, sélecteur 25/50/100 ; l’URL est partageable via `navigate()`.
- États : chargement (skeleton), erreur (message générique + Réessayer), liste vide, données présentes.
- Lien `/admin/merchants/:id` : mène à la fiche encore en placeholder (C4.3 non commencée).
- Aucun appel à `/phone`, aucune action de suspension/réactivation dans C4.2, aucune suppression.
- Le dashboard et les autres routes admin restent inchangés.

### 7.3 Tests réellement exécutés

| Commande | Résultat |
|---|---|
| `npm test` | **111 tests réussis, 0 échec** (38 `src/lib` + 73 `src/admin`) |
| `npm run build` | **Succès**, `AdminApp-LdrS0-xA.js` 58,65 kB, `index-D9cZU1fM.js` 264,46 kB, CSS `index-CoAsoIK3.css` 111,64 kB |
| E2E CDP `/tmp/opencode/c4-e2e/e2e.mjs` | **24 PASS / 0 FAIL**, répété **2 fois** avec le même résultat |

Journaux : `/tmp/opencode/c4-2-test.txt`, `/tmp/opencode/c4-2-build.txt`, `/tmp/opencode/c4-e2e/e2e-console.txt`, `e2e-console-2.txt`.

Scénarios E2E vérifiés : login réel, titre, nombre de lignes comparé à l’API, noms réels, numéros masqués, absence de numéros complets, recherche, filtres actif/suspendu, état vide, `page_size=1`, page suivante, lien de fiche, erreur 500 simulée sans détail technique, 390/768/1280 px sans débordement, dashboard non régressé, aucun jeton marchand créé, aucune exception React.

### 7.4 Responsive

Le tableau est contenu dans `.admin-table-wrap` avec défilement horizontal local ; le document lui-même ne déborde pas : `overflow = 0` mesuré à 390, 768 et 1280 px. Les filtres passent d’une grille multi-colonnes à une colonne, la pagination passe en colonne sur mobile.

### 7.5 Limites et anomalies

- Jeu de données E2E local uniquement (`/tmp/opencode/c3-e2e/bizsense.db`) : 4 comptes marchands créés en local pour tester filtres et pagination. Aucune donnée de production utilisée.
- `parseMerchantQuery()` accepte désormais `page_size` de 1 à 100 (borne backend) pour honorer les URLs ; le sélecteur UI ne propose que 25/50/100.
- La fiche détaillée reste un placeholder : C4.3.
- Aucune action de statut n’est exposée dans la liste : C4.4.
- Aucun appel à `/api/admin/merchants/{id}/phone` n’est effectué.
- Les risques backend identifiés dans l’audit (`/admin-actions`, motivation faible, webhook entrant, concurrence) restent ouverts et ne sont pas masqués par l’UI.

### 7.6 État Git

Aucun commit, push, déploiement, migration, changement backend, Render ou Cloudflare. Les services temporaires (8001, 5174, 9222) ont été arrêtés. **C4.2 terminée ; C4.3 non commencée**, en attente de validation explicite.

---

## 8. C4.3 — Fiche détaillée d’un commerçant

### 8.1 Fichiers créés et modifiés

| Fichier | Statut | Rôle |
|---|---|---|
| `src/admin/pages/AdminMerchantDetail.jsx` | créé | Fiche : informations, activité, commerces, identités, historiques, états |
| `src/admin/AdminApp.jsx` | modifié | Route `page==='merchants-detail'` rendue avec le paramètre `user_id` |
| `src/admin/pages/AdminMerchants.jsx` | modifié | Lien de fiche qui conserve la query string de la liste |
| `src/admin/lib/adminMerchants.js` | modifié | `merchantErrorMessage` pour 404/403/502/réseau |
| `src/admin/__tests__/adminMerchants.test.js` | modifié | Tests des messages d’erreur et de `normalizeAuditPage` avec champs requis |
| `src/admin/styles/admin.css` | modifié | Styles `.admin-merchant-detail*`, `.admin-detail-list*`, `.admin-detail-event*`, responsive |

### 8.2 Fonctionnalités réellement implémentées

- Informations générales : nom, e-mail, rôle, statut, inscription, dernière activité, compte vérifié, **téléphone masqué uniquement**.
- Activité : commerces, opérations suivies, identités WhatsApp (compteurs réels de l’API).
- Commerces : nom, ville, devise, date de création ; état vide explicite.
- Identités WhatsApp : identifiants masqués expédits par le backend, méthode et date de vérification ; état vide explicite.
- Événements de sécurité (`security-events`) et actions administratives (`admin-actions`) avec champs validés en C4.1 ; états vides et erreurs par panneau.
- Retour vers la liste avec filtres et pagination préservés via `merchantHref(params)`.
- Chargement (skeleton), erreurs 401/403/404/502/réseau avec messages génériques et Réessayer, absence de données.
- Aucun bouton de suspension/réactivation, aucune suppression, aucun appel à `/phone`.

### 8.3 Tests réellement exécutés

| Commande | Résultat |
|---|---|
| `npm test` | **113 tests réussis, 0 échec** (38 `src/lib` + 75 `src/admin`) |
| `npm run build` | succès — `AdminApp-DTdUsOJU.js` 67,68 kB, `index-BKj4Iu7w.js` 264,46 kB, CSS `index-QXf63FW5.css` 113,39 kB |
| E2E fiche `/tmp/opencode/c4-e2e/detail-e2e.mjs` | **21 PASS / 0 FAIL**, répété 2 fois |
| E2E liste `/tmp/opencode/c4-e2e/e2e.mjs` | **24 PASS / 0 FAIL** après adaptation du scénario de lien |

Journaux : `/tmp/opencode/c4-3-test.txt`, `/tmp/opencode/c4-3-build.txt`, `/tmp/opencode/c4-e2e/detail-console.txt`, `detail-console-2.txt`, `e2e-console.txt`.

Scénarios vérifiés : ouverture d’une fiche valide, valeurs réelles, numéros masqués et absence de numéro complet, aucun appel à `/phone`, commerces, historiques, retour avec `search=Alpha` conservé, 404 explicite, 403 simulé, 502 simulé, historiques vides, rôle SUPPORT en lecture seule, 390/768/1280 px sans débordement, dashboard non régressé, aucune exception React.

### 8.4 Responsive

Les cartes passent en une colonne sous 900 px, la grille d’historiques également. Les libellés de la liste de définitions se réduisent sous 560 px. `document.documentElement.scrollWidth - clientWidth = 0` mesuré à 390, 768 et 1280 px.

### 8.5 Limites

- Les historiques sont limités aux 8 premières entrées de chaque endpoint (pas de pagination dans C4.3).
- `security-events` liste les événements **où le marchand est acteur** ; `admin-actions` liste les actions **visant** le compte. Les deux panneaux sont distincts et correctement étiquetés.
- Aucune action de statut n’est exposée : C4.4.
- Les risques backend de l’audit restent ouverts : `/admin-actions` sans contrôle de cible, motif de statut faible, webhook entrant, concurrence.
- Jeu de données local uniquement ; aucune donnée de production.

### 8.6 État Git

Aucun commit, push, déploiement, migration, changement backend/Render/Cloudflare. Services temporaires arrêtés. **C4.3 terminée ; C4.4 non commencée**, en attente de validation explicite.

---

## 9. C4.4 — Suspension et réactivation

### 9.1 Fichiers créés et modifiés

| Fichier | Statut | Rôle |
|---|---|---|
| `src/admin/components/AdminReasonDialog.jsx` | créé | Confirmation explicite, motif ≥ 15 caractères significatifs, garde anti-double-soumission |
| `src/admin/pages/AdminMerchantDetail.jsx` | modifié | Boutons conditionnés par `admin:user:write`, consequences, exécution, confirmation serveur, rafraîchissement |
| `src/admin/lib/adminMerchants.js` | modifié | `statusActionErrorMessage` (400/403/404/409/422/502/réseau) |
| `src/admin/components/index.js` | modifié | Export `AdminReasonDialog` |
| `src/admin/__tests__/adminMerchants.test.js` | modifié | Test des messages d’erreur d’action |
| `src/admin/styles/admin.css` | modifié | Styles `.admin-modal*`, `.admin-btn--warn/--ok`, `.admin-textarea`, champs d’aide/erreur |

### 9.2 Vérifications backend préalables (sans modification)

| Question | Résultat vérifié | Nature |
|---|---|---|
| Nouvelles connexions Web | `POST /api/auth/login` renvoie **403 Inactive user** après suspension (E2E : 403) | **Vérifié** par sonde réelle |
| Sessions Web déjà ouvertes | Token non révoqué côté backend, mais `get_current_active_user` (`deps.py:116-119`) refuse tout compte inactif avec 403 ; E2E : `/api/auth/me` 403 après suspension, 200 après réactivation | **Vérifié** par code et sonde |
| WhatsApp entrant réel | Le simulateur (`/api/simulate/whatsapp`) refuse le compte suspendu (403, dépend de `get_current_verified_user`). En revanche, le webhook Cloud acquitte et traite en arrière-plan via `WhatsAppIdentity`/`Business`, sans contrôle `is_active` trouvé dans `whatsapp_webhook.py` ni `message_processor.py` | **Non confirmé comme bloqué** pour le webhook réel. Aucune garantie affichée dans l’UI ; conséquence explicitée comme non garantie |
| Actions concurrentes | `PATCH /status` écrit `is_active` et incrémente `admin_token_version` sans verrou ni comparaison de version ; deux actions concurrentes → dernier commit gagne, deux audits `success` | **Vérifié** par lecture du code. Aucune promesse de verrou dans l’UI |
| `/admin-actions` | Endpoint sans `db.get(User, user_id)` ni contrôle de `role` ; interroge `AuditLog` par `resource_id` arbitraire et `action LIKE 'admin.%'`. Champs exposés non sensibles | **Vérifié** par lecture du code. Risque documenté, non corrigé |

Aucun de ces points n’a été corrigé dans le backend pendant C4.4.

### 9.3 Fonctionnalités implémentées

- Bouton **Suspendre** uniquement si `admin:user:write` et compte actif ; bouton **Réactiver** uniquement si permission et compte suspendu. SUPPORT ne voit aucun des deux.
- Modale de confirmation explicite avec case à cocher, motif obligatoire validé par `cleanMerchantReason` (≥ 15 caractères significatifs, motifs factices rejetés).
- Conséquences affichées avant action, y compris la non-garantie concernant WhatsApp entrant réel.
- Aucun succès optimiste : la bannière de confirmation n’apparaît qu’après réponse 200, validation de la réponse via `normalizeMerchant` et rafraîchissement de la fiche et des historiques.
- Gardes anti-double-soumission : `busyRef`, bouton désactivé pendant l’envoi.
- Erreurs 400/401/403/404/409/422/502/réseau traduites en messages génériques sans détails techniques.

### 9.4 Tests réellement exécutés

| Commande | Résultat |
|---|---|
| `npm test` | **114 tests réussis, 0 échec** |
| `npm run build` | succès — `AdminApp-DGS19cYx.js` 73,16 kB, `index-C43AoiiH.js` 264,46 kB, CSS `index-DA-kpY41.css` 115,62 kB |
| E2E statuts `/tmp/opencode/c4-e2e/status-e2e.mjs` | **26 PASS / 0 FAIL**, 2 exécutions consécutives |
| E2E fiche | **21 PASS / 0 FAIL** |
| E2E liste | **24 PASS / 0 FAIL** |

Journaux : `/tmp/opencode/c4-4-test.txt`, `/tmp/opencode/c4-4-build.txt`, `/tmp/opencode/c4-e2e/status-console.txt`, `status-console-2.txt`, `detail-console.txt`, `e2e-console.txt`.

Scénarios vérifiés : suspension avec motif valide, absence de succès optimiste pendant la requête maintenue en pause, confirmation serveur, badge actualisé, session Web existante bloquée (403), nouvelle connexion Web refusée (403), simulateur WhatsApp refusé (403), réactivation et retour Web (200), motifs court/factice rejetés, SUPPORT sans action, erreurs 403/404/409 et réseau, double soumission (1 seul PATCH), 390/768/1280 px, liste et fiche non régressées, aucun appel `/phone`, aucune exception React.

### 9.5 Risques et limites

- **Risque backend ouvert** : messages WhatsApp entrants réels potentiellement traités malgré la suspension (aucune garde `is_active` trouvée sur le chemin webhook de production). L’UI le signale explicitement comme non garanti. Correctif backend hors C4.
- **Risque backend ouvert** : `/admin-actions` ne valide pas la cible ; l’UI ne présente pas cet endpoint comme une preuve d’appartenance.
- **Concurrence** : pas de verrou serveur ; l’UI désactive le bouton pendant la requête mais ne promet pas de sérialisation côté serveur.
- **Validation** : frontend ≥ 15 caractères significatifs, backend `min_length=3` pour le motif de statut. Écart documenté, le backend reste l’autorité.
- Le motif de statut est journalisé en clair dans l’audit backend (`admin.merchant.status_changed`) : ne pas y saisir de donnée personnelle sensible.

### 9.6 État Git

Aucun commit, push, déploiement, migration, changement backend, Render ou Cloudflare. Services temporaires arrêtés. **C4.4 terminée ; C4.5 non commencée**, en attente de validation explicite.

---

## 10. C4.5 — Finalisation et validation globale

### 10.1 Bilan des sous-phases

| Sous-phase | Livré | État |
|---|---|---|
| C4.1 | Contrats API, validation du motif, routes liste/fiche, helpers purs | validée |
| C4.2 | Liste paginée, recherche, filtres, états, pagination | validée |
| C4.3 | Fiche détaillée, commerces, identités, indicateurs, historiques | validée |
| C4.4 | Suspension et réactivation avec confirmation et motif | validée sous réserve des risques backend |
| C4.5 | Cohérence globale, parcours complets, non-régression, fuite de données | terminée |

Aucun fichier source applicatif n’a été modifié pendant C4.5. Seuls les scripts E2E hors dépôt ont été ajustés pour refléter que `/admin/merchants` n’est plus un placeholder.

### 10.2 Liste complète des fonctionnalités C4

- Liste des commerçants avec colonnes réelles, téléphone masqué, statut, compteurs et lien de fiche.
- Recherche textuelle, filtre statut, filtres de dates, pagination et taille de page, URL partageable.
- Fiche : informations générales, statut, commerces, identités WhatsApp masquées, indicateurs réels.
- Historiques : événements de sécurité et actions administratives, champs validés, états vides/erreur.
- Retour liste → fiche → liste avec filtres et pagination conservés.
- Suspension/réactivation : boutons conditionnés par `admin:user:write`, confirmation explicite, motif ≥ 15 caractères significatifs, consequences affichées, aucun succès optimiste, anti-double-soumission, rafraîchissement de la fiche et des historiques après confirmation serveur.
- Gestion des erreurs 400/401/403/404/409/422/502/réseau et des états de chargement/vide/succès confirmé.
- Namespace CSS `.admin-*`, responsive 390/768/1280/1440 px.
- Aucun appel `/phone`, aucune suppression de compte, aucune action C5.

### 10.3 Fichiers créés et modifiés (C4 complet)

Créés : `AdminMerchants.jsx`, `AdminMerchantDetail.jsx`, `AdminReasonDialog.jsx`, `AdminTable.jsx`, `AdminPagination.jsx`, `useMerchantQueryParams.js`, `adminMerchants.js`, `adminMerchants.test.js`.  
Modifiés : `AdminApp.jsx`, `adminApi.js`, `adminRoutes.js`, `AdminBreadcrumbs.jsx`, `useAdminResource.js`, `components/index.js`, `AdminMerchants.jsx` (lien avec query), `admin.css`, `adminApi.test.js`, `adminRoutes.test.js`.  
Rapports : `docs/ADMIN_PHASE_C4_AUDIT.md`, `docs/ADMIN_PHASE_C4_IMPLEMENTATION_REPORT.md`.

`src/admin/` contient 49 fichiers et 7 899 lignes. Aucune dépendance npm ajoutée.

### 10.4 Tests exacts

| Suite | Résultat |
|---|---|
| `npm test` | **114 tests réussis, 0 échec** (38 `src/lib` + 76 `src/admin`) |
| `npm run build` | **Succès**, 102 modules ; `AdminApp-DGS19cYx.js` 73,16 kB (gzip 19,21), `index-C43AoiiH.js` 264,46 kB, CSS `index-DA-kpY41.css` 115,62 kB |
| E2E C3 non-régression | **56 PASS / 0 FAIL** — dashboard, navigation, auth, responsive, marchandise inchangée |
| E2E C4 liste | **24 PASS / 0 FAIL** |
| E2E C4 fiche | **21 PASS / 0 FAIL** |
| E2E C4 statuts | **28 PASS / 0 FAIL** |
| **Total navigateur** | **129 vérifications réussies, 0 échec** |

Journaux : `/tmp/opencode/c4-5-test.txt`, `c4-5-build.txt`, `/tmp/opencode/c4-e2e/final-liste.txt`, `final-fiche.txt`, `final-statuts.txt`, `final-c3-regression.txt`.

### 10.5 Parcours E2E vérifiés

- liste → fiche → retour avec `search=Alpha` conservé ;
- recherche, filtre actif/suspendu comparés au total renvoyé par l’API, état vide, `page_size=1` et page suivante ;
- fiche valide, 404, 403 simulé, 502 simulé, historiques vides ;
- actif → suspension (motif valide, pas de succès optimiste pendant la requête maintenue en pause, confirmation serveur, badge actualisé, historique `admin.merchant.status_changed` rafraîchi) ;
- suspension → session Web existante 403, nouvelle connexion Web 403, simulateur WhatsApp 403 ;
- suspendu → réactivation confirmée, session Web 200 ;
- motif court/factice refusé, SUPPORT sans action, erreurs 403/404/409/réseau, double soumission → un seul PATCH ;
- non-régression : dashboard C3, landing marchande, séparation des jetons, aucune exception React.

### 10.6 Responsive

`overflow-x = 0` mesuré à **390, 768, 1280 et 1440 px** sur la liste, la fiche et la modale. Table et historiques restent dans leur conteneur ; les filtres et la pagination passent en colonne sur mobile.

### 10.7 Fuite de données

- Aucun jeton, `Bearer`, mot de passe ou numéro complet détecté dans `dist/`, dans le code admin hors tests, ni dans les résultats E2E (hors motif factice de test local).
- Aucun appel à `/api/admin/merchants/{id}/phone` dans les scénarios E2E.
- Les numéros affichés restent ceux masqués par le backend (`••••…`), étiquetés « masqué ».
- Aucun secret dans les captures ou journaux.

### 10.8 Risques backend ouverts (non corrigés, non déclarés résolus)

| Risque | État | Preuve |
|---|---|---|
| Webhook WhatsApp Cloud | **Ouvert** — aucune garde `is_active` trouvée sur le chemin webhook/processing ; le simulateur est bien refusé (403) mais le webhook réel n’est pas confirmé comme bloqué | lecture `whatsapp_webhook.py`, `message_processor.py`, sonde locale |
| `/admin-actions` cible | **Ouvert** — pas de `db.get(User, user_id)` ni contrôle de rôle ; requête par `resource_id` arbitraire | lecture `admin_merchants.py` |
| Concurrence suspension/réactivation | **Ouvert** — pas de verrou ni de comparaison de version ; dernier commit gagne et deux audits sont écrits | lecture `admin_merchants.py`, E2E anti-double-soumission côté UI uniquement |
| Validation du motif | Écart documenté : frontend ≥ 15 caractères significatifs, backend `min_length=3` | lecture des deux couches |

Aucun correctif backend, migration ou test backend indépendant n’a été produit dans C4. Ces points restent à traiter dans une phase dédiée.

### 10.9 État Git et déploiement

- Branche `dev`, HEAD `0b263749a8347fd7d9be6af2271b3c1e6f17274a`.
- `git status --short --untracked-files=all` : 152 entrées (tout est non commité).
- Aucun commit, push, déploiement, migration, changement backend, Render ou Cloudflare.
- Services temporaires arrêtés (8001, 5174, 9222). Build `dist` non déployé.

### 10.10 Verdicts distincts

**1. Validation fonctionnelle frontend C4 : VALIDÉE.** Les cinq sous-phases sont livrées, les 114 tests unitaires et les 129 vérifications navigateur passent, le responsive et la non-régression sont confirmés, et aucune fuite de données sensibles n’est détectée.

**2. État de préparation à la production : NO-GO.** Les risques backend ouverts ci-dessus ne sont pas corrigés, les prérequis de déploiement documentés en C2/C3 (`VITE_API_URL`, fallback SPA, CORS, stratégie de session et en-têtes) restent à valider, et aucun déploiement ni commit n’est autorisé. C5 n’est pas commencée.
