#!/usr/bin/env python3
"""Crée « Boutique Démo Lomé » et rejoue un scénario de démonstration.

Toutes les écritures passent par les services métier réels (moteur financier
déterministe, idempotence, audit), jamais par des INSERT directs. Les montants
affichés à la fin sont donc calculés par l'application elle-même.

Scénario (aucune donnée personnelle réelle) :
- apport initial en caisse 50 000 FCFA (hors chiffre d'affaires) ;
- vente comptant 15 000 FCFA ;
- dépense 3 000 FCFA ;
- vente à crédit 5 000 FCFA (créance client) ;
- remboursement partiel 2 000 FCFA ;
- retrait personnel 10 000 FCFA (pas une charge).

Résultat attendu : trésorerie 54 000 FCFA, chiffre d'affaires 15 000 FCFA,
charges 3 000 FCFA, créances restantes 3 000 FCFA, aucun bénéfice net annoncé.

Usage :
    python scripts/seed_demo_business.py [--reset] [--database-url URL]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.enums import (  # noqa: E402
    PaymentMethod,
    TransactionStatus,
    TransactionType,
    UserRole,
)
from app.models.finance import Customer, CustomerReceivable, Transaction  # noqa: E402
from app.models.merchant import Business, FinancialAccount, User  # noqa: E402
from app.schemas.receivable import CustomerCreate, RepaymentCreate  # noqa: E402
from app.schemas.sale import SaleCreate, SaleLineCreate  # noqa: E402
from app.schemas.transaction import TransactionCreate  # noqa: E402
from app.services.confirmation_service import get_or_create_default_account  # noqa: E402
from app.services.receivable_service import (  # noqa: E402
    create_customer,
    repay_receivable,
)
from app.services.sale_service import confirm_sale, create_sale  # noqa: E402
from app.services.transaction_service import create_manual_transaction  # noqa: E402

DEMO_EMAIL = "demo@bizsense.example"
DEMO_PASSWORD = "DemoBizSense2026!"
DEMO_PHONE = "+22890000001"
DEMO_BUSINESS = "Boutique Démo Lomé"


def _fail(message: str) -> "NoReturn":  # type: ignore[name-defined]
    print(f"ERREUR : {message}", file=sys.stderr)
    raise SystemExit(1)


def _tx(db, *, business, actor, type_, amount, key, description, method=PaymentMethod.CASH):
    payload = TransactionCreate(
        transaction_type=type_,
        amount=amount,
        payment_method=method,
        description=description,
    )
    tx, created = create_manual_transaction(
        db,
        business_id=business.id,
        payload=payload,
        idempotency_key=key,
        actor=actor,
    )
    return tx, created


def main() -> int:
    parser = argparse.ArgumentParser(description="Scénario de démonstration BizSense")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Supprime le commerce de démonstration existant avant de le recréer",
    )
    args = parser.parse_args()

    if args.database_url:
        os.environ["DATABASE_URL"] = args.database_url

    # Le script crée un compte vérifié avec un mot de passe publié dans ce
    # dépôt : il ne doit jamais s'exécuter sur une base de production, même
    # sans --reset (ce qui suffirait à ouvrir une porte d'entrée connue).
    if (os.environ.get("APP_ENV") or "development").strip().lower() in {"prod", "production"}:
        _fail(
            "Ce script de démonstration est refusé en production. "
            "Utilisez une base de démonstration dédiée (APP_ENV=development)."
        )

    db = SessionLocal()
    try:
        user = db.execute(select(User).where(User.email == DEMO_EMAIL)).scalar_one_or_none()
        if user is None:
            user = User(
                email=DEMO_EMAIL,
                phone_number=DEMO_PHONE,
                phone_e164=DEMO_PHONE,
                phone_verified_at=datetime.now(timezone.utc),
                phone_verification_method="whatsapp_otp",
                phone_verified_e164=DEMO_PHONE,
                hashed_password=hash_password(DEMO_PASSWORD),
                display_name="Ama (démo)",
                role=UserRole.MERCHANT_OWNER,
                is_active=True,
                is_verified=True,
                verified_at=datetime.now(timezone.utc),
                consent_accepted_at=datetime.now(timezone.utc),
                consent_version="demo",
            )
            db.add(user)
            db.flush()
        else:
            user.hashed_password = hash_password(DEMO_PASSWORD)
            user.is_verified = True

        business = db.execute(
            select(Business).where(
                Business.owner_user_id == user.id, Business.name == DEMO_BUSINESS
            )
        ).scalar_one_or_none()
        if business is not None and args.reset:
            db.delete(business)
            db.flush()
            business = None
        if business is None:
            business = Business(
                owner_user_id=user.id,
                name=DEMO_BUSINESS,
                city="Lomé",
                sector="commerce",
                timezone="Africa/Lome",
                currency="XOF",
            )
            db.add(business)
            db.flush()

        account = get_or_create_default_account(
            db, business_id=business.id, payment_method=PaymentMethod.CASH
        )
        if account is None:
            _fail("Compte de caisse indisponible.")

        # Apport personnel : argent du responsable mis dans la caisse. Ce n'est
        # ni une vente ni un revenu ; il est porté par le solde d'ouverture.
        if account.opening_balance == 0 and account.current_balance == 0:
            account.opening_balance = 50000
            account.current_balance = 50000
            db.flush()

        _tx(
            db,
            business=business,
            actor=user,
            type_=TransactionType.CASH_SALE,
            amount=15000,
            key="demo-sale-15000",
            description="Vente du jour · Épicerie",
        )
        _tx(
            db,
            business=business,
            actor=user,
            type_=TransactionType.EXPENSE,
            amount=3000,
            key="demo-expense-3000",
            description="Transport marchandises",
        )

        customer = db.execute(
            select(Customer).where(Customer.business_id == business.id)
        ).scalars().first()
        if customer is None:
            customer = create_customer(
                db,
                business_id=business.id,
                payload=CustomerCreate(name="Akossiwa D. (démo)"),
                actor=user,
            )

        sale_result = create_sale(
            db,
            business_id=business.id,
            payload=SaleCreate(
                customer_id=customer.id,
                lines=[
                    SaleLineCreate(description="Sac de riz 5 kg", quantity=1, unit_price=5000)
                ],
                amount_paid=0,
                currency="XOF",
                notes="Vente à crédit (démonstration)",
            ),
        )
        if not sale_result.ok or sale_result.sale is None:
            _fail(f"Vente à crédit refusée : {sale_result.error}")

        confirmed = confirm_sale(db, sale=sale_result.sale)
        if not confirmed.ok:
            _fail(f"Confirmation de la vente refusée : {confirmed.error}")

        receivable = db.execute(
            select(CustomerReceivable).where(CustomerReceivable.sale_id == sale_result.sale.id)
        ).scalar_one()
        repay_receivable(
            db,
            receivable=receivable,
            payload=RepaymentCreate(amount=2000, payment_method="cash", note="Remboursement partiel"),
            idempotency_key="demo-repayment-2000",
            actor=user,
        )

        _tx(
            db,
            business=business,
            actor=user,
            type_=TransactionType.PERSONAL_WITHDRAWAL,
            amount=10000,
            key="demo-withdrawal-10000",
            description="Retrait personnel",
        )

        db.commit()
        db.refresh(account)
        db.refresh(receivable)

        revenue = db.execute(
            select(Transaction.amount).where(
                Transaction.business_id == business.id,
                Transaction.status == TransactionStatus.CONFIRMED,
                Transaction.type.in_(
                    [
                        TransactionType.CASH_SALE,
                        TransactionType.MOBILE_MONEY_SALE,
                        TransactionType.CREDIT_SALE,
                    ]
                ),
            )
        ).scalars().all()
        prepaid_sales = db.execute(
            select(Transaction.amount).where(
                Transaction.business_id == business.id,
                Transaction.type == TransactionType.CASH_SALE,
            )
        ).scalars().all()
        expenses = db.execute(
            select(Transaction.amount).where(
                Transaction.business_id == business.id,
                Transaction.type == TransactionType.EXPENSE,
            )
        ).scalars().all()

        summary = {
            "business": business.name,
            "business_id": business.id,
            "login": {"email": DEMO_EMAIL, "phone": DEMO_PHONE, "password": DEMO_PASSWORD},
            "apport_initial_hors_ca": account.opening_balance,
            "tresorerie_caisse": account.current_balance,
            "ventes_encaissees": sum(prepaid_sales),
            "chiffre_affaires_total": sum(revenue),
            "charges": sum(expenses),
            "creances_restantes": receivable.outstanding_amount,
            "benefice_net": None,
            "note": "Le bénéfice net n'est pas calculé : achats/stock/charges incomplets.",
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))

        checks = {
            "tresorerie": account.current_balance == 54000,
            "ca": sum(revenue) == 20000,
            "charges": sum(expenses) == 3000,
            "creances": receivable.outstanding_amount == 3000,
        }
        if not all(checks.values()):
            _fail(f"Incohérence du scénario : {checks}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
