from app.models import PlatformSetting, RolePermissionOverride, User
from app.models.enums import UserRole


def test_admin_schema_objects_exist(db_session):
    user = User(
        email="admin-schema@example.com",
        display_name="Admin schéma",
        role=UserRole.SUPER_ADMIN,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()

    assert user.id
    assert user.role == UserRole.SUPER_ADMIN
    assert user.admin_token_version == 0

    setting = PlatformSetting(key="platform.name", value_json='"BizSense AI"')
    db_session.add(setting)
    db_session.flush()

    override = RolePermissionOverride(
        role="support",
        permission="admin:dashboard:read",
        enabled=True,
    )
    db_session.add(override)
    db_session.flush()

    assert db_session.get(PlatformSetting, "platform.name").value_json == '"BizSense AI"'
    stored = db_session.get(RolePermissionOverride, override.id)
    assert stored.role == "support"
    assert stored.enabled is True
