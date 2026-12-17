"""Who gets in without a launch, and what a student may not reach (app.deps)."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.db import SessionLocal
from app.lti.session import SessionClaims, issue
from app.main import app, check_identity_settings
from app.models import Role, User


@pytest.fixture()
def anonymous(db):
    """A client with no session cookie at all."""
    with TestClient(app, base_url="https://tool.example.org") as client:
        yield client


def sign_in(client, user_id: int, role: Role) -> None:
    """Put a session cookie on the client, as a launch would have.

    Args:
        client: The test client.
        user_id: The user the session names.
        role: The role the launch carried.
    """
    client.cookies.set(
        settings.session_cookie,
        issue(SessionClaims(user_id=user_id, role=role)),
        domain="tool.example.org",
    )


def make_user(name: str) -> int:
    """Create a user and return its id.

    Args:
        name: Display name.

    Returns:
        The new user's id.
    """
    with SessionLocal() as s:
        user = User(email=f"{name.lower()}@example.org", display_name=name)
        s.add(user)
        s.commit()
        return user.id


class TestDevLogin:
    """The Phase 0 placeholder, now off unless someone asks for it."""

    def test_the_shipped_default_is_off(self):
        """An insecure mode is opt-in.

        Read the field's default rather than a live Settings, which would only tell us what
        this process was started with. Flipping this back turns every deployment that
        forgot the variable into an open answer-key server, which is how it used to be.
        """
        assert Settings.model_fields["dev_login"].default is False

    def test_no_signing_key_is_committed(self):
        """A key in a public repository is a key everyone has, so there is no default."""
        assert Settings.model_fields["session_secret"].default is None

    def test_off_an_unauthenticated_request_is_refused(self, anonymous, monkeypatch):
        monkeypatch.setattr(settings, "dev_login", False)
        response = anonymous.get("/api/questions")
        assert response.status_code == 401
        assert "through your course" in response.json()["detail"]

    def test_off_a_launched_session_still_works(self, anonymous, monkeypatch):
        user_id = make_user("Ada")
        monkeypatch.setattr(settings, "dev_login", False)
        sign_in(anonymous, user_id, Role.instructor)
        assert anonymous.get("/api/questions").status_code == 200

    def test_on_every_caller_is_the_dev_instructor(self, anonymous, monkeypatch):
        monkeypatch.setattr(settings, "dev_login", True)
        assert anonymous.get("/api/questions").status_code == 200
        assert anonymous.get("/api/questions/1/author").status_code in (403, 404)


class TestStartupGuard:
    """What app.main refuses to serve (app.main.check_identity_settings)."""

    def test_sessions_only_and_a_per_process_key_is_refused(self):
        with pytest.raises(RuntimeError, match="CHEMFLUX_SESSION_SECRET"):
            check_identity_settings(dev_login=False, secret_configured=False)

    def test_sessions_only_with_a_configured_key_is_allowed(self):
        check_identity_settings(dev_login=False, secret_configured=True)

    def test_dev_login_warns_rather_than_refusing(self, caplog):
        with caplog.at_level(logging.WARNING, logger="app"):
            check_identity_settings(dev_login=True, secret_configured=False)
        assert "CHEMFLUX_DEV_LOGIN is on" in caplog.text


class TestStaffOnlyRoutes:
    """Answer keys are the whole secret of a question bank."""

    AUTHOR_ROUTES = [
        ("get", "/api/questions/1/author"),
        ("post", "/api/questions/1/publish"),
    ]

    @pytest.mark.parametrize("method,path", AUTHOR_ROUTES)
    def test_a_student_is_refused(self, anonymous, method, path):
        sign_in(anonymous, make_user("Sam"), Role.student)
        response = getattr(anonymous, method)(path)
        assert response.status_code == 403
        assert "Only instructors" in response.json()["detail"]

    def test_a_student_may_still_solve(self, anonymous):
        sign_in(anonymous, make_user("Sam"), Role.student)
        assert anonymous.get("/api/questions").status_code == 200

    def test_an_instructor_gets_past_the_gate(self, anonymous):
        sign_in(anonymous, make_user("Ada"), Role.instructor)
        # 404 because the question does not exist, not 403: the gate let them through.
        assert anonymous.get("/api/questions/1/author").status_code == 404


def test_a_session_naming_a_deleted_user_is_signed_out(anonymous):
    user_id = make_user("Ghost")
    with SessionLocal() as s:
        s.delete(s.get(User, user_id))
        s.commit()
    sign_in(anonymous, user_id, Role.instructor)
    response = anonymous.get("/api/questions")
    assert response.status_code == 401
    assert "no longer valid" in response.json()["detail"]


class TestWhoAmI:
    """/api/me is how the frontend decides whether to offer the authoring screens."""

    def test_the_dev_fallback_says_so(self, anonymous, monkeypatch):
        monkeypatch.setattr(settings, "dev_login", True)
        body = anonymous.get("/api/me").json()
        assert body["is_staff"] is True
        assert body["launched"] is False
        assert body["display_name"] == "Dev Instructor"

    def test_a_student_is_not_staff(self, anonymous):
        sign_in(anonymous, make_user("Sam"), Role.student)
        body = anonymous.get("/api/me").json()
        assert body["role"] == "student"
        assert body["is_staff"] is False

    def test_an_instructor_is(self, anonymous):
        sign_in(anonymous, make_user("Ada"), Role.instructor)
        assert anonymous.get("/api/me").json()["is_staff"] is True

    def test_it_needs_a_session_when_dev_login_is_off(self, anonymous, monkeypatch):
        monkeypatch.setattr(settings, "dev_login", False)
        assert anonymous.get("/api/me").status_code == 401
