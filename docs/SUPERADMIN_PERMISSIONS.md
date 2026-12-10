# Super Admin BizSense AI — Permissions

Source de vérité : `backend/app/core/rbac.py`. Le frontend ne fait que masquer/afficher ; chaque endpoint admin vérifie la permission côté backend (`require_admin_permission` / garde explicite). Les refus sont audités.

## Rôles
- `super_admin` : toutes les permissions `ADMIN_*`.
- `admin` : permissions lecture/gestion opérationnelle (pas settings write, pas role manage, pas PII, pas conversation read, pas subscription/content write).
- `support` : lecture limitée + `admin:support:manage` (pas finance marchande, pas audit global complet hors besoin).
- `merchant_owner` : aucune permission admin.

## Permissions admin (catalogue)
| Permission | Sens | Délégable | Notes |
|---|---|---:|---|
| `admin:dashboard:read` | Vue d’ensemble | oui | |
| `admin:user:read` | Lire commerçants | oui | |
| `admin:user:write` | Modifier/suspendre/révoquer sessions | oui | motif obligatoire sur actions sensibles |
| `admin:business:read` | Lire entreprises | oui | |
| `admin:transaction:read` | Lire transactions | oui | lecture seule, aucune écriture financière |
| `admin:whatsapp:read` | Supervision WhatsApp | oui | contenu conversation protégé séparément |
| `admin:conversation:read` | Lire contenu conversations | **non** | motif requis côté endpoint |
| `admin:integration:read` | Intégrations/monitoring | oui | |
| `admin:audit:read` | Audit/sécurité | oui | |
| `admin:role:manage` | Rôles/comptes admin | **non** | critique |
| `admin:settings:read` | Lire paramètres | oui | |
| `admin:settings:write` | Modifier paramètres | **non** | critique |
| `admin:pii:phone:read` | Révéler téléphone | **non** | motif + audit |
| `admin:subscription:read` | Lire plans/abonnements | oui | |
| `admin:subscription:write` | Créer/modifier plans/assignations | **non** | motif sur assignation + audit |
| `admin:billing:read` | Lire facturation | oui | |
| `admin:content:write` | Publier annonces/contenu | **non** | audit |
| `admin:report:read` | Rapports/exports | oui | export audité |
| `admin:support:manage` | Gérer tickets support | oui | |

## Matrice par défaut
- **super_admin** : tout ci-dessus.
- **admin** : dashboard/read, user read/write, business read, transaction read, whatsapp read, integration read, audit read, subscription read, billing read, report read.
- **support** : dashboard read, user read, business read, whatsapp read, integration read, support manage (+ `support:context:read`).

## Règles d’application
- Aucun endpoint admin sans garde backend.
- Toute action sensible écrit un audit (`record_audit`) avec acteur, cible, statut, métadonnées non sensibles.
- Les secrets (clés API, tokens, mots de passe) ne sont jamais renvoyés par les endpoints.
- L’IDOR est limité par le modèle (admin global) mais les ressources sont résolues explicitement ; les marchands n’ont aucun accès aux routes `/api/admin/*`.
- MFA requise pour les rôles admin (flux existant).
