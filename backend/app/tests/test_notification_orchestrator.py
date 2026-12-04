from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.intelligence import BusinessNotification, NotificationDelivery
from app.models.merchant import WhatsAppIdentity
from app.services.notification_orchestrator import (
    DELIVERY_DELIVERED,
    DELIVERY_FAILED,
    DELIVERY_PENDING,
    DELIVERY_SKIPPED,
    DELIVERY_DEFERRED,
    enqueue_deliveries,
    process_delivery,
    retry_delivery,
)
from app.services.notification_service import create_notification


def _seed_whatsapp_identity(db_session, auth_context, *, is_primary=True):
    identity = WhatsAppIdentity(
        user_id=auth_context["user"]["id"],
        business_id=auth_context["business_id"],
        wa_id="22890000000",
        wa_id_e164="+22890000000",
        phone_number_id="phone-1",
        display_phone_number="+22890000000",
        is_primary=is_primary,
        verification_method="otp",
        verified_at=datetime.now(timezone.utc),
    )
    db_session.add(identity)
    db_session.commit()
    return identity


def test_in_app_notification_still_created(db_session, auth_context):
    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan du jour",
        body="Tout est stable.",
        dedup_key="daily:2026-12-04",
        channels=["in_app"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    assert notif is not None
    deliveries = list(
        db_session.execute(
            select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
        ).scalars().all()
    )
    assert len(deliveries) == 1
    assert deliveries[0].channel == "in_app"
    assert deliveries[0].status == DELIVERY_DELIVERED


def test_whatsapp_delivery_skipped_without_consent(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="stock",
        title="Stock faible",
        body="Riz presque épuisé.",
        dedup_key="stock:1",
        channels=["in_app", "whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    deliveries = list(
        db_session.execute(
            select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
        ).scalars().all()
    )
    by_channel = {d.channel: d for d in deliveries}
    assert by_channel["in_app"].status == DELIVERY_DELIVERED
    assert by_channel["whatsapp"].status == DELIVERY_SKIPPED
    assert by_channel["whatsapp"].error_code == "no_consent"


def test_whatsapp_delivery_skipped_without_recipient(db_session, auth_context):
    # Give consent but no WhatsApp identity.
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="stock",
        title="Stock faible",
        body="Riz presque épuisé.",
        dedup_key="stock:2",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()
    assert delivery.status == DELIVERY_SKIPPED
    assert delivery.error_code == "no_recipient"


def test_whatsapp_delivery_pending_when_consent_and_recipient(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:1",
        channels=["in_app", "whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    deliveries = list(
        db_session.execute(
            select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
        ).scalars().all()
    )
    by_channel = {d.channel: d for d in deliveries}
    assert by_channel["in_app"].status == DELIVERY_DELIVERED
    assert by_channel["whatsapp"].status == DELIVERY_PENDING
    assert by_channel["whatsapp"].next_attempt_at is not None


def test_process_delivery_success(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:2",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    def fake_sender(notification, recipient):
        assert recipient == "+22890000000"
        return {"external_message_id": "wamid.test123"}

    processed = process_delivery(
        db_session,
        delivery,
        notif,
        sender=fake_sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert processed.status == DELIVERY_DELIVERED
    assert processed.external_message_id == "wamid.test123"
    assert processed.attempt_count == 1


def test_process_delivery_failure_sets_retry(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:3",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    def failing_sender(notification, recipient):
        raise RuntimeError("temporary")

    processed = process_delivery(
        db_session,
        delivery,
        notif,
        sender=failing_sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert processed.status == DELIVERY_FAILED
    assert processed.attempt_count == 1
    assert processed.next_attempt_at is not None


def test_retry_delivery_resets_failed(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:4",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    def failing_sender(notification, recipient):
        raise RuntimeError("temporary")

    process_delivery(
        db_session,
        delivery,
        notif,
        sender=failing_sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    retried = retry_delivery(
        db_session, delivery.id, now=datetime(2026, 12, 4, 10, 5, tzinfo=timezone.utc)
    )
    assert retried is not None
    assert retried.status == DELIVERY_PENDING
    assert retried.error_code is None


def test_concurrent_claim_prevents_double_processing(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:conc",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    calls = {"count": 0}

    def sender(notification, recipient):
        calls["count"] += 1
        return {"external_message_id": "wamid.concurrent"}

    # First claim succeeds.
    first = process_delivery(
        db_session, delivery, notif, sender=sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert first.status == DELIVERY_DELIVERED
    assert calls["count"] == 1

    # Second attempt on same delivery does not re-send.
    second = process_delivery(
        db_session, delivery, notif, sender=sender,
        now=datetime(2026, 12, 4, 10, 2, tzinfo=timezone.utc),
    )
    assert calls["count"] == 1
    assert second.status == DELIVERY_DELIVERED


def test_recover_stuck_deliveries(db_session, auth_context):
    from app.services.notification_orchestrator import recover_stuck_deliveries

    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:stuck",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    # Simulate stuck in processing.
    delivery.status = "processing"
    delivery.started_at = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
    delivery.attempt_count = 1
    db_session.add(delivery)
    db_session.commit()

    recovered = recover_stuck_deliveries(
        db_session,
        stuck_timeout_seconds=60,
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    assert len(recovered) == 1
    db_session.refresh(delivery)
    assert delivery.status == DELIVERY_PENDING


def test_business_isolation(db_session):
    # Create two businesses via direct model inserts.
    from app.models.merchant import Business, User

    u1 = User(email="a@test.com", display_name="A", hashed_password="x")
    u2 = User(email="b@test.com", display_name="B", hashed_password="x")
    db_session.add_all([u1, u2])
    db_session.flush()
    b1 = Business(name="Biz A", owner_user_id=u1.id)
    b2 = Business(name="Biz B", owner_user_id=u2.id)
    db_session.add_all([b1, b2])
    db_session.flush()

    n1 = create_notification(
        db_session, b1.id, category="report", title="A", body="body A",
        dedup_key="iso:1", channels=["in_app"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    n2 = create_notification(
        db_session, b2.id, category="report", title="B", body="body B",
        dedup_key="iso:1", channels=["in_app"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    assert n1 is not None and n2 is not None
    # Same dedup_key but different business => both created.
    assert n1.business_id != n2.business_id


def test_max_attempts_exceeded(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:max",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    # Set attempt_count to max.
    delivery.attempt_count = delivery.max_attempts
    delivery.status = DELIVERY_FAILED
    db_session.add(delivery)
    db_session.commit()

    def sender(notification, recipient):
        return {"external_message_id": "should-not-send"}

    processed = process_delivery(
        db_session, delivery, notif, sender=sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert processed.status == DELIVERY_FAILED
    assert processed.error_code == "max_attempts_exceeded"


def test_enqueue_deliveries_idempotent(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:idempotent",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    from app.services.notification_orchestrator import enqueue_deliveries

    before = list(
        db_session.execute(
            select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
        ).scalars().all()
    )
    again = enqueue_deliveries(
        db_session, notif, ["whatsapp"], now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    )
    after = list(
        db_session.execute(
            select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
        ).scalars().all()
    )
    assert len(before) == 1
    assert len(after) == 1
    assert again[0].id == before[0].id


def test_consent_revoked_at_processing_skips(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:revoke",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    # Révoquer le consentement après création de la livraison.
    prefs.whatsapp_consent = False
    db_session.add(prefs)
    db_session.commit()

    calls = {"count": 0}

    def sender(notification, recipient):
        calls["count"] += 1
        return {"external_message_id": "should-not-send"}

    processed = process_delivery(
        db_session, delivery, notif, sender=sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert processed.status == DELIVERY_SKIPPED
    assert processed.error_code == "no_consent"
    assert calls["count"] == 0


def test_quiet_hours_defers_without_consuming_attempt(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    prefs.quiet_hours_start = "00:00"
    prefs.quiet_hours_end = "23:59"
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:quiet",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()
    assert delivery.status == DELIVERY_PENDING
    assert delivery.attempt_count == 0

    def sender(notification, recipient):
        return {"external_message_id": "should-not-send"}

    processed = process_delivery(
        db_session, delivery, notif, sender=sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert processed.status == DELIVERY_DEFERRED
    assert processed.error_code == "quiet_hours"
    assert processed.attempt_count == 0
    na = processed.next_attempt_at
    if na.tzinfo is None:
        na = na.replace(tzinfo=timezone.utc)
    assert na is not None
    assert na > datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc)


def test_permanent_error_not_retried(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:permanent",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    class PermanentError(Exception):
        permanent = True
        error_code = "invalid_recipient"

    def sender(notification, recipient):
        raise PermanentError("bad recipient")

    processed = process_delivery(
        db_session, delivery, notif, sender=sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert processed.status == DELIVERY_FAILED
    assert processed.error_code == "invalid_recipient"
    assert processed.next_attempt_at is None
    assert processed.completed_at is not None


def test_process_pending_retries_failed_temporary(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create
    from app.services.notification_orchestrator import process_pending_deliveries, retry_delivery

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:retry-pending",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    def failing_sender(notification, recipient):
        raise RuntimeError("temporary")

    process_delivery(
        db_session, delivery, notif, sender=failing_sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    db_session.refresh(delivery)
    assert delivery.status == DELIVERY_FAILED

    retried = retry_delivery(
        db_session, delivery.id, now=datetime(2026, 12, 4, 10, 5, tzinfo=timezone.utc)
    )
    assert retried is not None
    assert retried.status == DELIVERY_PENDING

    def success_sender(notification, recipient):
        return {"external_message_id": "wamid.retry"}

    processed_list = process_pending_deliveries(
        db_session, sender=success_sender,
        now=datetime(2026, 12, 4, 10, 6, tzinfo=timezone.utc),
    )
    assert len(processed_list) == 1
    db_session.refresh(delivery)
    assert delivery.status == DELIVERY_DELIVERED
    assert delivery.external_message_id == "wamid.retry"


def test_business_mismatch_fails_without_send(db_session):
    from app.models.merchant import Business, User

    u1 = User(email="m1@test.com", display_name="M1", hashed_password="x")
    u2 = User(email="m2@test.com", display_name="M2", hashed_password="x")
    db_session.add_all([u1, u2])
    db_session.flush()
    b1 = Business(name="Biz M1", owner_user_id=u1.id)
    b2 = Business(name="Biz M2", owner_user_id=u2.id)
    db_session.add_all([b1, b2])
    db_session.flush()

    n1 = create_notification(
        db_session, b1.id, category="report", title="A", body="body A",
        dedup_key="mm:1", channels=["in_app"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    n2 = create_notification(
        db_session, b2.id, category="report", title="B", body="body B",
        dedup_key="mm:2", channels=["in_app"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )

    # Récupérer une livraison du commerce 2 et la confronter à la notif du commerce 1.
    delivery2 = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == n2.id)
    ).scalars().first()
    assert delivery2 is not None

    calls = {"count": 0}

    def sender(notification, recipient):
        calls["count"] += 1
        return {"external_message_id": "should-not-send"}

    processed = process_delivery(
        db_session, delivery2, n1, sender=sender,
        now=datetime(2026, 12, 4, 10, 1, tzinfo=timezone.utc),
    )
    assert processed.status == DELIVERY_FAILED
    assert processed.error_code == "business_mismatch"
    assert calls["count"] == 0


def test_recover_stuck_respects_max_attempts(db_session, auth_context):
    _seed_whatsapp_identity(db_session, auth_context)
    from app.services.notification_service import _preferences_or_create

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="report:stuck-max",
        channels=["whatsapp"],
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()

    delivery.status = "processing"
    delivery.started_at = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
    delivery.attempt_count = delivery.max_attempts
    db_session.add(delivery)
    db_session.commit()

    from app.services.notification_orchestrator import recover_stuck_deliveries

    recovered = recover_stuck_deliveries(
        db_session,
        stuck_timeout_seconds=60,
        now=datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    assert len(recovered) == 1
    db_session.refresh(delivery)
    assert delivery.status == DELIVERY_FAILED
    assert delivery.error_code == "max_attempts_exceeded"
