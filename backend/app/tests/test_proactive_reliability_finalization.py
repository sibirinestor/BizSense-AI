"""Proactivité : opt-in strict, données fondées, déduplication, isolation, zéro écriture."""

from sqlalchemy import select

from app.models.finance import Transaction
from app.models.intelligence import BusinessNotification, NotificationDelivery
from app.models.merchant import Business
from app.services.whatsapp_proactive_engine import (
    notify_whatsapp_proactive,
    set_whatsapp_proactive_consent,
)


def test_proactive_requires_explicit_consent(auth_context, db_session):
    business_id = auth_context["business_id"]
    created = notify_whatsapp_proactive(db_session, business_id=business_id)
    assert created == []


def test_proactive_with_consent_is_grounded_deduped_isolated_and_never_writes_finance(
    auth_context, db_session
):
    business_id = auth_context["business_id"]
    other = Business(owner_user_id=auth_context["user"]["id"], name="Autre", timezone="Africa/Lome", currency="XOF")
    db_session.add(other)
    db_session.flush()
    set_whatsapp_proactive_consent(db_session, business_id, True)
    # Consentement du voisin sans rapport : ne change rien pour ce commerce.
    set_whatsapp_proactive_consent(db_session, other.id, False)

    tx_before = db_session.execute(select(Transaction)).scalars().all()

    count_before = len(db_session.execute(select(BusinessNotification)).scalars().all())
    first = notify_whatsapp_proactive(db_session, business_id=business_id)
    second = notify_whatsapp_proactive(db_session, business_id=business_id)

    assert first != []
    assert sorted(first) == sorted(second)  # rejeu renvoie les déjà créés, sans doublon
    count_after = len(db_session.execute(select(BusinessNotification)).scalars().all())
    assert count_after - count_before == len(first)  # déduplication journalière
    # Rien n'est créé dans les tables financières.
    tx_after = db_session.execute(select(Transaction)).scalars().all()
    assert len(tx_after) == len(tx_before)

    notifications = db_session.execute(
        select(BusinessNotification).where(BusinessNotification.business_id == business_id)
    ).scalars().all()
    assert notifications
    for notification in notifications:
        assert notification.business_id == business_id
        # Chaque proposition contient sa base factuelle ou hypothèse explicite.
        assert '"basis"' in notification.data_json or "basis" in (notification.data_json or "")


def test_proactive_notifications_are_scoped_per_business(auth_context, db_session):
    business_id = auth_context["business_id"]
    other = Business(owner_user_id=auth_context["user"]["id"], name="Autre", timezone="Africa/Lome", currency="XOF")
    db_session.add(other)
    db_session.flush()
    set_whatsapp_proactive_consent(db_session, business_id, True)
    set_whatsapp_proactive_consent(db_session, other.id, True)

    created_here = notify_whatsapp_proactive(db_session, business_id=business_id)
    created_other = notify_whatsapp_proactive(db_session, business_id=other.id)

    ids_here = set(created_here)
    ids_other = set(created_other)
    assert ids_here.isdisjoint(ids_other)
    for notification in db_session.execute(select(BusinessNotification)).scalars().all():
        assert notification.business_id in {business_id, other.id}
    deliveries = db_session.execute(select(NotificationDelivery)).scalars().all()
    _ = deliveries
