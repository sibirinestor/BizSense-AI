from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.models.intelligence import NotificationDelivery
from app.models.merchant import WhatsAppIdentity
from app.services.job_runs import record_job_run
from app.services.notification_monitoring import get_notification_metrics
from app.services.notification_orchestrator import _preferences_or_create
from app.services.notification_service import create_notification
from app.services.notification_worker import run_worker_batch


def _seed_whatsapp(db_session, auth_context):
    identity = WhatsAppIdentity(
        user_id=auth_context["user"]["id"],
        business_id=auth_context["business_id"],
        wa_id="22890000000",
        wa_id_e164="+22890000000",
        phone_number_id="phone-1",
        display_phone_number="+22890000000",
        is_primary=True,
        verification_method="otp",
        verified_at=datetime.now(timezone.utc),
    )
    db_session.add(identity)
    db_session.commit()

    prefs = _preferences_or_create(db_session, auth_context["business_id"])
    prefs.whatsapp_consent = True
    prefs.whatsapp_consent_at = datetime.now(timezone.utc)
    db_session.add(prefs)
    db_session.commit()


def test_worker_batch_processes_pending_delivery(db_session, auth_context):
    _seed_whatsapp(db_session, auth_context)
    now = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

    notif = create_notification(
        db_session,
        auth_context["business_id"],
        category="report",
        title="Bilan",
        body="Bilan du jour.",
        dedup_key="phase3:worker",
        channels=["whatsapp"],
        now=now,
    )
    assert notif is not None

    result = run_worker_batch(db_session, batch_size=10, now=now)
    assert result["processed"] == 1
    assert result["status_counts"].get("delivered") == 1

    delivery = db_session.execute(
        select(NotificationDelivery).where(NotificationDelivery.notification_id == notif.id)
    ).scalars().one()
    assert delivery.status == "delivered"
    assert delivery.external_message_id is not None


def test_monitoring_counts_and_job_runs(db_session):
    now = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    record_job_run(
        db_session,
        "notification_worker",
        started_at=now,
        finished_at=now,
        status="success",
        details={"processed": 1},
    )
    metrics = get_notification_metrics(db_session)
    assert metrics["counts"]["pending"] == 0
    assert metrics["job_runs"]
    assert metrics["job_runs"][0]["job_name"] == "notification_worker"
    assert metrics["job_runs"][0]["details"].get("processed") == 1
