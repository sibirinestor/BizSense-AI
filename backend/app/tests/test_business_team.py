"""Lot B — Admin du commerce : équipe, invitations, rôles internes, dernier propriétaire."""

from datetime import timedelta

from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.merchant import Business, User


def _setup(raw_client, db_session, owner_email="team.owner@example.com"):
    from app.tests.conftest import register_user

    owner = register_user(raw_client, email=owner_email, display_name="Owner Team", business_name="Boutique Team")
    return owner


def _invite(raw_client, owner, email, role="collaborator"):
    resp = raw_client.post(
        "/api/business-team/invitations",
        json={"email": email, "role": role},
        headers=owner["headers"],
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _accept(raw_client, invitee, token):
    return raw_client.post(
        "/api/business-team/invitations/accept",
        json={"token": token},
        headers=invitee["headers"],
    )


def test_founder_listed_as_owner_without_membership_row(raw_client, db_session):
    owner = _setup(raw_client, db_session)
    resp = raw_client.get("/api/business-team/members", headers=owner["headers"])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["your_role"] == "owner"
    assert len(data["items"]) == 1
    assert data["items"][0]["role"] == "owner"
    assert data["items"][0]["is_founder"] is True


def test_invitation_accept_grants_membership(raw_client, db_session):
    from app.tests.conftest import register_user

    owner = _setup(raw_client, db_session)
    invitee = register_user(raw_client, email="team.member@example.com", display_name="Membre", business_name="Autre boutique")
    inv = _invite(raw_client, owner, "team.member@example.com", role="manager")
    assert inv["status"] == "pending" and inv.get("token") and inv["delivery"] == "link_only"
    resp = _accept(raw_client, invitee, inv["token"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "manager"
    # L’invité voit désormais les membres du commerce de l’owner
    lst = raw_client.get(
        "/api/business-team/members",
        params={"business_id": owner["business_id"]},
        headers=invitee["headers"],
    )
    assert lst.status_code == 200, lst.text
    assert lst.json()["your_role"] == "manager"
    roles = {i["email"]: i["role"] for i in lst.json()["items"]}
    assert roles["team.member@example.com"] == "manager"
    # Réutiliser le même jeton : refusé (usage unique)
    again = _accept(raw_client, invitee, inv["token"])
    assert again.status_code == 409


def test_invitation_wrong_email_refused(raw_client, db_session):
    from app.tests.conftest import register_user

    owner = _setup(raw_client, db_session)
    other = register_user(raw_client, email="team.other@example.com", display_name="Autre", business_name="Boutique Autre")
    inv = _invite(raw_client, owner, "team.target@example.com")
    resp = _accept(raw_client, other, inv["token"])
    assert resp.status_code == 403


def test_invitation_expired_refused(raw_client, db_session):
    from app.tests.conftest import register_user

    owner = _setup(raw_client, db_session)
    invitee = register_user(raw_client, email="team.late@example.com", display_name="Tardif", business_name="Boutique Late")
    inv = _invite(raw_client, owner, "team.late@example.com")
    # Expire l’invitation directement en base (test isolé)
    from app.core.time_utils import as_utc  # noqa: F401  (import garde : convention du projet)
    from app.models.membership import BusinessInvitation
    from datetime import datetime, timezone

    row = db_session.get(BusinessInvitation, inv["invitation_id"])
    row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()
    resp = _accept(raw_client, invitee, inv["token"])
    assert resp.status_code == 409


def test_decline_invitation(raw_client, db_session):
    from app.tests.conftest import register_user

    owner = _setup(raw_client, db_session)
    invitee = register_user(raw_client, email="team.no@example.com", display_name="Non", business_name="Boutique No")
    inv = _invite(raw_client, owner, "team.no@example.com")
    resp = raw_client.post(
        "/api/business-team/invitations/decline",
        json={"token": inv["token"]},
        headers=invitee["headers"],
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "declined"
    assert _accept(raw_client, invitee, inv["token"]).status_code == 409


def test_duplicate_pending_invitation_refused(raw_client, db_session):
    owner = _setup(raw_client, db_session)
    _invite(raw_client, owner, "team.dup@example.com")
    resp = raw_client.post(
        "/api/business-team/invitations",
        json={"email": "team.dup@example.com", "role": "viewer"},
        headers=owner["headers"],
    )
    assert resp.status_code == 409


def test_last_owner_protected_and_self_protection(raw_client, db_session):
    owner = _setup(raw_client, db_session)
    # Rétrogradation du fondateur (dernier owner, et auto-action) : refus explicite
    resp = raw_client.post(
        f"/api/business-team/members/{owner['user']['id']}/role",
        json={"role": "manager"},
        headers=owner["headers"],
    )
    assert resp.status_code == 409, resp.text
    # Suspension de soi-même : refus
    resp2 = raw_client.post(
        f"/api/business-team/members/{owner['user']['id']}/suspend",
        json={"reason": "test"},
        headers=owner["headers"],
    )
    assert resp2.status_code == 409
    # Révocation de soi-même : refus
    resp3 = raw_client.post(
        f"/api/business-team/members/{owner['user']['id']}/revoke",
        json={},
        headers=owner["headers"],
    )
    assert resp3.status_code == 409


def test_viewer_cannot_write_and_inter_tenant_isolation(raw_client, db_session):
    from app.tests.conftest import register_user

    owner = _setup(raw_client, db_session)
    viewer = register_user(raw_client, email="team.viewer@example.com", display_name="Lecteur", business_name="Boutique Viewer")
    inv = _invite(raw_client, owner, "team.viewer@example.com", role="viewer")
    assert _accept(raw_client, viewer, inv["token"]).status_code == 200
    # Le viewer peut lire la liste (BUSINESS_MEMBER_READ) mais pas inviter (WRITE)
    lst = raw_client.get(
        "/api/business-team/members",
        params={"business_id": owner["business_id"]},
        headers=viewer["headers"],
    )
    assert lst.status_code == 200
    write = raw_client.post(
        "/api/business-team/invitations",
        json={"email": "team.x@example.com", "role": "viewer"},
        headers=viewer["headers"],
        params={"business_id": owner["business_id"]},
    )
    assert write.status_code == 403
    # Isolation : un tiers sans adhésion reçoit 404, pas d’IDOR
    outsider = register_user(raw_client, email="team.out@example.com", display_name="Extérieur", business_name="Boutique Out")
    leak = raw_client.get(
        "/api/business-team/members",
        params={"business_id": owner["business_id"]},
        headers=outsider["headers"],
    )
    assert leak.status_code == 404


def test_suspend_revokes_sessions_and_reactivate(raw_client, db_session):
    from app.tests.conftest import register_user

    owner = _setup(raw_client, db_session)
    member = register_user(raw_client, email="team.susp@example.com", display_name="Suspendu", business_name="Boutique Susp")
    inv = _invite(raw_client, owner, "team.susp@example.com", role="collaborator")
    assert _accept(raw_client, member, inv["token"]).status_code == 200
    # Le membre accède au commerce de l’owner avant suspension
    before = raw_client.get(
        "/api/business-team/members",
        params={"business_id": owner["business_id"]},
        headers=member["headers"],
    )
    assert before.status_code == 200
    susp = raw_client.post(
        f"/api/business-team/members/{member['user']['id']}/suspend",
        json={"reason": "test lot B"},
        headers=owner["headers"],
        params={"business_id": owner["business_id"]},
    )
    assert susp.status_code == 200, susp.text
    assert susp.json()["status"] == "suspended"
    # Session révoquée : le jeton marchand précédent est invalide
    after = raw_client.get(
        "/api/business-team/members",
        params={"business_id": owner["business_id"]},
        headers=member["headers"],
    )
    assert after.status_code in (401, 403)
    # Réactivation par l’owner
    react = raw_client.post(
        f"/api/business-team/members/{member['user']['id']}/reactivate",
        headers=owner["headers"],
        params={"business_id": owner["business_id"]},
    )
    assert react.status_code == 200, react.text
    assert react.json()["status"] == "active"
    # Audit présent
    rows = db_session.execute(select(AuditLog).where(AuditLog.action == "business.member.suspended")).scalars().all()
    assert len(rows) >= 1


def test_role_change_by_owner(raw_client, db_session):
    from app.tests.conftest import register_user

    owner = _setup(raw_client, db_session)
    member = register_user(raw_client, email="team.role@example.com", display_name="Rôle", business_name="Boutique Role")
    inv = _invite(raw_client, owner, "team.role@example.com", role="viewer")
    assert _accept(raw_client, member, inv["token"]).status_code == 200
    resp = raw_client.post(
        f"/api/business-team/members/{member['user']['id']}/role",
        json={"role": "admin"},
        headers=owner["headers"],
        params={"business_id": owner["business_id"]},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "admin"
