"""Verrous de ligne pour les opérations financières.

Les garanties de concurrence ne sont revendiquées que sur PostgreSQL :
``SELECT ... FOR UPDATE`` n'existe pas sur SQLite. Sur SQLite (tests et mode
local), ces helpers se contentent de recharger la ligne, ce qui préserve le
comportement existant sans prétendre sérialiser les écritures.

Ordre canonique de verrouillage des comptes : ``cash`` puis ``mobile_money``,
aligné sur ``confirmation_service.apply_operation_to_accounts``. Cet ordre est
global (indépendant du sens d'un transfert) pour éviter les deadlocks.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

# Ordre global de verrouillage : identique pour toutes les opérations.
ACCOUNT_TYPE_LOCK_ORDER = {"cash": 0, "mobile_money": 1}


def supports_row_locks(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def lock_instance(db: Session, instance):
    """Recharge une ligne avec ``FOR UPDATE`` sur PostgreSQL.

    Le ``flush`` préalable garantit que la ligne existe en base et que les
    modifications déjà décidées ne sont pas perdues par le rechargement.
    """
    db.flush()
    if supports_row_locks(db):
        db.refresh(instance, with_for_update=True)
    else:
        db.refresh(instance)
    return instance


def lock_accounts(db: Session, accounts) -> list:
    """Verrouille les comptes dans l'ordre canonique cash -> mobile_money.

    Les doublons sont dédupliqués par identifiant et l'ordre de repli est
    l'identifiant, afin que deux opérations portant sur le même ensemble de
    comptes acquièrent toujours les verrous dans le même ordre.
    """
    db.flush()
    unique: dict[str, object] = {}
    for account in accounts:
        if account is not None:
            unique[account.id] = account
    ordered = sorted(
        unique.values(),
        key=lambda account: (
            ACCOUNT_TYPE_LOCK_ORDER.get(account.account_type, 99),
            account.id,
        ),
    )
    for account in ordered:
        if supports_row_locks(db):
            db.refresh(account, with_for_update=True)
    return ordered
