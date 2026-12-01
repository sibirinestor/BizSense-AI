# Phase B — Admin Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the server-side foundation for an independent BizSense AI administration area: SUPER_ADMIN bootstrap, admin-only tokens with server-side revocation, admin permissions, `/api/admin/*` supervision endpoints, audit trail, platform settings, migration `0013`, and tests.

**Architecture:** FastAPI additive routers under `/api/admin`, a dedicated `admin_access` JWT verified against `users.admin_token_version`, a DB-backed permission override layer that can only toggle admin permissions (never merchant-finance permissions), and read-only supervision queries that reuse existing services and never mutate financial data.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Pydantic, pytest, SQLite (tests) / PostgreSQL (production), bcrypt, PyJWT.

**Spec:** `docs/ADMIN_PHASE_A_REPORT.md` (validated 2026-11-25) and the user's Phase A validation message.

## Global Constraints

- No public admin registration; no frontend role escalation.
- Never accept a merchant `access` token on `/api/admin/*`; never accept an `admin_access` token on merchant routes without an explicit business permission check.
- Token type is exactly `admin_access` and carries `ver` + `jti`; `admin_token_version` is checked on every admin request.
- Logout, session revoke, deactivation, and password change invalidate old admin tokens by incrementing `admin_token_version`.
- SUPPORT sees conversation metadata only; message bodies require `ADMIN_CONVERSATION_READ` + mandatory `reason` query parameter + audit row.
- No direct mutation of amounts, balances, validated transactions, sales, or closes from admin endpoints; corrections go through existing services.
- Migration `0013` sits above `0012_phase2_phone_verification`; never modify `0001`–`0012` or the user's untracked identity/phone work.
- Migration must be additive, reversible, and verified on SQLite and PostgreSQL; never run it on production Render.
- No secrets in `platform_settings`; whitelist keys only.
- No 2FA in Phase B (deferred to B2, not claimed as available).
- No frontend work in Phase B.

---

### Task 1: Migration 0013 and models

**Files:**
- Create: `backend/alembic/versions/0013_admin_foundation.py`
- Modify: `backend/app/models/enums.py:4-7`
- Modify: `backend/app/models/merchant.py:20-49`
- Create: `backend/app/models/admin.py`
- Modify: `backend/app/models/__init__.py`
- Test: `backend/app/tests/test_admin_migration.py`

**Interfaces:**
- Consumes: migration head `0012_phase2_phone_verification`.
- Produces: `UserRole.SUPER_ADMIN`, `User.admin_token_version`, `PlatformSetting`, `RolePermissionOverride`.

- [ ] **Step 1: Write the failing migration/model test**

```python
def test_admin_schema_objects_exist(db_session):
    from app.models.admin import PlatformSetting, RolePermissionOverride
    from app.models.enums import UserRole
    assert UserRole.SUPER_ADMIN.value == "super_admin"
    assert hasattr(db_session.get("User", "missing") or UserPlaceholder(), "admin_token_version")
```

- [ ] **Step 2: Run it and verify it fails** with `ImportError`/`AttributeError`.

- [ ] **Step 3: Add `SUPER_ADMIN` to `UserRole` and `admin_token_version` to `User`**

```python
class UserRole(str, enum.Enum):
    MERCHANT_OWNER = "merchant_owner"
    ADMIN = "admin"
    SUPPORT = "support"
    SUPER_ADMIN = "super_admin"
```

```python
admin_token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
```

- [ ] **Step 4: Create `backend/app/models/admin.py`**

```python
class PlatformSetting(Base):
    __tablename__ = "platform_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class RolePermissionOverride(Base):
    __tablename__ = "role_permission_overrides"
    role: Mapped[str] = mapped_column(String(32), primary_key=True)
    permission: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
```

- [ ] **Step 5: Write migration `0013_admin_foundation.py`**

```python
revision = "0013_admin_foundation"
down_revision = "0012_phase2_phone_verification"

def upgrade():
    # guarded add_column admin_token_version on users
    # guarded create_table platform_settings + index on updated_by
    # guarded create_table role_permission_overrides

def downgrade():
    # drop role_permission_overrides, platform_settings, admin_token_version
    # in reverse order, guarded by inspector
```

Use the same `_has_table` / `_has_column` / `_has_index` helpers as `0012`. No data rewrite, no merge, no delete.

