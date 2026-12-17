"""Who gets in without a launch, and what a student may not reach (app.deps)."""

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import SessionLocal
from app.lti.session import SessionClaims, issue
from app.main import app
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
    """The Phase 0 placeholder, now something that can be switched off."""

    def test_on_by_default_every_caller_is_the_dev_instructor(self, anonymous):
        assert anonymous.get("/api/questions").status_code == 200
        assert anonymous.get("/api/questions/1/author").status_code in (403, 404)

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

    def test_the_dev_fallback_says_so(self, anonymous):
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
