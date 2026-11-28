import pytest

from app.models.enums import UserRole
from scripts.create_super_admin import BootstrapError, bootstrap_super_admin


def test_bootstrap_creates_first_super_admin(db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="first.admin@example.com",
        display_name="Premier admin",
        password="MotDePasseTresLong123",
        confirmation="MotDePasseTresLong123",
    )
    assert admin.role == UserRole.SUPER_ADMIN
    assert admin.is_active is True
    assert admin.is_verified is True
    assert admin.admin_token_version == 0
    assert admin.hashed_password and admin.hashed_password != "MotDePasseTresLong123"


def test_bootstrap_refuses_second_super_admin(db_session):
    bootstrap_super_admin(
        db_session,
        email="first.admin@example.com",
        display_name="Premier admin",
        password="MotDePasseTresLong123",
        confirmation="MotDePasseTresLong123",
    )
    with pytest.raises(BootstrapError, match="SUPER_ADMIN actif"):
        bootstrap_super_admin(
            db_session,
            email="second.admin@example.com",
            display_name="Second admin",
            password="MotDePasseTresLong123",
            confirmation="MotDePasseTresLong123",
        )


def test_bootstrap_refuses_weak_and_mismatched_passwords(db_session):
    with pytest.raises(BootstrapError, match="ne correspondent"):
        bootstrap_super_admin(
            db_session,
            email="weak.admin@example.com",
            display_name="Admin",
            password="MotDePasseTresLong123",
            confirmation="AutreMotDePasse123",
        )
    with pytest.raises(BootstrapError, match="12 caractères"):
        bootstrap_super_admin(
            db_session,
            email="weak.admin@example.com",
            display_name="Admin",
            password="court",
            confirmation="court",
        )
