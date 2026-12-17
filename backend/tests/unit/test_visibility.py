"""Who can find a question in the bank.

app.visibility answers this twice: can_discover() decides for one question in Python, and
discoverable() narrows a query in SQL so the bank can be listed in one round trip. The two
must agree, so the last test here runs every user against every question both ways and
compares, which is what would catch a change made to one and not the other.
"""

import pytest
from sqlalchemy import select

from app.models import (
    Course,
    Enrolment,
    Org,
    Question,
    QuestionStatus,
    QuestionVersion,
    Role,
    User,
    Visibility,
)
from app.visibility import can_discover, discoverable


@pytest.fixture()
def world(db_session):
    """Two institutions, three courses, and a user in each interesting position.

    Glasgow runs chem101 (Ada and Brian both teach it) and chem202 (Ada teaches, Sam
    studies). Edinburgh runs chem999, where Eve teaches. Nobody is in two institutions.

    Returns:
        A dict of the users, courses and organisations by name.
    """
    s = db_session
    glasgow, edinburgh = Org(name="Glasgow"), Org(name="Edinburgh")
    s.add_all([glasgow, edinburgh])
    s.flush()

    chem101 = Course(title="chem101", lti_context_id="c101", org_id=glasgow.id)
    chem202 = Course(title="chem202", lti_context_id="c202", org_id=glasgow.id)
    chem999 = Course(title="chem999", lti_context_id="c999", org_id=edinburgh.id)
    s.add_all([chem101, chem202, chem999])

    people = {
        n: User(display_name=n, email=f"{n}@example.org")
        for n in ("ada", "brian", "sam", "eve", "nomad")
    }
    s.add_all(people.values())
    s.flush()

    s.add_all(
        [
            # Ada teaches both Glasgow courses.
            Enrolment(course_id=chem101.id, user_id=people["ada"].id, role=Role.instructor),
            Enrolment(course_id=chem202.id, user_id=people["ada"].id, role=Role.instructor),
            # Brian teaches alongside Ada on chem101 only.
            Enrolment(course_id=chem101.id, user_id=people["brian"].id, role=Role.instructor),
            # Sam studies chem202: same course as Ada, but not staff.
            Enrolment(course_id=chem202.id, user_id=people["sam"].id, role=Role.student),
            # Eve teaches, but at the other institution.
            Enrolment(course_id=chem999.id, user_id=people["eve"].id, role=Role.instructor),
            # nomad is enrolled nowhere.
        ]
    )
    s.commit()
    return {
        "users": people,
        "courses": {"chem101": chem101, "chem202": chem202, "chem999": chem999},
        "orgs": {"glasgow": glasgow, "edinburgh": edinburgh},
    }


def _question(
    session, author: User, visibility: str, status: str = QuestionStatus.published
) -> Question:
    """Add a question by this author, with a current version so it can be listed."""
    q = Question(author_id=author.id, visibility=visibility, status=status)
    session.add(q)
    session.flush()
    v = QuestionVersion(question_id=q.id, version_no=1, title="Unknown ester", created_by=author.id)
    session.add(v)
    session.flush()
    q.current_version_id = v.id
    session.commit()
    return q


class TestPrivate:
    def test_the_author_can_find_their_own(self, db_session, world):
        q = _question(db_session, world["users"]["ada"], Visibility.private)
        assert can_discover(db_session, q, world["users"]["ada"])

    @pytest.mark.parametrize("who", ["brian", "sam", "eve", "nomad"])
    def test_nobody_else_can(self, db_session, world, who):
        q = _question(db_session, world["users"]["ada"], Visibility.private)
        assert not can_discover(db_session, q, world["users"][who])


class TestCourse:
    def test_a_colleague_teaching_the_same_course_can(self, db_session, world):
        q = _question(db_session, world["users"]["ada"], Visibility.course)
        assert can_discover(db_session, q, world["users"]["brian"])

    def test_a_student_on_the_same_course_cannot(self, db_session, world):
        """Students never browse the bank: it would show them questions not yet set."""
        q = _question(db_session, world["users"]["ada"], Visibility.course)
        assert not can_discover(db_session, q, world["users"]["sam"])

    def test_staff_at_another_institution_cannot(self, db_session, world):
        q = _question(db_session, world["users"]["ada"], Visibility.course)
        assert not can_discover(db_session, q, world["users"]["eve"])


class TestOrg:
    def test_anyone_in_the_same_institution_can(self, db_session, world):
        """Sam is a student, but org visibility is about the institution, not the role."""
        q = _question(db_session, world["users"]["ada"], Visibility.org)
        assert can_discover(db_session, q, world["users"]["sam"])

    def test_the_other_institution_cannot(self, db_session, world):
        q = _question(db_session, world["users"]["ada"], Visibility.org)
        assert not can_discover(db_session, q, world["users"]["eve"])

    def test_a_course_without_an_organisation_grants_nothing(self, db_session, world):
        """Fails closed: a course recorded before organisations existed has org_id NULL,
        and NULL must not match another NULL into visibility."""
        world["courses"]["chem101"].org_id = None
        world["courses"]["chem202"].org_id = None
        db_session.commit()
        q = _question(db_session, world["users"]["ada"], Visibility.org)
        assert not can_discover(db_session, q, world["users"]["sam"])


class TestPublic:
    @pytest.mark.parametrize("who", ["brian", "sam", "eve", "nomad"])
    def test_any_signed_in_user_can(self, db_session, world, who):
        q = _question(db_session, world["users"]["ada"], Visibility.public)
        assert can_discover(db_session, q, world["users"][who])


class TestStatus:
    @pytest.mark.parametrize("visibility", list(Visibility))
    def test_a_draft_is_the_authors_alone_whatever_its_visibility(
        self, db_session, world, visibility
    ):
        """Visibility never widens an unpublished question: a public draft is a draft."""
        q = _question(db_session, world["users"]["ada"], visibility, QuestionStatus.draft)
        assert can_discover(db_session, q, world["users"]["ada"])
        assert not can_discover(db_session, q, world["users"]["brian"])

    def test_the_author_finds_their_own_draft(self, db_session, world):
        q = _question(db_session, world["users"]["ada"], Visibility.private, QuestionStatus.draft)
        assert can_discover(db_session, q, world["users"]["ada"])


def test_the_query_filter_agrees_with_the_predicate(db_session, world):
    """Every user against every question, both ways.

    can_discover() and discoverable() are separate implementations of one rule - one in
    Python for a single question, one in SQL for the whole bank. A change to either alone
    shows up here.
    """
    ada = world["users"]["ada"]
    questions = [
        _question(db_session, ada, v, st)
        for v in Visibility
        for st in (QuestionStatus.published, QuestionStatus.draft)
    ]
    # Brian authors one too, so the filter is exercised on questions the viewer owns.
    questions.append(_question(db_session, world["users"]["brian"], Visibility.private))

    mismatches = []
    for user in world["users"].values():
        by_query = {
            q.id
            for q in db_session.scalars(
                discoverable(
                    select(Question).where(Question.current_version_id.is_not(None)),
                    user,
                    db_session,
                )
            )
        }
        by_predicate = {q.id for q in questions if can_discover(db_session, q, user)}
        if by_query != by_predicate:
            mismatches.append(
                f"{user.display_name}: query={sorted(by_query)} predicate={sorted(by_predicate)}"
            )
    assert not mismatches, "filter and predicate disagree:\n" + "\n".join(mismatches)
