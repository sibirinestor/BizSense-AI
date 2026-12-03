#!/usr/bin/env bash
# Prépare une base isolée pour les parcours navigateur E2E.
# Aucune donnée réelle : base SQLite jetable + jeu de démonstration fictif.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DB_PATH="${E2E_DB_PATH:-/dev/shm/e2e_biz.db}"
PYTHON="${PYTHON:-/home/nestor/.venv-nexa/bin/python}"
export DATABASE_URL="sqlite:///${DB_PATH}"

rm -f "$DB_PATH"
cd "$ROOT/backend"
"$PYTHON" -m alembic upgrade head >/dev/null
"$PYTHON" scripts/seed_demo_business.py >/dev/null

"$PYTHON" - <<'PY'
from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.enums import PaymentMethod, UserRole
from app.models.merchant import Business, User
from app.models.conversation import Conversation
from app.models.enums import MessageType
from app.services.confirmation_service import get_or_create_default_account
from app.services.conversation_service import (
    get_or_create_conversation,
    persist_inbound_message,
    persist_outbound_message,
)

db = SessionLocal()
email = "pilot-admin@bizsense.example"
if not db.scalar(select(User).where(User.email == email)):
    db.add(
        User(
            email=email,
            display_name="Admin Pilote",
            hashed_password=hash_password("PilotAdmin2026!"),
            role=UserRole.SUPER_ADMIN,
            is_active=True,
            is_verified=True,
            phone_number="90000099",
        )
    )
    db.commit()

# Le scénario navigateur couvre la caisse ET le Mobile Money : le commerce de
# démonstration ne crée que la caisse, on complète donc la fixture locale.
business = db.scalar(select(Business).where(Business.name == "Boutique Démo Lomé"))
if business is not None:
    momo = get_or_create_default_account(
        db, business_id=business.id, payment_method=PaymentMethod.MOBILE_MONEY
    )
    if momo is not None and momo.opening_balance == 0 and momo.current_balance == 0:
        momo.opening_balance = 20000
        momo.current_balance = 20000
        db.commit()
# Une conversation réelle permet de vérifier l'historique du mode vocal.
# Elle est créée par les services applicatifs, jamais par insertion directe.
if business is not None:
    existing = db.scalar(
        select(Conversation).where(Conversation.business_id == business.id)
    )
    if existing is None:
        conversation, _ = get_or_create_conversation(
            db, business=business, channel="whatsapp", channel_user_id="90000000"
        )
        persist_inbound_message(
            db,
            conversation=conversation,
            body_text="Bonjour BizSense",
            message_type=MessageType.TEXT,
            external_message_id="e2e-fixture-inbound",
        )
        persist_outbound_message(
            db,
            conversation=conversation,
            body_text="Bonjour Ama, comment puis-je vous aider ?",
        )
        db.commit()
print("fixture prête")
PY
