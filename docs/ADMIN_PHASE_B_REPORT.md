# Phase B — Rapport de livraison backend administration

**Date :** 2026-11-25  
**Périmètre :** backend uniquement. Aucun frontend, aucun déploiement, aucune migration de production.

## 1. Fichiers créés et modifiés

### Créés

- `backend/alembic/versions/0013_admin_foundation.py`
- `backend/app/models/admin.py`
- `backend/app/services/admin_permission_service.py`
- `backend/app/services/admin_query_service.py`
- `backend/app/services/admin_supervision_service.py`
- `backend/app/api/routes/admin_auth.py`
- `backend/app/api/routes/admin_dashboard.py`
- `backend/app/api/routes/admin_merchants.py`
- `backend/app/api/routes/admin_businesses.py`
- `backend/app/api/routes/admin_transactions.py`
- `backend/app/api/routes/admin_whatsapp.py`
- `backend/app/api/routes/admin_integrations.py`
- `backend/app/api/routes/admin_audit_logs.py`
- `backend/app/api/routes/admin_roles.py`
- `backend/app/api/routes/admin_settings.py`
- `backend/scripts/create_super_admin.py`
- `backend/app/tests/test_admin_migration.py`
- `backend/app/tests/test_admin_bootstrap.py`
- `backend/app/tests/test_admin_auth.py`
- `backend/app/tests/test_admin_dashboard.py`
- `backend/app/tests/test_admin_supervision.py`
- `backend/app/tests/test_admin_whatsapp.py`
- `backend/app/tests/test_admin_roles_settings.py`
- `docs/superpowers/plans/2026-11-25-admin-backend.md`
- `docs/ADMIN_PHASE_B_REPORT.md`

### Modifiés

- `backend/app/models/enums.py` — ajout de `UserRole.SUPER_ADMIN`.
- `backend/app/models/merchant.py` — colonne `admin_token_version`.
- `backend/app/models/__init__.py` — export des nouveaux modèles.
- `backend/app/core/rbac.py` — permissions `admin:*`, matrix des rôles, whitelist.
- `backend/app/core/security.py` — `create_admin_access_token`, `decode_admin_access_token`.
- `backend/app/api/deps.py` — `get_current_admin_user`, `require_admin_permission`.
- `backend/app/main.py` — enregistrement des 10 routeurs admin.

**Note :** `backend/app/tests/test_migration_0013_admin_foundation.py` et l’usage du mode batch SQLite dans la migration 0013 sont présents dans l’arbre de travail mais n’ont pas été écrits au cours de mes éditions ; je les ai conservés sans les écraser.

## 2. Migration `0013_admin_foundation`

- `down_revision = 0012_phase2_phone_verification`.
- Ajoute `users.admin_token_version` (défaut `0`).
- Crée `platform_settings` (clé, JSON, version, `updated_by_user_id`, timestamps).
- Crée `role_permission_overrides` (rôle, permission, `enabled`, `updated_by_user_id`, timestamp), avec index et contrainte d’unicité `(role, permission)`.
- Additive et réversible : `downgrade()` supprime uniquement ces objets.
- Aucune donnée métier réécrite, aucun compte fusionné ou supprimé.

Vérifications : `alembic upgrade head`, `alembic current`, `alembic downgrade 0012`, puis `upgrade head` sur SQLite — OK. Les tests de round-trip SQLite de `test_migration_0013_admin_foundation.py` passent (3 passed, 1 skipped PostgreSQL).

## 3. Bootstrap du premier SUPER_ADMIN

Commande exacte :

```bash
cd "/home/nestor/Documents/Bizsense ai/backend"
.venv/bin/python -m scripts.create_super_admin
```

La CLI demande interactivement l’e-mail, le nom affiché et le mot de passe via `getpass`. Elle refuse :

- tout mot de passe court (< 12 caractères) ou faible ;
- toute seconde création tant qu’un SUPER_ADMIN actif existe ;
- tout e-mail déjà utilisé.

Elle crée le compte avec `role=SUPER_ADMIN`, `is_active=True`, `is_verified=True`, `admin_token_version=0`, et journalise `admin.bootstrap_super_admin`. Le mot de passe n’est jamais affiché ni passé en argument.

## 4. Sécurité des tokens

- Token commerçant : type `access`, inchangé.
- Token admin : type `admin_access`, claims `ver` et `jti`.
- `get_current_admin_user` refuse : token absent, type `access`, rôle `MERCHANT_OWNER`, compte inactif, `ver` différent de `users.admin_token_version`, empreinte de mot de passe obsolète.
- `get_current_user` (routes commerçant) continue d’exiger le type `access` : un token admin est rejeté.
- Logout, révocation de session, désactivation, changement de rôle et suspension incrémentent `admin_token_version` : tous les jetons existants deviennent invalides.

