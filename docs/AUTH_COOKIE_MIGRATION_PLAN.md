# Plan de migration JWT : localStorage → cookies HttpOnly

## État actuel

- Le jeton d'accès JWT est stocké côté navigateur dans `localStorage`
  (voir `src/lib/store.jsx`, `src/lib/apiClient.js`, `src/admin/auth/adminSession.js`).
- Le client envoie `Authorization: Bearer <token>` sur chaque requête.
- Le proxy Cloudflare (`functions/_lib/apiProxy.js`) relaie les en-têtes.
- Le backend (`backend/app/core/security.py`, routes `auth.py`) émet et valide le JWT.

## Risque identifié

Un XSS réussi peut lire le jeton dans `localStorage` et l'exfiltrer. La mitigation
actuelle repose sur la CSP stricte de `public/_headers` et sur l'absence de
`dangerouslySetInnerHTML`/`eval` dans le code applicatif.

## Stratégie cible (à implémenter en lot dédié)

1. Émettre le jeton d'accès dans un cookie `HttpOnly`, `Secure`, `SameSite=Lax`
   (ou `Strict` selon le flux OAuth/redirect), avec une durée courte (ex. 15 min).
2. Émettre un jeton de rafraîchissement dans un second cookie `HttpOnly`,
   `Secure`, `SameSite=Strict`, avec rotation et révocation côté serveur.
3. Supprimer toute lecture/écriture de `localStorage` pour les jetons ; conserver
   uniquement des informations non sensibles (préférences UI).
4. Adapter `src/lib/apiClient.js` pour ne plus attacher `Authorization` manuellement
   et pour gérer les 401 en déclenchant un refresh transparent.
5. Adapter le proxy Cloudflare pour transmettre les cookies (déjà le cas par
   défaut pour les requêtes same-origin `/api/*`).
6. Ajouter une protection CSRF pour les requêtes mutantes : double-submit cookie
   ou jeton synchronisé, validé par le backend.
7. Mettre à jour les tests frontend (`apiClient.test.js`, `merchantAuthFlow.test.js`,
   `adminSession.test.js`) et backend (`test_phase5_p0_auth_verification.py`, etc.).

## Pourquoi non implémenté dans ce lot

- Changement transversal touchant ~40 fichiers et ~200 tests.
- Risque élevé de régression sur le parcours d'authentification existant.
- Le proxy et le backend doivent être mis à jour de concert pour éviter un
  état incohérent.

## Première étape sûre réalisée dans ce lot

- Renforcement des en-têtes de sécurité backend (`X-Frame-Options: DENY`,
  `Permissions-Policy` restrictif) en complément de la CSP frontend.
- Aucun second mécanisme d'authentification concurrent n'a été introduit.
- Les parcours existants restent inchangés.

## Ce qui reste à faire

- Implémenter les cookies HttpOnly côté backend (routes login/refresh/logout).
- Adapter le client et le proxy.
- Ajouter la protection CSRF.
- Mettre à jour et exécuter la suite de tests.
- Valider en staging avant déploiement production.
