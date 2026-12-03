# Security & Access — BizSense AI

**Date :** 2026-11-23
**Statut :** Référence sécurité/accès pour MVP.
**Objectif :** formaliser RBAC, isolation, audit, accès support et contrôles de sécurité avant extension Admin/Support.

## 1. Principes

- **Deny by default.** Tout endpoint sensible refuse l’accès sans authentification et autorisation explicites.
- **Contrôle serveur.** Le frontend n’est jamais une barrière de sécurité.
- **Moindre privilège.** Chaque rôle n’a que les permissions nécessaires.
- **Isolation stricte.** Un commerçant ne voit jamais les données d’un autre commerce.
- **Traçabilité.** Toute action sensible produit un événement d’audit.
- **Transparence.** Un service non vérifié n’est pas affiché comme opérationnel.

## 2. Rôles

Les libellés conceptuels historiques sont `MERCHANT_OWNER`, `SUPER_ADMIN`, etc. ; les valeurs enum backend actuelles sont `merchant_owner`, `super_admin`, `admin`, `support`. `scripts.create_super_admin` crée `UserRole.SUPER_ADMIN`.

| Rôle | Portée | Description |
|---|---|---|
| `SUPER_ADMIN` | Plateforme | Contrôle global, gestion admins/rôles, paramètres sensibles, audit |
| `ADMIN` | Plateforme | Opérations plateforme selon permissions accordées |
| `SUPPORT` | Plateforme | Traitement tickets, accès minimal nécessaire, aucune gestion rôle sensible |
| `MERCHANT_OWNER` | Commerce | Propriétaire du commerce, accès complet aux données de son commerce |
| `MERCHANT_MEMBER` (futur) | Commerce | Accès limité selon permissions accordées par owner/admin autorisé |

> **État réel du dépôt (Mission 1).** RBAC serveur implémenté dans `app/core/rbac.py`, appliqué par `require_permission` (marchand, `get_current_verified_user`) et `require_admin_permission` (admin, `get_current_admin_user`). **Rôles réels** (`UserRole`, enum valeurs minuscules) : `merchant_owner`, `admin`, `support`, `super_admin`. `MERCHANT_MEMBER` reste futur, non implémenté. `super_admin` **est implémenté**, n'a aucune permission marchande par défaut, et reçoit l'ensemble `ADMIN_PERMISSIONS`. `merchant_owner` a `FINANCE_READ`, `FINANCE_WRITE`, `RECONCILIATION_*`, `AUDIT_READ`, `AI_READ`. Permissions admin `ADMIN_*`, avec `NON_DELEGABLE_PERMISSIONS` : `ADMIN_ROLE_MANAGE`, `ADMIN_SETTINGS_WRITE`, `ADMIN_PII_PHONE_READ`, `ADMIN_CONVERSATION_READ`. `ADMIN_SETTINGS_WRITE` requis pour quotas IA (`PATCH /api/admin/ai-quotas`) et tarifs (`PUT /api/admin/ai-prices`). **Implémenté dans le code ; testé automatiquement (`test_admin_*`, `test_m4_security`, `test_phase16`) ; configuration production non vérifiée.** L'ancien texte disant `SUPER_ADMIN` non implémenté est obsolète.

## 3. Matrice de permissions (cible)

| Domaine | MERCHANT_OWNER | MERCHANT_MEMBER | SUPPORT | ADMIN | SUPER_ADMIN |
|---|---:|---:|---:|---:|---:|
| Voir son dashboard/comptes/transactions | Oui | Selon permission | Non (sauf ticket autorisé) | Non par défaut | Oui (contrôlé/audité) |
| Créer/modifier opérations de son commerce | Oui | Selon permission | Non | Non | Non (hors action support exceptionnelle tracée) |
| Gérer utilisateurs de son commerce | Oui | Non | Non | Non | Non |
| Voir liste utilisateurs/commerces plateforme | Non | Non | Limité (contexte ticket) | Oui | Oui |
| Suspendre/réactiver compte commerçant | Non | Non | Non | Oui | Oui |
| Gérer admins/rôles/permissions | Non | Non | Non | Limité/Non | Oui |
| Voir journal d’audit | Non | Non | Non | Oui (lecture) | Oui |
| Gérer tickets support | Non | Non | Oui | Oui | Oui |
| Voir notes internes ticket | Non | Non | Oui | Oui | Oui |
| Modifier paramètres sensibles plateforme | Non | Non | Non | Non | Oui |

