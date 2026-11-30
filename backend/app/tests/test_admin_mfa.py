from app.api.routes import admin_auth
from app.core.mfa import generate_secret, totp_code, verify_totp
from scripts.create_super_admin import bootstrap_super_admin

PASSWORD = "MotDePasseAdmin123"


def _login(raw_client, email, password=PASSWORD, mfa_code=None):
    payload = {"email": email, "password": password}
    if mfa_code is not None:
        payload["mfa_code"] = mfa_code
    return raw_client.post("/api/admin/auth/login", json=payload)


def test_totp_helper_roundtrip_and_replay_window():
    secret = generate_secret()
    code = totp_code(secret, timestamp=1000)
    assert verify_totp(secret, code, timestamp=1000)
    assert verify_totp(secret, code, timestamp=1030)
    assert verify_totp(secret, code, timestamp=970)
    assert verify_totp(secret, code, timestamp=3000) is False


def test_mfa_enable_login_and_disable(raw_client, db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="mfa.admin@example.com",
        display_name="Admin MFA",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = _login(raw_client, admin.email).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # La configuration MFA exige une réauthentification par mot de passe.
    without_password = raw_client.post("/api/admin/auth/mfa/setup", json={}, headers=headers)
    assert without_password.status_code == 401

    setup = raw_client.post(
        "/api/admin/auth/mfa/setup",
        json={"password": PASSWORD},
        headers=headers,
    )
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["activation_token"]

    # Sans code valide, l'activation est refusée.
    invalid = raw_client.post("/api/admin/auth/mfa/enable", json={"code": "000000"}, headers=headers)
    assert invalid.status_code == 401

    enabled = raw_client.post(
        "/api/admin/auth/mfa/enable",
        json={"code": totp_code(secret)},
        headers=headers,
    )
    assert enabled.status_code == 200, enabled.text
    recovery_codes = enabled.json()["recovery_codes"]
    assert len(recovery_codes) == 8

    # L'ancien token est révoqué par l'activation.
    assert raw_client.get("/api/admin/auth/me", headers=headers).status_code == 401

    missing = _login(raw_client, admin.email)
    assert missing.status_code == 401
    assert "Code de vérification" in missing.json()["detail"]

    wrong = _login(raw_client, admin.email, mfa_code="000000")
    assert wrong.status_code == 401

    ok = _login(raw_client, admin.email, mfa_code=totp_code(secret))
    assert ok.status_code == 200, ok.text
    new_token = ok.json()["access_token"]
    new_headers = {"Authorization": f"Bearer {new_token}"}

    # Un code de récupération fonctionne une seule fois.
    db_session.expire_all()
    db_session.get(type(admin), admin.id)
    recovery_login = _login(raw_client, admin.email, mfa_code=recovery_codes[0])
    assert recovery_login.status_code == 200, recovery_login.text
    reuse = _login(raw_client, admin.email, mfa_code=recovery_codes[0])
    assert reuse.status_code == 401

    disabled = raw_client.post(
        "/api/admin/auth/mfa/disable",
        json={"code": totp_code(secret)},
        headers=new_headers,
    )
    assert disabled.status_code == 200, disabled.text
    assert _login(raw_client, admin.email).status_code == 200


def test_mfa_rotation_requires_password_and_current_factor(raw_client, db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="mfa.rotate@example.com",
        display_name="Admin rotation",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = _login(raw_client, admin.email).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    setup = raw_client.post(
        "/api/admin/auth/mfa/setup",
        json={"password": PASSWORD},
        headers=headers,
    )
    assert setup.status_code == 200
    first_secret = setup.json()["secret"]
    enabled = raw_client.post(
        "/api/admin/auth/mfa/enable",
        json={"code": totp_code(first_secret)},
        headers=headers,
    )
    assert enabled.status_code == 200, enabled.text

    current = _login(raw_client, admin.email, mfa_code=totp_code(first_secret))
    assert current.status_code == 200
    current_headers = {"Authorization": f"Bearer {current.json()['access_token']}"}

    # Ni le jeton seul, ni un mot de passe seul ne suffisent à remplacer le
    # facteur actif : il faut aussi le code TOTP courant.
    assert raw_client.post("/api/admin/auth/mfa/setup", json={}, headers=current_headers).status_code == 401
    assert (
        raw_client.post(
            "/api/admin/auth/mfa/setup",
            json={"password": PASSWORD},
            headers=current_headers,
        ).status_code
        == 401
    )

    rotated = raw_client.post(
        "/api/admin/auth/mfa/setup",
        json={"password": PASSWORD, "code": totp_code(first_secret)},
        headers=current_headers,
    )
    assert rotated.status_code == 200, rotated.text
    new_secret = rotated.json()["secret"]
    activation_token = rotated.json()["activation_token"]

    # La rotation révoque les sessions existantes.
    assert raw_client.get("/api/admin/auth/me", headers=current_headers).status_code == 401

    activated = raw_client.post(
        "/api/admin/auth/mfa/activate",
        json={"activation_token": activation_token, "code": totp_code(new_secret)},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["enabled"] is True
    assert len(activated.json()["recovery_codes"]) == 8

    assert _login(raw_client, admin.email, mfa_code=totp_code(first_secret)).status_code == 401
    assert _login(raw_client, admin.email, mfa_code=totp_code(new_secret)).status_code == 200


def test_production_requires_mfa_and_only_issues_a_restricted_enrollment_token(
    raw_client, db_session, monkeypatch
):
    admin = bootstrap_super_admin(
        db_session,
        email="mfa.enroll@example.com",
        display_name="Admin enrôlement",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    monkeypatch.setattr(admin_auth, "_admin_mfa_required", lambda: True)

    login = _login(raw_client, admin.email)
    assert login.status_code == 200, login.text
    body = login.json()
    assert body["mfa_enrollment_required"] is True
    assert body["access_token"] is None
    enrollment_token = body["enrollment_token"]

    # Ce jeton ne donne accès à aucune route administrative.
    denied = raw_client.get(
        "/api/admin/auth/me", headers={"Authorization": f"Bearer {enrollment_token}"}
    )
    assert denied.status_code == 401

    setup = raw_client.post(
        "/api/admin/auth/mfa/setup",
        json={},
        headers={"Authorization": f"Bearer {enrollment_token}"},
    )
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    activated = raw_client.post(
        "/api/admin/auth/mfa/activate",
        json={"activation_token": setup.json()["activation_token"], "code": totp_code(secret)},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["access_token"]

    # La MFA est désormais exigée à la connexion.
    missing = _login(raw_client, admin.email)
    assert missing.status_code == 401
    assert _login(raw_client, admin.email, mfa_code=totp_code(secret)).status_code == 200


def test_mfa_reset_requires_another_admin(raw_client, db_session):
    admin = bootstrap_super_admin(
        db_session,
        email="mfa.reset@example.com",
        display_name="Admin reset",
        password=PASSWORD,
        confirmation=PASSWORD,
    )
    token = _login(raw_client, admin.email).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    response = raw_client.post(f"/api/admin/roles/admins/{admin.id}/mfa/reset", headers=headers)
    assert response.status_code == 400
