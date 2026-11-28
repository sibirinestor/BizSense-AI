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

| Rôle | Portée | Description |
|---|---|---|
| `SUPER_ADMIN` | Plateforme | Contrôle global, gestion admins/rôles, paramètres sensibles, audit |
| `ADMIN` | Plateforme | Opérations plateforme selon permissions accordées |
| `SUPPORT` | Plateforme | Traitement tickets, accès minimal nécessaire, aucune gestion rôle sensible |
| `MERCHANT_OWNER` | Commerce | Propriétaire du commerce, accès complet aux données de son commerce |
| `MERCHANT_MEMBER` (futur) | Commerce | Accès limité selon permissions accordées par owner/admin autorisé |

> État actuel dépôt (2026-11-24) : RBAC serveur implémenté dans `app/core/rbac.py` et appliqué par `require_permission`. Les rôles réels sont `MERCHANT_OWNER`, `ADMIN`, `SUPPORT`. `SUPER_ADMIN` et `MERCHANT_MEMBER` restent des cibles non implémentées. L'isolation par commerce et l'audit sont testés.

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

### 5.1 État actuel
- JWT Bearer HS256, secret `AUTH_SECRET_KEY`, expiration configurable.
- Mots de passe bcrypt.
- Token frontend stocké en `localStorage` (constaté dans `apiClient.js` et indiqué en UI Settings).

### 5.2 Cible MVP
- Reset mot de passe : token à usage unique, courte durée, invalidation après usage.
- Vérification email/compte robuste.
- Rate limiting login/reset/verify.
- Verrouillage progressif ou délai après échecs répétés.
- Option cible prod : cookie `httpOnly`, `Secure`, `SameSite` + protection CSRF si cookie-based.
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
- [~] Rate limiting auth/webhooks : en mémoire uniquement, non partagé entre instances.
- [x] Ajouter reset password / révocation de sessions (jeton à usage unique + empreinte `pwd`).
- [x] Réponses génériques anti-énumération pour renvoi de vérification et mot de passe oublié.
- [ ] Masquer aussi l'existence d'un e-mail à l'inscription (`409` actuel).
- [x] Durcir CORS et config prod (validation `APP_ENV=production`).
- [x] Ajouter tests IDOR, RBAC, audit, auth abuse (isolation multi-tenant couverte).
- [ ] Documenter runbook incident et rotation secrets.