Toute cellule “Oui (contrôlé/audité)” nécessite justification, enregistrement audit, et portée minimale.

## 4. Isolation des données commerçants

### 4.1 Règles
- Toute requête métier inclut un contexte d’autorisation serveur : `current_user`, rôle, `business_id` autorisé.
- Filtrer systématiquement par `business_id` en DB ; ne jamais faire confiance à un `business_id` client sans vérification.
- Réponses 404/403 ne doivent pas divulguer l’existence d’une ressource tierce.
- Les exports/rapports/analyses IA utilisent uniquement les données du commerce autorisé.

### 4.2 Cas support
- SUPPORT n’a pas accès global aux transactions.
- Accès possible uniquement via ticket lié, avec périmètre minimal (identité, commerce, métadonnées nécessaires, logs d’erreur non sensibles).
- Toute consultation exceptionnelle de données financières doit être : justifiée, approuvée selon politique, horodatée, auditée.

## 5. Authentification et sessions

### 5.1 Etat reel du code
- **JWT** HS256 (`AUTH_ALGORITHM=HS256`, fallback `JWT_ALGORITHM` constant), `AUTH_SECRET_KEY`, `sub`, `iat`, `exp`, `type`, `ver`, `jti`, empreinte `pwd`. Mots de passe bcrypt. `ACCESS_TOKEN_EXPIRE_MINUTES`, `ADMIN_ACCESS_TOKEN_EXPIRE_MINUTES`, restricted MFA tokens. Révocation `auth_token_version`, `admin_token_version`, `pwd`. `/api/auth/logout`, reset invalide sessions.
- **Sessions** : `app/core/session_cookies.py`. Navigateur marchand + admin : cookie `HttpOnly`, `Secure` hors environnements locaux, `SameSite=lax`, `path=/`, `bizsense_session` / `bizsense_admin_session`, presence cookies, **CSRF double-soumission** cookie + `X-CSRF-Token`, safe methods exemptées, `X-BizSense-Session-Mode=cookie`. **Bearer reste pour clients API non navigateur.** `src/lib/api.js` : navigateur token store `null`, session cookie `HttpOnly`, CSRF ; `createTokenStore`/`localStorage` seulement non-navigateur. La doc historique `localStorage` est obsolète. **Non vérifié en production.**
- **MFA** admin : `app/core/mfa.py`, TOTP RFC 6238, `mfa_enabled`, `mfa_secret`, `mfa_pending_secret`, `mfa_recovery_codes_json`, recovery hashes SHA-256 consommés, `/api/admin/auth/mfa/setup|activate|enable|disable`, `/mfa/reset`, `ADMIN_MFA_REQUIRED_IN_PRODUCTION`, `ADMIN_MFA_ENROLLMENT_TTL_MINUTES`, `ADMIN_MFA_ACTIVATION_TTL_MINUTES`. `admin_mfa_enrollment`/`admin_mfa_activation` ne valent pas session admin. Production MFA non vérifiée.
- **Multi-tenant** : `authorization_service`, `business_id` serveur, `current_user`, `has_proven_phone`, 404/403 sans fuite, scope admin, `ADMIN_PII_PHONE_READ` + motif, audit.
- **Secrets** : `.env`, `.env.example` placeholders, `sync:false`, `AUTH_SECRET_KEY`, `PROXY_SHARED_SECRET`, provider keys, SMTP, Meta, `RODIUM_API_KEY`, DB `DATABASE_URL` Neon TLS, no secret frontend/logs/audit, strict `APP_ENV=production`.
- **Logging/audit** : `core/logging_setup`, `core/observability`, `X-Request-ID`, JSON redaction, no prompts/secrets/PII, `audit_logs`, `record_audit`, append-only `0024`, no update/delete API + DB triggers.
- **Production** : implémenté dans code; testé auto; configuré `render.yaml`; **validé production non vérifié**.

