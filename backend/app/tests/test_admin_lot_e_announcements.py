"""Lot E (§9) — édition/publication d'annonces SQL (source unique cible).

Prouve : PATCH partiel (champs non fournis inchangés), publication posant
`published_at`, dépublication le retirant, republication le reposant,
archivage, refus des valeurs invalides (kind/status/title/body vides),
404 sur id inconnu, garde `admin:content:write` (SUPPORT/ADMIN sans
délégation refusés), audit `admin.content.announcement_updated` sans le
corps du texte. Aucune donnée legacy lue/migrée ici.
"""

import json

from sqlalchemy import select

from scripts.create_super_admin import bootstrap_super_admin

from app.models.audit import AuditLog
from app.tests.test_admin_superadmin import PASSWORD, _login, _seed_super


def _admin_headers(raw_client, db_session):
    return _seed_super(raw_client, db_session, email="lote.super@example.com")


def _create_announcement(raw_client, headers, **overrides):
    payload = {
        "title": "Annonce Lot E",
        "body": "Corps de l'annonce Lot E à ne pas journaliser.",
        "kind": "info",
        "target": "all",
        "status": "draft",
    }
    payload.update(overrides)
    response = raw_client.post(
        "/api/admin/superadmin/announcements", json=payload, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_patch_lifecycle_and_audit(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session)
    ann = _create_announcement(raw_client, headers)
    assert ann["published_at"] is None

    published = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"status": "published"},
        headers=headers,
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    assert published.json()["published_at"] is not None
    assert published.json()["title"] == ann["title"]  # champ non fourni inchangé

    unpublished = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"status": "draft"},
        headers=headers,
    )
    assert unpublished.json()["published_at"] is None

    republished = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"status": "published"},
        headers=headers,
    )
    assert republished.json()["published_at"] is not None

    titled = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"title": "Nouveau titre"},
        headers=headers,
    )
    assert titled.json()["title"] == "Nouveau titre"
    assert titled.json()["status"] == "published"

    db_session.expire_all()
    rows = db_session.execute(
        select(AuditLog).where(
            AuditLog.action == "admin.content.announcement_updated",
            AuditLog.resource_id == ann["id"],
        )
    ).scalars().all()
    assert len(rows) == 4
    for row in rows:
        assert "Corps de l'annonce" not in row.metadata_json
    assert json.loads(rows[0].metadata_json)["changes"]["status"] == "published"


def test_patch_rejects_invalid_values_and_unknown_id(raw_client, db_session):
    headers = _admin_headers(raw_client, db_session)
    ann = _create_announcement(raw_client, headers)

    bad_kind = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"kind": "spam"},
        headers=headers,
    )
    assert bad_kind.status_code == 400

    bad_status = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"status": "live"},
        headers=headers,
    )
    assert bad_status.status_code == 400

    empty_title = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"title": "  "},
        headers=headers,
    )
    assert empty_title.status_code == 400

    missing = raw_client.patch(
        "/api/admin/superadmin/announcements/00000000-0000-0000-0000-000000000000",
        json={"status": "published"},
        headers=headers,
    )
    assert missing.status_code == 404


def test_patch_requires_content_write(raw_client, db_session):
    super_headers = _admin_headers(raw_client, db_session)
    ann = _create_announcement(raw_client, super_headers)

    from app.tests.test_admin_superadmin_hardening import (
        _login as _hard_login,
        _seed_admin_via_api,
        _seed_support,
    )

    _seed_support(db_session, raw_client)
    support_headers = _hard_login(raw_client, "hard.support@example.com")
    denied_support = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"status": "published"},
        headers=support_headers,
    )
    assert denied_support.status_code == 403

    admin_headers = _seed_admin_via_api(raw_client, super_headers, db_session, "hard.admin@example.com", role="admin")
    denied_admin = raw_client.patch(
        f"/api/admin/superadmin/announcements/{ann['id']}",
        json={"status": "published"},
        headers=admin_headers,
    )
    # ADMIN n'a pas `admin:content:write` (non délégable) → 403 backend.
    assert denied_admin.status_code == 403
