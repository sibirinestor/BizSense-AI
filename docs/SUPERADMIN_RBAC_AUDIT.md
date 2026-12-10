# SUPERADMIN — Audit RBAC approfondi

**Date :** 2026-12-10 · **Verdict : PASS** (matrice prouvée par tests adversariaux).

## 1. Architecture des permissions (rappel prouvé)

- Catalogue : `backend/app/core/rbac.py` (`Permission`, `ROLE_PERMISSIONS`, `ADMIN_PERMISSIONS`, `NON_DELEGABLE_PERMISSIONS`).
- Résolution effective : `backend/app/services/admin_permission_service.py` — `effective_permissions()` (overrides par rôle, jamais pour `merchant_owner` ni `super_admin`), `has_admin_permission()`.
- Garde backend : `require_admin_permission()` (`backend/app/api/deps.py`) — vérifie la permission, journalise tout refus (`admin.rbac.denied`), lève 403 sinon. Utilisée sur **chaque** endpoint Super Admin.
- Le frontend (`src/admin/lib/adminPermissions.js`) ne sert qu'à adapter l'UI : « Le backend reste l'autorité » (commentaire du fichier).

## 2. Matrice constatée par rôle (prouvée par tests)

| Permission | Marchand | Admin standard | Support | Super Admin |
|---|---|---|---|---|
| `admin:dashboard:read` | ✗ (401/403) | ✓ | ✓ | ✓ |
| `admin:user:read` | ✗ | ✓ | ✓ | ✓ |
| `admin:user:write` | ✗ | ✓ | ✗ | ✓ |
| `admin:business:read` | ✗ | ✓ | ✓ | ✓ |
| `admin:transaction:read` | ✗ | ✓ | ✗ | ✓ |
| `admin:whatsapp:read` / `admin:integration:read` | ✗ | ✓ | ✓ | ✓ |
| `admin:conversation:read` | ✗ | ✗ (non délégable) | ✗ | ✓ |
| `admin:audit:read` | ✗ | ✓ | ✗ | ✓ |
| `admin:role:manage` | ✗ | ✗ (non délégable) | ✗ | ✓ |
| `admin:settings:read` | ✗ | sur délégation | ✗ | ✓ |
| `admin:settings:write` | ✗ | ✗ (non délégable) | ✗ | ✓ |
| `admin:pii:phone:read` | ✗ | ✗ (non délégable) | ✗ | ✓ |
| `admin:subscription:read` | ✗ | ✓ | ✗ | ✓ |
| `admin:subscription:write` | ✗ | ✗ (non délégable) | ✗ | ✓ |
| `admin:billing:read` | ✗ | ✓ | ✗ | ✓ |
| `admin:content:write` | ✗ | ✗ (non délégable) | ✗ | ✓ |
| `admin:report:read` | ✗ | ✓ | ✗ | ✓ |
| `admin:support:manage` | ✗ | ✗ (socle support) | ✓ | ✓ |

Preuves : `test_admin_superadmin_hardening.py` — `test_anonymous_and_merchant_cannot_read_superadmin`, `test_standard_admin_reads_but_cannot_write_subscriptions`, `test_support_cannot_read_subscriptions_or_billing` (21 tests verts).

## 3. Escalade de privilèges — tentatives testées, toutes bloquées

| Tentative | Résultat | Preuve |
|---|---|---|
| Créer un compte `super_admin` via `POST /api/admin/roles/admins` | **400** + audit `admin.role.super_admin_creation_denied` | `admin_roles.py:create_admin` refuse explicitement `role == SUPER_ADMIN` |
| Promouvoir un admin existant en `super_admin` via PATCH | **400** + audit `admin.role.super_admin_promotion_denied` | `admin_roles.py:update_admin` |
| Un admin se change **son propre rôle** | **400** + audit `admin.role.self_change_denied` | même fonction |
| Déléguer une permission **non délégable** (`admin:subscription:write`, `admin:content:write`, `admin:settings:write`, `admin:role:manage`) via `PUT /api/admin/roles/permissions` | **400** + audit `admin.role.permission_delegation_denied` | double couche : route (`is_delegable_admin_permission`) **et** service (`set_role_permission` lève `ValueError`) |
| Ligne d'override insérée directement en base pour une permission non délégable | **Ignorée** à la résolution | `effective_permissions()` filtre `is_delegable_admin_permission` (défense en profondeur) |
| Accorder une permission marchande (`finance:read`…) à un rôle admin | **400** | `is_admin_permission` + refus des rôles `merchant_owner`/`super_admin` dans `set_role_permission` |
| Retirer les permissions du `super_admin` par override | **Impossible** | `effective_permissions()` retourne `ADMIN_PERMISSIONS` intégral pour `SUPER_ADMIN` (voie de récupération garantie) |

## 4. Session révoquée

- Révocation par incrément de `admin_token_version` : l'ancien jeton est rejeté (401) — prouvé par `test_revoked_admin_session_is_rejected`.
- Dernier super admin actif : protégé contre la désactivation et la perte de rôle (409, `count_active_super_admins`).
- Reset MFA : un admin ne peut pas réinitialiser **sa propre** MFA (400) ; la réinitialisation révoque aussi les sessions de la cible.

## 5. Opérations indirectes couvertes

- **Exports** : `ADMIN_REPORT_READ` exigée sur `/superadmin/exports/report.csv` ; l'ancien `/exports/report.csv` exige `ADMIN_DASHBOARD_READ` — les deux sont des permissions admin réelles, jamais marchandes.
- **Recherche globale** : chaque collection est filtrée par permission **avant** requête (cf. `SUPERADMIN_MULTITENANT_AUDIT.md`).
- **Actions de session** : révocation marchand exige `ADMIN_USER_WRITE` + motif ; révocation admin exige `ADMIN_ROLE_MANAGE`.
- **Legacy settings** (`PUT /subscriptions/plans`, `PUT /content/announcements`) : `ADMIN_SETTINGS_WRITE`, non délégable — pas de voie alternative pour écrire des plans hors table SQL (voir le risque résiduel double source dans `SUPERADMIN_CUTOVER_PLAN.md`).

## 6. Limite résiduelle (non bloquante)

- `admin:settings:write` et `admin:subscription:write` sont toutes deux super-admin-only : un super admin peut donc écrire dans **les deux sources** (table SQL et JSON settings). C'est cohérent côté permissions, mais c'est précisément ce qui rend la double source possible — traité par le plan de bascule, pas par le RBAC.
