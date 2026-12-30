from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from ec_web.models import InviteToken, User, db


def test_self_registration_creates_pending_user_without_autologin_or_email_leak(app, client, csrf_token_for):
    client.get("/register")
    csrf = csrf_token_for(client)

    resp1 = client.post(
        "/register",
        data={
            "_csrf_token": csrf,
            "full_name": "Смирнов А.А.",
            "email": "new.employee@example.com",
            "password": "StrongPassword123!",
            "password2": "StrongPassword123!",
        },
        follow_redirects=False,
    )
    assert resp1.status_code == 200
    text1 = resp1.get_data(as_text=True)
    assert "ожидает" in text1.lower() or "подтверждения" in text1.lower()

    with client.session_transaction() as sess:
        assert "user_id" not in sess

    with app.app_context():
        u = User.query.filter_by(email="new.employee@example.com").first()
        assert u is not None
        assert u.approval_status == "pending"
        assert u.is_verified is False

    resp2 = client.post(
        "/register",
        data={
            "_csrf_token": csrf,
            "full_name": "Другой Человек",
            "email": "new.employee@example.com",
            "password": "AnotherPassword999!",
            "password2": "AnotherPassword999!",
        },
        follow_redirects=False,
    )
    assert resp2.status_code == 200
    text2 = resp2.get_data(as_text=True)
    assert "уже зарегистрирован" not in text2.lower()
    assert text2 == text1


def test_pending_and_rejected_users_get_403_on_protected_routes_and_login(app, client, make_user, csrf_token_for):
    pending = make_user(email="wait@example.com", password="Password123!", approval_status="pending", is_verified=False)
    rejected = make_user(email="rej@example.com", password="Password123!", approval_status="rejected", is_verified=False)

    csrf = csrf_token_for(client)
    login_pending = client.post(
        "/login",
        data={"_csrf_token": csrf, "email": "wait@example.com", "password": "Password123!"},
    )
    assert login_pending.status_code == 403
    with client.session_transaction() as sess:
        assert "user_id" not in sess

    for target_user in (pending, rejected):
        with client.session_transaction() as sess:
            sess["user_id"] = target_user.id
            sess["session_token"] = target_user.session_id
            sess["_csrf_token"] = csrf

        assert client.get("/api/journal").status_code == 403
        assert client.post("/api/jobs", headers={"X-CSRF-Token": csrf}).status_code == 403
        assert client.post("/analyze", headers={"X-CSRF-Token": csrf}).status_code == 403


def test_valid_invite_token_activates_user_and_cannot_be_reused(app, client, csrf_token_for):
    raw_token = "invite-secret-token-123456"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    with app.app_context():
        inv = InviteToken(
            token_hash=token_hash,
            role="expert",
            created_by="admin",
            expires_at=datetime.now() + timedelta(hours=24),
            created_at=datetime.now(),
        )
        db.session.add(inv)
        db.session.commit()

    csrf = csrf_token_for(client)
    resp = client.post(
        f"/register?invite={raw_token}",
        data={
            "_csrf_token": csrf,
            "invite": raw_token,
            "full_name": "Приглашённый Эксперт",
            "email": "invited@example.com",
            "password": "StrongPassword123!",
            "password2": "StrongPassword123!",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302

    with app.app_context():
        u = User.query.filter_by(email="invited@example.com").first()
        assert u is not None
        assert u.approval_status == "active"
        assert u.is_verified is True
        assert u.role == "expert"
        inv_db = InviteToken.query.filter_by(token_hash=token_hash).first()
        assert inv_db.used_at is not None

    with client.session_transaction() as sess:
        sess.clear()
        sess["_csrf_token"] = csrf

    reuse = client.post(
        f"/register?invite={raw_token}",
        data={
            "_csrf_token": csrf,
            "invite": raw_token,
            "full_name": "Повторный",
            "email": "second@example.com",
            "password": "StrongPassword123!",
            "password2": "StrongPassword123!",
        },
    )
    assert reuse.status_code == 400


def test_dead_verify_routes_are_removed(app, client, csrf_token_for):
    rules = {r.rule for r in app.url_map.iter_rules()}
    assert "/verify" not in rules
    assert "/verify/resend" not in rules
    csrf = csrf_token_for(client)
    assert client.get("/verify").status_code == 404
    assert client.post("/verify/resend", headers={"X-CSRF-Token": csrf}).status_code == 404
