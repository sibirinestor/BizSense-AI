from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _headers(raw_client, db_session, email):
    admin = bootstrap_super_admin(
        db_session,
        email=email,
        display_name="Admin support",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = raw_client.post(
        "/api/admin/auth/login",
        json={"email": admin.email, "password": PASSWORD},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_support_ticket_lifecycle(raw_client, db_session):
    headers = _headers(raw_client, db_session, "support.admin@example.com")
    created = raw_client.post(
        "/api/admin/support/tickets",
        json={"subject": "Boutique inaccessible", "body": "Le commerçant ne peut pas se connecter.", "priority": "high"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    ticket = created.json()
    assert ticket["status"] == "open"
    assert ticket["priority"] == "high"

    comment = raw_client.post(
        f"/api/admin/support/tickets/{ticket['id']}/comments",
        json={"body": "Premier diagnostic interne."},
        headers=headers,
    )
    assert comment.status_code == 201, comment.text

    updated = raw_client.patch(
        f"/api/admin/support/tickets/{ticket['id']}",
        json={"status": "resolved"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "resolved"
    assert updated.json()["resolved_at"] is not None

    listing = raw_client.get("/api/admin/support/tickets?status=resolved", headers=headers)
    assert listing.status_code == 200
    assert len(listing.json()["items"]) == 1
    assert len(listing.json()["items"][0]["comments"]) == 1


def test_support_ticket_requires_admin(raw_client):
    response = raw_client.get("/api/admin/support/tickets")
    assert response.status_code in (401, 403)