- [ ] **Step 6: Export the new models** in `models/__init__.py` and verify `create_all()` on the test DB contains the new columns/tables.

- [ ] **Step 7: Run the test and the full backend suite**; both must pass.

- [ ] **Step 8: Verify PostgreSQL up/down** with a temporary local database URL (no production), then downgrade and upgrade again.

- [ ] **Step 9: Commit** the migration, models, and test.

---

### Task 2: Admin token type and verification

**Files:**
- Modify: `backend/app/core/security.py`
- Modify: `backend/app/api/deps.py`
- Test: `backend/app/tests/test_admin_auth.py`

**Interfaces:**
- Consumes: `User`, `decode_access_token`.
- Produces: `create_admin_access_token(subject, version, hashed_password) -> (str,int)`, `get_current_admin_user`, `require_admin_permission`.

- [ ] **Step 1: Write failing tests for token separation**

```python
def test_merchant_token_rejected_on_admin_route(client, auth_headers):
    r = client.get("/api/admin/me", headers=auth_headers)
    assert r.status_code in (401, 403)

def test_admin_token_rejected_on_merchant_route(admin_headers, client):
    r = client.get("/api/auth/me", headers=admin_headers)
    assert r.status_code in (401, 403)
```

- [ ] **Step 2: Add `create_admin_access_token`**

```python
def create_admin_access_token(*, subject, version, hashed_password=None):
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.auth_access_token_expire_minutes)
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "type": "admin_access",
        "ver": int(version),
        "jti": uuid4().hex,
    }
    if hashed_password is not None:
        payload["pwd"] = password_fingerprint(hashed_password)
    return jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm), settings.auth_access_token_expire_minutes * 60
```

- [ ] **Step 3: Add `decode_admin_access_token`** that requires `type == "admin_access"`, `ver` integer, and `jti` non-empty. Keep `decode_access_token` requiring `type == "access"` so merchant tokens remain incompatible.

- [ ] **Step 4: Add `get_current_admin_user`** in `deps.py`: decode admin token, load user, verify `user.role != MERCHANT_OWNER`, `user.is_active`, `payload.ver == user.admin_token_version`, and `pwd` fingerprint when present. Returns the user.

- [ ] **Step 5: Add `require_admin_permission(permission)`** wrapping `get_current_admin_user` and `app.services.admin_permission_service.has_admin_permission`.

- [ ] **Step 6: Ensure `get_current_user` rejects `admin_access` tokens** through the unchanged `decode_access_token` type check; add a test that a merchant route with an admin token returns 401.

- [ ] **Step 7: Run tests; verify merchant suite unchanged. Commit.**

---

### Task 3: Admin permission matrix and override service

**Files:**
- Modify: `backend/app/core/rbac.py`
- Create: `backend/app/services/admin_permission_service.py`
- Test: `backend/app/tests/test_admin_permissions.py`

**Interfaces:**
- Consumes: `RolePermissionOverride`, `Permission`, `ROLE_PERMISSIONS`.
- Produces: `ADMIN_PERMISSIONS`, `is_admin_permission`, `has_admin_permission(db,user,permission)`, `set_role_permission(db,role,permission,enabled,actor)`, `effective_permissions(db,role)`.

- [ ] **Step 1: Extend `Permission` with admin permissions**

```python
ADMIN_DASHBOARD_READ = "admin:dashboard:read"
ADMIN_USER_READ = "admin:user:read"
ADMIN_USER_WRITE = "admin:user:write"
ADMIN_BUSINESS_READ = "admin:business:read"
ADMIN_TRANSACTION_READ = "admin:transaction:read"
ADMIN_WHATSAPP_READ = "admin:whatsapp:read"
ADMIN_CONVERSATION_READ = "admin:conversation:read"
ADMIN_INTEGRATION_READ = "admin:integration:read"
ADMIN_AUDIT_READ = "admin:audit:read"
ADMIN_ROLE_MANAGE = "admin:role:manage"
ADMIN_SETTINGS_READ = "admin:settings:read"
ADMIN_SETTINGS_WRITE = "admin:settings:write"
```

- [ ] **Step 2: Update `ROLE_PERMISSIONS` without touching `MERCHANT_OWNER`**

