# Super Admin BizSense AI — Sécurité

## Contrôles en place (réels)
- **Auth admin séparée** : routes `/api/admin/auth/*`, jeton admin distinct, cookie HttpOnly + CSRF (`bizsense_admin_csrf`) côté navigateur, fallback bearer pour tests/outils.
- **MFA TOTP** : enrôlement/activation/vérification admin (existant), codes de récupération hashés.
- **RBAC backend** : `require_admin_permission` sur chaque endpoint ; matrice dans `app/core/rbac.py`. Le front n’est pas une barrière de sécurité.
- **Permissions non délégables** : role manage, settings write, PII phone read, conversation read, subscription write, content write.
- **Audit append-only** : `record_audit` sur actions sensibles et refus (RBAC deny, création plan, assignation, export, annonce, révocation session, etc.). Métadonnées redactées.
- **PII** : téléphone masqué par défaut ; révélation complète uniquement avec permission `admin:pii:phone:read` + motif + audit.
- **Moindre privilège** : support/admin n’ont pas les écritures sensibles ; marchand n’a aucun accès admin.
- **Isolation** : requêtes admin limitées aux modèles nécessaires ; aucune route d’écriture des transactions financières marchandes.
- **Anti-abus** : rate limiting login (existant), validation Pydantic (`extra=forbid` sur nouveaux endpoints), pagination bornée.
- **Secrets** : aucun secret/token/mot de passe renvoyé. Les endpoints settings exposent des valeurs non secrètes (clés autorisées).
- **CORS / cookies** : configuration existante (cookies secure/samesite selon env, CSRF sur mutations cookie-mode).

## Menaces traitées
- Escalade front-only : bloquée par garde backend 403.
- Accès marchand aux routes admin : 401/403.
- Exposition PII : masquage + motif + audit.
- Actions destructrices non tracées : audit obligatoire sur écritures sensibles.
- Faux paiements : aucun prestataire, statut `not_configured`, aucune simulation « payé ».

## Limites / points à durcir (backlog)
- Pas de gestion IP allow/deny en UI (rate limit seulement).
- Pas d’alerting temps réel (email/Slack) sur événements critiques.
- Pas de rotation automatique des secrets ni coffre dédié dans le périmètre de cette console.
- Recherche globale : limitée et permission-aware, mais sans indexation dédiée (requêtes `ilike`).
- Les endpoints legacy `/subscriptions/plans` (JSON settings) coexistent avec `/superadmin/plans` (table) : la UI utilise la table ; prévoir dépréciation du legacy.