### 5.2 Cible MVP
- Reset mot de passe : token à usage unique, courte durée, invalidation après usage.
- Vérification email/compte robuste ; email separate du numéro WhatsApp OTP.
- Rate limiting login/reset/verify + `SharedRateLimiter`, `rate_limit_counters`, audit.
- `APP_ENV=production`, CORS strict, `PROXY_SHARED_SECRET`, `X-BizSense-Proxy-Secret`, Cloudflare proxy, Meta HMAC.
- Verrouillage progressif ou délai après échecs répétés si pas déjà couvert.
- Cookie `httpOnly`, `Secure`, `SameSite` + CSRF **déjà implémenté navigateur** ; re-test prod.
- Rotation/invalidation sessions sur changement mot de passe ou action admin sensible.

## 6. Journal d’audit

### 6.1 Événements minimum
- Auth : login succès/échec, logout, reset demandé/réussi, vérification.
- Comptes : création utilisateur, activation/suspension/réactivation.
- RBAC : création admin, changement rôle/permission.
- Financier : création/confirmation/annulation/correction transaction, déclaration solde, clôture rapprochement.
- Support : création ticket, changement statut/priorité, consultation exceptionnelle.
- Système : changement paramètre sensible, échec intégration critique.

### 6.2 Schéma cible `audit_logs`
- `id`, `occurred_at`, `actor_user_id`, `actor_role`, `business_id` nullable, `action`, `resource_type`, `resource_id`, `status`, `ip_address` nullable, `user_agent` nullable, `metadata_json` (minimisé), `severity`.
- Append-only logique : pas d’UPDATE/DELETE via API standard.
- Rétention et accès restreints (ADMIN lecture, SUPER_ADMIN gestion politique).

## 7. Sécurité applicative

| Risque | Contrôle |
|---|---|
| IDOR / cross-business | Vérification ownership/permission sur chaque ressource |
| Injection / payload invalide | Pydantic, validation stricte, ORM paramétré |
| Brute force login | Rate limit + backoff + audit échecs |
| Fuite secrets | `.env`, pas de clé en frontend, rotation, secret fort en prod |
| CORS permissif | Origines par env, pas de wildcard avec credentials en prod |
| XSS/affichage non sûr | Échappement React par défaut, prudence sur HTML brut |
| Webhook spoof/replay | Vérification signature Meta, idempotence event/message ID |
| Actions financières non traçables | Audit log + statuts correction/remplacement |
| Support sur-privilégié | Portée ticket, notes internes séparées, audit consultations |

## 8. Sécurité IA

- Provider abstrait ; clés uniquement backend.
- Entrée IA = snapshot structuré minimal du commerce courant.
- Sortie validée par schéma : `facts`, `hypotheses`, `missing_data`, `actions_to_verify`.
- Interdits explicites dans prompt système et tests.
- Aucune écriture DB déclenchée par texte libre IA sans confirmation métier.
- En cas d’indisponibilité provider : état “indisponible”, pas de faux succès.

## 9. Checklist de mise en œuvre

- [x] Ajouter RBAC modèle + dépendances d’autorisation.
- [x] Ajouter `audit_logs` + service d’instrumentation.
- [x] Protéger endpoints sensibles par permissions.
- [x] Rate limiting auth/webhooks : `SharedRateLimiter` DB (`rate_limit_counters`) + mémoire fallback ; **multi-instance non prouvé en production**.
- [x] Ajouter reset password / révocation de sessions (jeton à usage unique + empreinte `pwd`).
- [x] Réponses génériques anti-énumération pour renvoi de vérification et mot de passe oublié.
- [x] Inscription non-énumérative : identité existante renvoie réponse générique sans changement ; `ACCOUNT_EXISTS_MESSAGE` reste sur changement e-mail/numéro authentifié.
- [x] Durcir CORS et config prod (validation `APP_ENV=production`).
- [x] Ajouter tests IDOR, RBAC, audit, auth abuse (isolation multi-tenant couverte).
- [ ] Documenter runbook incident et rotation secrets.