```python
UserRole.ADMIN: frozenset({...all read perms except ROLE/SETTINGS...}),
UserRole.SUPPORT: frozenset({Permission.SUPPORT_CONTEXT_READ, Permission.ADMIN_DASHBOARD_READ, Permission.ADMIN_USER_READ, Permission.ADMIN_BUSINESS_READ, Permission.ADMIN_WHATSAPP_READ, Permission.ADMIN_INTEGRATION_READ}),
UserRole.SUPER_ADMIN: frozenset(ADMIN_PERMISSIONS),
```

`ADMIN_PERMISSIONS` is the whitelist used by the override service; finance permissions are never in it.

- [ ] **Step 3: Implement the DB-aware resolver**

```python
def effective_permissions(db: Session, role: UserRole | str) -> frozenset[Permission]:
    base = set(ROLE_PERMISSIONS.get(normalized, frozenset()))
    for row in db.query(RolePermissionOverride).filter_by(role=normalized.value).all():
        try:
            perm = Permission(row.permission)
        except ValueError:
            continue
        if perm not in ADMIN_PERMISSIONS:
            continue  # overrides can never grant finance permissions
        if row.enabled:
            base.add(perm)
        else:
            base.discard(perm)
    return frozenset(base)
```

`has_admin_permission(db, user, permission)` returns `permission in effective_permissions(db, user.role)`.

- [ ] **Step 4: Implement `set_role_permission`** refusing non-admin permissions and recording an audit row with actor + role + permission + enabled.

- [ ] **Step 5: Write tests for override whitelist, SUPPORT metadata-only, and no finance escalation. Commit.**

---

### Task 4: Admin bootstrap CLI

**Files:**
- Create: `backend/scripts/create_super_admin.py`
- Test: `backend/app/tests/test_admin_bootstrap.py`

- [ ] **Step 1: Write a test that calling bootstrap twice fails** and that the created user has `role=SUPER_ADMIN`, `is_active=True`, `is_verified=True`, `admin_token_version=0`.

- [ ] **Step 2: Implement the CLI**

```python
# Usage: .venv/bin/python -m scripts.create_super_admin
# Interactive prompts: email, display_name, getpass.getpass("Mot de passe admin: ")
# Refuse if any active SUPER_ADMIN exists.
# Password validated: >= 12 chars, not a known default, confirmation match.
# Creates User(role=SUPER_ADMIN, is_active=True, is_verified=True, verified_at=utcnow()).
# record_audit(action="admin.bootstrap_super_admin", resource_type="user", actor=user).
# Prints only the created email; never prints the password.
```

Add `if __name__ == "__main__": main()` and a `bootstrap_super_admin(db, email, display_name, password)` function that the test imports directly.

- [ ] **Step 3: Verify no default password and no CLI password argument** (getpass only). Commit.

---

### Task 5: Admin auth routes

**Files:**
- Create: `backend/app/api/routes/admin_auth.py`
- Create: `backend/app/api/routes/__init__.py` if needed
- Modify: `backend/app/main.py`
- Test: extends `test_admin_auth.py`

Endpoints:
- `POST /api/admin/auth/login` → `{access_token, token_type:"admin_access", expires_in, role}`
- `POST /api/admin/auth/logout` (auth) → `{ok:true}`, increments `admin_token_version`
- `GET /api/admin/auth/me` (auth) → `{id,email,display_name,role,is_active,permissions}`

Rules: separate `LoginRateLimiter` instance; merchant role refused with 403; inactive refused; audit success/failure/blocked.

- [ ] **Step 1: Write failing tests** for login success, merchant login refusal, wrong password audit, logout invalidation, rate limit.

- [ ] **Step 2: Implement routes using existing `verify_password`, `create_admin_access_token`, `record_audit`.**

- [ ] **Step 3: Register router in `main.py`. Run tests. Commit.**

---

### Task 6: Admin dashboard and supervision queries

**Files:**
- Create: `backend/app/services/admin_supervision_service.py`
- Create: `backend/app/api/routes/admin_dashboard.py`
- Test: `backend/app/tests/test_admin_dashboard.py`

**Interfaces:** `get_dashboard(db) -> dict` with real counts only; zero means an actual zero, never placeholder.

