"""The rule deciding when publishing needs a second pair of eyes.

These are the rule itself, with no database behind them; what the endpoints do with it is
in tests/integration/test_question_review.py.
"""

import pytest

from app.models import Question, QuestionStatus, User, Visibility
from app.publication import can_review, needs_review, status_after_publish


def _question(visibility: str, author_id: int = 1, status: str = QuestionStatus.draft) -> Question:
    """A question object with only the fields the rule reads."""
    return Question(author_id=author_id, visibility=visibility, status=status)


def _user(user_id: int) -> User:
    """A user object with only the field the rule reads."""
    user = User(email=f"u{user_id}@example.org", display_name=f"User {user_id}")
    user.id = user_id
    return user


@pytest.mark.parametrize("visibility", [Visibility.private, Visibility.course, Visibility.org])
def test_narrower_than_public_needs_no_reviewer(visibility):
    """Reviewing takes a second instructor, and a department may have only one. Requiring
    it below `public` would leave them unable to share at all."""
    assert needs_review(_question(visibility)) is False
    assert status_after_publish(_question(visibility)) == QuestionStatus.published


def test_public_needs_a_reviewer():
    assert needs_review(_question(Visibility.public)) is True
    assert status_after_publish(_question(Visibility.public)) == QuestionStatus.in_review


def test_only_a_question_in_review_can_be_decided():
    for status in (QuestionStatus.draft, QuestionStatus.published, QuestionStatus.retired):
        q = _question(Visibility.public, author_id=1, status=status)
        assert can_review(q, _user(2)) is False


def test_another_instructor_may_review():
    q = _question(Visibility.public, author_id=1, status=QuestionStatus.in_review)
    assert can_review(q, _user(2)) is True


def test_the_author_may_not_review_their_own():
    q = _question(Visibility.public, author_id=1, status=QuestionStatus.in_review)
    assert can_review(q, _user(1)) is False
