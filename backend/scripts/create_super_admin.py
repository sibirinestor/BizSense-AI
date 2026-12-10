"""Création sécurisée du premier SUPER_ADMIN, exclusivement côté serveur.

Usage :
    cd backend
    .venv/bin/python -m scripts.create_super_admin

Le mot de passe est saisi avec getpass (jamais en argument de commande, jamais
dans l'historique shell). La commande refuse de créer un second SUPER_ADMIN
actif et n'affiche jamais le mot de passe.
"""
from __future__ import annotations

import getpass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.enums import UserRole
from app.models.merchant import User
from app.services.audit_service import record_audit


class BootstrapError(Exception):
    pass


def _validate_password(password: str, confirmation: str) -> None:
    if password != confirmation:
        raise BootstrapError("Les mots de passe ne correspondent pas.")
    if len(password) < 12:
        raise BootstrapError("Le mot de passe doit contenir au moins 12 caractères.")
    weak = {"admin123", "password", "bizsense", "123456789012"}
    if password.lower() in weak:
        raise BootstrapError("Ce mot de passe est trop faible.")


def bootstrap_super_admin(
    db: Session,
    *,
    email: str,
    display_name: str,
    password: str,
    confirmation: str,
    actor: User | None = None,
) -> User:
    """Crée le premier SUPER_ADMIN. Refuse toute seconde création active."""
    email = (email or "").strip().lower()
    display_name = (display_name or "").strip()
    if not email or "@" not in email:
        raise BootstrapError("Adresse e-mail invalide.")
    if not display_name:
        raise BootstrapError("Le nom affiché est obligatoire.")

    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        raise BootstrapError("Un compte existe déjà avec cette adresse e-mail.")

    active_super = db.execute(
        select(User).where(
            User.role == UserRole.SUPER_ADMIN,
            User.is_active.is_(True),
        )
    ).scalars().all()
    if active_super:
        raise BootstrapError("Un SUPER_ADMIN actif existe déjà : aucune création supplémentaire.")

    _validate_password(password, confirmation)

    now = datetime.now(timezone.utc)
    admin = User(
        email=email,
        display_name=display_name,
        hashed_password=hash_password(password),
        role=UserRole.SUPER_ADMIN,
        is_active=True,
        is_verified=True,
        verified_at=now,
        admin_token_version=0,
    )
    db.add(admin)
    db.flush()
    record_audit(
        db,
        action="admin.bootstrap_super_admin",
        resource_type="user",
        resource_id=admin.id,
        actor=actor or admin,
        # Lot A2 : aucune adresse e-mail en clair dans le journal (resource_id
        # = id du compte suff pour la traçabilité ; l'historique n'est pas touché).
        metadata={"role": UserRole.SUPER_ADMIN.value},
    )
    db.commit()
    return admin


def main() -> None:
    print("Création du premier compte SUPER_ADMIN de BizSense AI.")
    email = input("Adresse e-mail : ").strip()
    display_name = input("Nom affiché : ").strip()
    password = getpass.getpass("Mot de passe (12 caractères minimum) : ")
    confirmation = getpass.getpass("Confirmer le mot de passe : ")

    db = SessionLocal()
    try:
        admin = bootstrap_super_admin(
            db,
            email=email,
            display_name=display_name,
            password=password,
            confirmation=confirmation,
        )
        print(f"SUPER_ADMIN créé : {admin.email}")
        print(
            "Connectez-vous sur /espace-pilotage/login (base configurable par "
            "VITE_ADMIN_BASE_PATH) avec cette adresse et ce mot de passe."
        )
    except BootstrapError as exc:
        db.rollback()
        print(f"Échec : {exc}")
        raise SystemExit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