Metrics: merchants, active, suspended, businesses, new today, new this week, transactions, conversations, closes, incomplete closes, recent technical errors. Series: registrations 7d, activity 7d, status split, transaction types, channel split.

- [ ] **Step 1: Write a test that seeds 2 merchants/1 business/3 transactions and asserts exact counts.**

- [ ] **Step 2: Implement aggregation with SQLAlchemy `func.count`, `func.date`, grouped queries.**

- [ ] **Step 3: Implement `GET /api/admin/dashboard` guarded by `ADMIN_DASHBOARD_READ`. Commit.**

---

### Task 7: Merchants, businesses, transactions supervision

**Files:**
- Create: `backend/app/api/routes/admin_merchants.py`
- Create: `backend/app/api/routes/admin_businesses.py`
- Create: `backend/app/api/routes/admin_transactions.py`
- Test: `backend/app/tests/test_admin_supervision.py`

Contracts:
- `GET /api/admin/merchants?search=&status=&from=&to=&page=&page_size=` → paginated list; no `hashed_password`, tokens, or codes.
- `PATCH /api/admin/merchants/{id}/status` body `{status:"suspended"|"active", reason: str}` → requires `ADMIN_USER_WRITE`, refuses deactivating last active SUPER_ADMIN, logs audit, increments `admin_token_version` when suspending.
- `GET /api/admin/businesses` / `{id}` → read-only detail with owner, city, currency, transaction count, identities.
- `GET /api/admin/transactions?business_id=&type=&channel=&status=&from=&to=&page=&page_size=` → read-only; no write endpoints.

- [ ] **Step 1: Write tests for search/filter/pagination, suspension with reason, last-super-admin protection, no secret fields, transaction read-only.**

- [ ] **Step 2: Implement routes with explicit column allowlists in responses. Commit.**

---

### Task 8: WhatsApp, integrations, conversations, audit logs

**Files:**
- Create: `backend/app/api/routes/admin_whatsapp.py`
- Create: `backend/app/api/routes/admin_integrations.py`
- Create: `backend/app/api/routes/admin_audit_logs.py`
- Test: `backend/app/tests/test_admin_supervision.py` (extend)

Rules: phone number ID masked to last 4 digits; no tokens; no `raw_payload`; conversation body needs `reason` and audit; SUPPORT metadata only; integrations report `configured_unverified` when no real check is performed and never claim availability without a real check.

- [ ] **Step 1: Write tests for masking, SUPPORT denial on message body, audit reason logging, integration status without secrets.**

- [ ] **Step 2: Implement routes. Commit.**

---

### Task 9: Roles and platform settings

**Files:**
- Create: `backend/app/api/routes/admin_roles.py`
- Create: `backend/app/api/routes/admin_settings.py`
- Test: `backend/app/tests/test_admin_roles_settings.py`

Rules: `ADMIN_ROLE_MANAGE` only; create admin (`role` in `ADMIN`,`SUPPORT`,`SUPER_ADMIN`), assign role, deactivate, revoke sessions (increment version), toggle permission overrides; last active SUPER_ADMIN protection; settings key whitelist; all changes audited.

- [ ] **Step 1: Write failing tests.**

- [ ] **Step 2: Implement routes using `admin_permission_service` and `record_audit`.**

- [ ] **Step 3: Commit.**

---

### Task 10: Full verification and handoff report

- [ ] Run `BIZ_TEST_DB_PATH=/tmp/bizsense-phaseb.db .venv/bin/pytest -q` — all tests pass.
- [ ] Run `npm test` and `npm run build` — unchanged and green.
- [ ] Verify migration `0013` upgrade/downgrade on SQLite and a temporary PostgreSQL database.
- [ ] Write `docs/ADMIN_PHASE_B_REPORT.md` with exact files, migration, bootstrap procedure, effective permissions, test results, remaining risks.
- [ ] Do **not** deploy, migrate production, or touch Render.

---

## Self-review

- Spec coverage: admin auth/session/roles/merchants/businesses/transactions/whatsapp/integrations/audit/settings/migration/tests are all covered by Tasks 1–10. 2FA is explicitly deferred per user decision.
- Placeholder scan: no TBD/TODO; every task names exact files and produces a testable deliverable.
- Type consistency: token type `admin_access`, claim `ver`, field `admin_token_version`, permission enum names, and service signatures are consistent across tasks.