## 5. Permissions effectives

| Permission | SUPER_ADMIN | ADMIN | SUPPORT | MERCHANT_OWNER |
|---|---|---|---|---|
| `admin:dashboard:read` | ✅ | ✅ | ✅ | ❌ |
| `admin:user:read` | ✅ | ✅ | ✅ | ❌ |
| `admin:user:write` | ✅ | ✅ | ❌ | ❌ |
| `admin:business:read` | ✅ | ✅ | ✅ | ❌ |
| `admin:transaction:read` | ✅ | ✅ | ❌ | ❌ |
| `admin:whatsapp:read` | ✅ | ✅ | ✅ | ❌ |
| `admin:conversation:read` | ✅ | ❌ (activable) | ❌ | ❌ |
| `admin:integration:read` | ✅ | ✅ | ✅ | ❌ |
| `admin:audit:read` | ✅ | ✅ | ❌ | ❌ |
| `admin:role:manage` | ✅ | ❌ | ❌ | ❌ |
| `admin:settings:read/write` | ✅ | ❌ | ❌ | ❌ |
| Permissions finance / commerçant | ❌ | ❌ | ❌ | ✅ (inchangé) |

Les overrides en base ne peuvent basculer que des permissions `admin:*`. `finance:*`, `reconciliation:*`, `audit:read` commerçant et `ai_analysis:*` ne sont jamais accordables à un rôle admin via l’interface. `SUPER_ADMIN` ne peut pas être privé de ses permissions par un override.

## 6. Routes livrées

- `POST /api/admin/auth/login` · `POST /api/admin/auth/logout` · `GET /api/admin/auth/me`
- `GET /api/admin/dashboard`
- `GET /api/admin/merchants` · `GET /api/admin/merchants/{id}` · `PATCH /api/admin/merchants/{id}` · `PATCH /api/admin/merchants/{id}/status` · `GET /api/admin/merchants/{id}/security-events` · `GET /api/admin/merchants/{id}/admin-actions`
- `GET /api/admin/businesses` · `GET /api/admin/businesses/{id}`
- `GET /api/admin/transactions` · `GET /api/admin/transactions/{id}` (lecture seule)
- `GET /api/admin/whatsapp/status` · `GET /api/admin/whatsapp/conversations` · `GET /api/admin/whatsapp/conversations/{id}` (motif obligatoire + audit)
- `GET /api/admin/integrations`
- `GET /api/admin/audit-logs`
- `GET /api/admin/roles` · `GET/PUT /api/admin/roles/permissions` · `GET/POST/PATCH /api/admin/roles/admins` · `POST /api/admin/roles/admins/{id}/revoke-sessions`
- `GET/PATCH /api/admin/settings`

## 7. Tests

- **Backend : 510 passed, 4 skipped** (`BIZ_TEST_DB_PATH=/tmp/bizsense-phaseb-full.db .venv/bin/pytest --disable-warnings`).
  - 4 skipped : tests PostgreSQL nécessitant `BIZSENSE_TEST_POSTGRES_URL`.
- **Frontend : 38 passed** (`npm test`), build Vite ✅ 64 modules (`npm run build`).
- Tests dédiés ajoutés : auth/séparation des tokens, bootstrap, permissions, dashboard réel, supervision cross-commerces, WhatsApp/masquage/audit, rôles/paramètres, migration SQLite.

## 8. Risques restants

- **PostgreSQL non vérifié ici** : aucun identifiant local disponible. Le test dédié est skippé ; la validation PostgreSQL reste à faire avant livraison production.
- **Limiteur de connexion en mémoire** : identique au limiteur existant ; Redis nécessaire si plusieurs workers.
- **2FA absente** : reportée en Phase B2 par décision validée ; ne pas la présenter comme disponible.
- **JWT côté navigateur** : le stockage `localStorage` reste un risque connu ; le frontend admin devra utiliser `bizsense.admin.token` et pourra être renforcé plus tard (cookies httpOnly).
- **Pas de suppression** : aucune endpoint admin ne supprime un compte ou une donnée financière.
- **Secrets** : non exposés ; `platform_settings` est strictement limité à des clés non secrètes.
- **Aucun déploiement, aucune migration Render** : aucune base de production n’a été touchée.

## Statut

- **Live** : backend Phase B compilé et testé ; migration SQLite validée ; routes admin opérationnelles en local.
- **Simulé** : intégrations externes rapportées `configured_unverified` sans appel réseau ; aucune statist fictive.
- **Absent** : frontend admin, 2FA, validation PostgreSQL, déploiement.
