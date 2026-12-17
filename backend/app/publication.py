"""When publishing a question needs a second pair of eyes.

A question an author publishes for their own class, or shares with the colleagues they
teach alongside, is answerable to people who know them. One published ``public`` goes into
a bank any signed-in user can draw from, including people who will never meet the author
and cannot see the answer key. Those go to review first.

Only ``public``. Review deliberately stops there, because reviewing is something another
instructor has to do and the author may be the only one there is: requiring it for
``course`` would leave a single-handed department unable to share a question with itself,
with the question stuck in ``in_review`` and nobody able to move it. Publishing to the
world is worth that cost; publishing to your own corridor is not.

Review is a human decision. A machine-written report may be attached to help the reviewer
(see app.ai_review), but it never approves or blocks: a wrong call here lands on students'
marks, and for a bank other people draw from, accountability should rest with a person.
"""

from app.models import Question, QuestionStatus, User, Visibility


def needs_review(question: Question) -> bool:
    """Say whether publishing this question requires a reviewer.

    Args:
        question: The question being published.

    Returns:
        True if it must go to ``in_review`` rather than straight to ``published``.
    """
    return question.visibility == Visibility.public


def status_after_publish(question: Question) -> str:
    """The status a question takes when its author presses publish.

    Args:
        question: The question being published.

    Returns:
        ``in_review`` for a public question, ``published`` for anything narrower.
    """
    return QuestionStatus.in_review if needs_review(question) else QuestionStatus.published


def can_review(question: Question, user: User) -> bool:
    """Say whether this user may approve or send back this question.

    Any instructor may review, except the author: the point is a second pair of eyes, and
    approving your own work is not that. The staff gate on the endpoint has already
    established that the caller is an instructor.

    Args:
        question: The question awaiting review.
        user: The user attempting to review it.

    Returns:
        True if they may decide it.
    """
    return question.status == QuestionStatus.in_review and question.author_id != user.id
