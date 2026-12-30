import re
from datetime import timedelta

import pyotp
import pytest
from sqlalchemy import select

from app.core.db import utcnow
from app.main import app
from app.models import User, UserSession
from tests.conftest import API, Client, sign_in

PUBLIC = {"login", "forgot_password", "reset_password", "health"}


def routes():
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            if operation["operationId"] not in PUBLIC:
                yield method.upper(), path


@pytest.mark.parametrize(("method", "path"), sorted(routes()))
def test_every_route_needs_a_session(world, method, path):
    response = Client(app).request(method, re.sub(r"\{\w+\}", "x", path), json={})
    assert response.status_code == 401, response.text


def test_wrong_password_and_unknown_email_look_the_same(world):
    client = Client(app)
    answers = [
        client.ask("POST", "/auth/login", 401, json={"email": e, "password": "wrong"})
        for e in ("viewer@demo.buildsure.example", "nobody@example.com")
    ]
    assert answers[0] == answers[1]


def invite(demo, email, role="REVIEWER"):
    link = demo("admin").ask("POST", "/team", 201, json={"email": email, "name": "New Person", "role": role})["link"]
    token = link.split("#")[1]
    client = Client(app)
    client.ask("POST", "/auth/reset-password", json={"token": token, "password": "a-long-password"})
    client.ask("POST", "/auth/reset-password", 422, json={"token": token, "password": "a-long-password"})
    return sign_in(email, "a-long-password")


def test_lockout(demo):
    invite(demo, "lock@example.com")
    client = Client(app)
    for _ in range(5):
        client.ask("POST", "/auth/login", 401, json={"email": "lock@example.com", "password": "wrong"})
    client.ask("POST", "/auth/login", 429, json={"email": "lock@example.com", "password": "a-long-password"})


def test_mfa(demo, db):
    client = invite(demo, "mfa@example.com")
    secret = client.ask("POST", "/auth/mfa/setup")["secret"]
    client.ask("POST", "/auth/mfa/enable", 422, json={"code": "000000"})
    client.ask("POST", "/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()})

    second = Client(app)
    state = second.ask("POST", "/auth/login", json={"email": "mfa@example.com", "password": "a-long-password"})
    assert state["next_step"] == "MFA"
    assert second.ask("GET", "/projects", 401)["error"]["code"] == "mfa_pending"
    # The code that was just used cannot be used again.
    second.ask("POST", "/auth/mfa/verify", 422, json={"code": pyotp.TOTP(secret).now()})
    user = db.scalar(select(User).where(User.email == "mfa@example.com"))
    user.mfa_last_step = 0
    db.commit()
    assert second.ask("POST", "/auth/mfa/verify", json={"code": pyotp.TOTP(secret).now()})["next_step"] == "READY"
    second.ask("GET", "/projects")


def test_expired_session(demo, db):
    client = invite(demo, "expired@example.com")
    user = db.scalar(select(User).where(User.email == "expired@example.com"))
    for session in db.scalars(select(UserSession).where(UserSession.user_id == user.id)):
        session.last_seen_at = utcnow() - timedelta(hours=5)
    db.commit()
    client.ask("GET", "/auth/me", 401)


def test_logout_ends_the_session(demo):
    client = demo("viewer")
    cookie = client.cookies.get("buildsure_session")
    client.ask("POST", "/auth/logout")
    client.cookies.set("buildsure_session", cookie, path="/api")
    client.ask("GET", "/auth/me", 401)


def test_cross_site_writes_are_refused(demo):
    client = demo("admin")
    client.ask("POST", "/notifications/read", 403, json={}, headers={"Origin": "https://evil.example"})
    client.ask("POST", "/notifications/read", json={}, headers={"Origin": "http://localhost:5173"})


def test_forgot_password_does_not_reveal_accounts(world):
    client = Client(app)
    answers = {str(client.ask("POST", "/auth/forgot-password", json={"email": e})) for e in
               ("viewer@demo.buildsure.example", "nobody@example.com")}  # fmt: skip
    assert len(answers) == 1


def test_session_cookie_flags(world):
    response = Client(app).post(
        f"{API}/auth/login", json={"email": "viewer@demo.buildsure.example", "password": "demo-password-2026"}
    )
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
