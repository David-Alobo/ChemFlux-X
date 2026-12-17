"""Who can find a question in the bank.

Visibility governs **discovery and reuse**, not access. A student who is launched into a
question from their course reaches it through the resource link, whatever the question's
visibility; see ``_can_view`` in ``app.routers.questions``. Nothing here is on a student's
path to answering a question, so tightening a level can never break a running assignment.

The four levels, and the evidence each one needs:

``private``
    The author alone. Needs nothing.
``course``
    Staff who teach alongside the author: a user with an instructor enrolment on a course
    where the author also has one. Colleagues can reuse each other's questions; students
    never browse the bank, so discovery stays with staff.
``org``
    Anyone sharing an organisation with the author. An organisation is created per
    registered LTI platform, so in practice this is "anyone from the same institution".
``public``
    Any signed-in user.

Both ``course`` and ``org`` are symmetric: they compare the viewer's enrolments against the
author's. A question carries no course or organisation of its own, because an author can
teach on several and the question belongs to the author, not to a timetable.
"""

from sqlalchemy import Select, and_, exists, or_, select
from sqlalchemy.orm import Session

from app.models import Course, Enrolment, Question, QuestionStatus, Role, User, Visibility


def _course_ids(session: Session, user_id: int, staff_only: bool = False) -> set[int]:
    """The courses a user is enrolled on.

    Args:
        session: Database session.
        user_id: The user whose enrolments to read.
        staff_only: Count only enrolments that carry an instructor role.

    Returns:
        The course ids, empty if the user is enrolled on nothing.
    """
    stmt = select(Enrolment.course_id).where(Enrolment.user_id == user_id)
    if staff_only:
        stmt = stmt.where(Enrolment.role == Role.instructor)
    return set(session.scalars(stmt))


def _org_ids(session: Session, user_id: int) -> set[int]:
    """The organisations a user belongs to, through the courses they are enrolled on.

    A course whose org_id is NULL contributes nothing: it predates organisations, or its
    platform was registered before they were recorded. Such a course can never make a
    question org-visible, which fails closed.

    Args:
        session: Database session.
        user_id: The user whose organisations to read.

    Returns:
        The organisation ids, empty if none of the user's courses has one.
    """
    stmt = (
        select(Course.org_id)
        .join(Enrolment, Enrolment.course_id == Course.id)
        .where(Enrolment.user_id == user_id, Course.org_id.is_not(None))
    )
    return set(session.scalars(stmt))


def can_discover(session: Session, question: Question, user: User) -> bool:
    """Say whether a user may find this question in the bank.

    The author always can, whatever the visibility and whatever the status: an author must
    be able to find their own drafts.

    Args:
        session: Database session.
        question: The question being considered.
        user: The user doing the looking.

    Returns:
        True if the question should appear to this user in the bank.
    """
    if question.author_id == user.id:
        return True
    if question.status != QuestionStatus.published:
        # Only the author sees anything unpublished. Visibility never widens that:
        # a public draft is still a draft.
        return False
    if question.visibility == Visibility.public:
        return True
    if question.visibility == Visibility.course:
        mine = _course_ids(session, user.id, staff_only=True)
        return bool(mine and mine & _course_ids(session, question.author_id, staff_only=True))
    if question.visibility == Visibility.org:
        mine = _org_ids(session, user.id)
        return bool(mine and mine & _org_ids(session, question.author_id))
    return False


def discoverable(stmt: Select, user: User, session: Session) -> Select:
    """Narrow a question query to what this user may find.

    Kept as a query filter rather than a loop over ``can_discover`` so the bank can be
    listed in one round trip and paged later. The two must agree; ``test_visibility.py``
    checks them against each other for every level.

    Args:
        stmt: A select over Question to narrow.
        user: The user doing the looking.
        session: Database session, used to read the user's own enrolments once.

    Returns:
        The select with a visibility condition applied.
    """
    staff_courses = _course_ids(session, user.id, staff_only=True)
    orgs = _org_ids(session, user.id)

    # The author shares a staff enrolment with this user on some course.
    shares_course = exists(
        select(Enrolment.user_id)
        .where(
            Enrolment.user_id == Question.author_id,
            Enrolment.role == Role.instructor,
            Enrolment.course_id.in_(staff_courses),
        )
        .correlate(Question)
    )
    # The author has a course in one of this user's organisations.
    shares_org = exists(
        select(Enrolment.user_id)
        .join(Course, Course.id == Enrolment.course_id)
        .where(Enrolment.user_id == Question.author_id, Course.org_id.in_(orgs))
        .correlate(Question)
    )

    visible_to_others = and_(
        Question.status == QuestionStatus.published,
        or_(
            Question.visibility == Visibility.public,
            and_(Question.visibility == Visibility.course, shares_course)
            if staff_courses
            else False,
            and_(Question.visibility == Visibility.org, shares_org) if orgs else False,
        ),
    )
    return stmt.where(or_(Question.author_id == user.id, visible_to_others))
