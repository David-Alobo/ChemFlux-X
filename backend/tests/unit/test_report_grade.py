"""What `_report_grade` decides before anything is posted to a platform.

The posting itself is covered in test_lti_ags.py. This is about the wiring either side of
it: which launches have a gradebook to reach, and what the student is told when one refuses.
"""

import pytest

from app.deps import Principal
from app.lti.ags import AgsError
from app.models import LtiDeployment, LtiPlatform, LtiResourceLink, Role, User
from app.routers import questions


@pytest.fixture()
def student(db_session):
    """A user row to act as.

    Args:
        db_session: An open session on the test database.

    Returns:
        A saved User.
    """
    user = User(display_name="Sam Student", email="sam@example.org")
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture()
def link(db_session):
    """A platform, deployment and resource link with a line item to post to.

    Args:
        db_session: An open session on the test database.

    Returns:
        A tuple of the saved platform and resource link.
    """
    platform = LtiPlatform(
        issuer="https://moodle.example.org",
        client_id="client-1",
        auth_login_url="https://moodle.example.org/mod/lti/auth.php",
        auth_token_url="https://moodle.example.org/mod/lti/token.php",
        jwks_url="https://moodle.example.org/mod/lti/certs.php",
    )
    db_session.add(platform)
    db_session.flush()
    deployment = LtiDeployment(platform_id=platform.id, deployment_id="1")
    db_session.add(deployment)
    db_session.flush()
    resource_link = LtiResourceLink(
        deployment_id=deployment.id,
        resource_link_id="rl-1",
        ags_lineitem_url="https://moodle.example.org/mod/lti/services.php/2/lineitems/2/lineitem",
    )
    db_session.add(resource_link)
    db_session.commit()
    return platform, resource_link


def _posted(monkeypatch):
    """Replace post_score with a recorder.

    Args:
        monkeypatch: pytest's patcher.

    Returns:
        A list that each call appends its score to.
    """
    calls = []
    monkeypatch.setattr(questions, "post_score", lambda *a, **k: calls.append(a[-1]))
    return calls


class TestNothingToPostTo:
    def test_a_dev_session_has_no_platform(self, db_session, student, monkeypatch):
        calls = _posted(monkeypatch)
        principal = Principal(student, Role.student)
        assert questions._report_grade(db_session, principal, 1.0) is None
        assert calls == []

    def test_a_launch_without_a_line_item(self, db_session, student, link, monkeypatch):
        calls = _posted(monkeypatch)
        platform, resource_link = link
        resource_link.ags_lineitem_url = None
        db_session.commit()
        principal = Principal(student, Role.student, platform.id, resource_link.id)
        assert questions._report_grade(db_session, principal, 1.0) is None
        assert calls == []

    def test_an_instructor_trying_the_question(self, db_session, student, link, monkeypatch):
        # Moodle answers 400 to a score for anyone who is not a graded participant, so
        # asking would turn an instructor's own practice run into a failed passback.
        calls = _posted(monkeypatch)
        platform, resource_link = link
        principal = Principal(student, Role.instructor, platform.id, resource_link.id)
        assert questions._report_grade(db_session, principal, 1.0) is None
        assert calls == []


class TestPosting:
    def test_a_student_score_goes_to_the_platform(self, db_session, student, link, monkeypatch):
        calls = _posted(monkeypatch)
        platform, resource_link = link
        principal = Principal(student, Role.student, platform.id, resource_link.id)
        assert questions._report_grade(db_session, principal, 0.75) is True
        assert calls == [0.75]

    def test_a_refusal_is_reported_not_raised(self, db_session, student, link, monkeypatch):
        def refuse(*args, **kwargs):
            raise AgsError("the platform said no")

        monkeypatch.setattr(questions, "post_score", refuse)
        platform, resource_link = link
        principal = Principal(student, Role.student, platform.id, resource_link.id)
        # False, not an exception: the attempt is already saved, and a student who sees
        # nothing would believe the mark was recorded.
        assert questions._report_grade(db_session, principal, 1.0) is False
