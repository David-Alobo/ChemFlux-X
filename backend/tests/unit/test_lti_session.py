"""Unit tests for the session cookie a launch leaves behind (app.lti.session)."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import settings
from app.lti.session import ALGORITHM, SessionClaims, issue, read
from app.models import Role


@pytest.fixture()
def claims():
    return SessionClaims(user_id=7, role=Role.instructor, platform_id=1, context_id="course-1")


def test_round_trips(claims):
    back = read(issue(claims))
    assert back is not None
    assert back.user_id == 7
    assert back.role is Role.instructor
    assert back.context_id == "course-1"


def test_a_missing_cookie_is_simply_not_signed_in():
    assert read(None) is None
    assert read("") is None


@pytest.mark.parametrize("rubbish", ["not-a-jwt", "a.b.c", "x" * 200])
def test_rubbish_is_not_signed_in_either(rubbish):
    assert read(rubbish) is None


def test_a_cookie_signed_with_another_secret_is_refused(claims):
    forged = jwt.encode(
        claims.model_dump()
        | {"iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(hours=1)},
        "a-different-secret",
        algorithm=ALGORITHM,
    )
    assert read(forged) is None


def test_an_expired_cookie_is_refused(claims):
    past = datetime.now(UTC) - timedelta(hours=2)
    stale = jwt.encode(
        claims.model_dump() | {"iat": past, "exp": past + timedelta(hours=1)},
        settings.session_secret,
        algorithm=ALGORITHM,
    )
    assert read(stale) is None


def test_a_cookie_without_an_expiry_is_refused(claims):
    """An unexpiring session is a permanent one; require exp rather than assume it."""
    forever = jwt.encode(claims.model_dump(), settings.session_secret, algorithm=ALGORITHM)
    assert read(forever) is None


def test_an_edited_payload_is_refused(claims):
    """The whole point: a student cannot promote themselves by editing the cookie."""
    cookie = issue(claims)
    header, payload, signature = cookie.split(".")
    student = SessionClaims(user_id=7, role=Role.student)
    tampered = jwt.encode(
        student.model_dump()
        | {"iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(hours=1)},
        settings.session_secret,
        algorithm=ALGORITHM,
    ).split(".")[1]
    assert read(f"{header}.{tampered}.{signature}") is None


def test_the_none_algorithm_is_refused(claims):
    """alg=none is the classic JWT forgery; PyJWT must not accept it here."""
    unsigned = jwt.encode(
        claims.model_dump()
        | {"iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(hours=1)},
        key="",
        algorithm="none",
    )
    assert read(unsigned) is None
