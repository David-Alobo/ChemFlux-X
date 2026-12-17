"""The instructor's review queue.

Grading sets ``needs_review`` on an attempt whose structure passes every consistency check
without being an accepted answer, and tells the student "it has been sent to your
instructor for review". Until this module existed nothing ever showed it to anyone: the
flag was written and never read, so the promise made to the student was not kept.

A queue item is a candidate alternative answer. Accepting one adds the structure to the
question's accepted answers **as a new version**, because attempts point at versions and
rewriting a published version would change what earlier attempts were marked against.

What accepting does **not** do is change the student's mark. Their score has already been
posted to the gradebook over AGS, and this tool cannot re-post it: the score went with the
student's own launch, and a reviewing instructor holds no session for it. Silently moving
the mark here would leave the app and the gradebook disagreeing with nobody told. The
response says so instead, and the instructor adjusts the mark in the VLE where it lives.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import SessionDep, StaffDep
from app.grading import AnswerKey, ValidationReport, chem, validate_answer_key
from app.models import Attempt, Question, QuestionStatus, QuestionVersion, User
from app.publication import can_review
from app.schemas import SpectrumOut, spectrum_out

router = APIRouter(prefix="/api", tags=["review"])


class ReviewItem(BaseModel):
    """One attempt waiting on an author's decision."""

    attempt_id: int
    question_id: int
    question_title: str
    version_no: int
    submitted_smiles: str
    canonical_smiles: str | None
    score: float
    submitted_at: str
    already_accepted: bool = Field(
        description="True when this structure has since been added to the answer key, "
        "so the decision is already effectively made."
    )


class ReviewDecision(BaseModel):
    """Accept the structure as an alternative answer, or reject it."""

    accept: bool
    note: str = ""


class ReviewOutcome(BaseModel):
    """What the decision changed."""

    attempt_id: int
    accepted: bool
    new_version_no: int | None = None
    mark_unchanged: bool = True
    message: str


def _queue_items(session: Session, user: User) -> list[Attempt]:
    """Attempts awaiting review on questions this user wrote.

    Args:
        session: Database session.
        user: The author whose queue to read.

    Returns:
        The flagged attempts, oldest first so the longest wait is dealt with first.
    """
    stmt = (
        select(Attempt)
        .join(QuestionVersion, QuestionVersion.id == Attempt.question_version_id)
        .join(Question, Question.id == QuestionVersion.question_id)
        .where(Attempt.needs_review.is_(True), Question.author_id == user.id)
        .order_by(Attempt.submitted_at)
    )
    return list(session.scalars(stmt))


def _accepted_now(session: Session, attempt: Attempt) -> bool:
    """Say whether this attempt's structure is already an accepted answer.

    Two students can submit the same alternative, and the first acceptance settles it for
    both. Comparison is by InChIKey rather than by string, so the same molecule drawn a
    different way still counts.

    Args:
        session: Database session.
        attempt: The flagged attempt.

    Returns:
        True if the question's current answer key already accepts this structure.
    """
    version = session.get(QuestionVersion, attempt.question_version_id)
    question = session.get(Question, version.question_id)
    current = question.current_version
    try:
        key = AnswerKey.model_validate(current.answer_key)
        mine = chem.inchikey(chem.parse_structure(attempt.submitted_smiles), key.stereo)
    except Exception:
        # An unparseable attempt or key cannot be matched. Say "not accepted" and let the
        # instructor look: failing closed here only means one extra item in the queue.
        return False
    for smiles in key.accepted:
        try:
            if chem.inchikey(chem.parse_structure(smiles), key.stereo) == mine:
                return True
        except chem.StructureError:
            continue
    return False


@router.get("/review", response_model=list[ReviewItem])
def list_review_queue(session: SessionDep, user: StaffDep):
    """Attempts on this author's questions that passed every check but were not the key.

    Args:
        session: Database session.
        user: The signed-in author; only their own questions appear.

    Returns:
        The queue, oldest first.
    """
    items = []
    for attempt in _queue_items(session, user):
        version = session.get(QuestionVersion, attempt.question_version_id)
        items.append(
            ReviewItem(
                attempt_id=attempt.id,
                question_id=version.question_id,
                question_title=version.title,
                version_no=version.version_no,
                submitted_smiles=attempt.submitted_smiles,
                canonical_smiles=attempt.canonical_smiles,
                score=float(attempt.score),
                submitted_at=attempt.submitted_at.isoformat(),
                already_accepted=_accepted_now(session, attempt),
            )
        )
    return items


@router.post("/review/{attempt_id}", response_model=ReviewOutcome)
def decide(attempt_id: int, body: ReviewDecision, session: SessionDep, user: StaffDep):
    """Accept the attempt's structure as an alternative answer, or reject it.

    Accepting writes a new question version whose answer key also accepts this structure.
    The new key is validated first: an alternative that the key's own rules reject, for
    instance one whose formula disagrees, is refused rather than published.

    Args:
        attempt_id: The flagged attempt being decided.
        body: Accept or reject, with an optional note.
        session: Database session.
        user: The signed-in author; only the question's author may decide.

    Returns:
        What changed, including whether a new version was written.

    Raises:
        HTTPException: 404 if the attempt is not in this user's queue, 422 if accepting
            would produce an answer key that fails validation.
    """
    attempt = session.get(Attempt, attempt_id)
    if attempt is None or not attempt.needs_review:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing to review")
    version = session.get(QuestionVersion, attempt.question_version_id)
    question = session.get(Question, version.question_id)
    if question.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the author can review this")

    if not body.accept:
        attempt.needs_review = False
        session.commit()
        return ReviewOutcome(
            attempt_id=attempt.id,
            accepted=False,
            message="Rejected. The student's mark is unchanged.",
        )

    current = question.current_version
    key = AnswerKey.model_validate(current.answer_key)
    structure = attempt.canonical_smiles or attempt.submitted_smiles

    if _accepted_now(session, attempt):
        # Another student got there first, or the author added it by hand. Clear the flag
        # without writing a version that would differ from the last one in nothing.
        attempt.needs_review = False
        session.commit()
        return ReviewOutcome(
            attempt_id=attempt.id,
            accepted=True,
            message="Already an accepted answer; no new version written.",
        )

    key.accepted = [*key.accepted, structure]
    report = validate_answer_key(key)
    if not report.ok:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {
                "message": "Accepting this structure would make the answer key invalid",
                "errors": report.errors,
            },
        )

    new_version = QuestionVersion(
        question=question,
        version_no=current.version_no + 1,
        title=current.title,
        prompt_md=current.prompt_md,
        payload=current.payload,
        answer_key=key.model_dump(),
        validation_report=report.model_dump(),
        created_by=user.id,
    )
    session.add(new_version)
    session.flush()
    question.current_version = new_version
    attempt.needs_review = False
    session.commit()

    return ReviewOutcome(
        attempt_id=attempt.id,
        accepted=True,
        new_version_no=new_version.version_no,
        message=(
            f"Accepted as an alternative answer in version {new_version.version_no}. "
            "Students answering from now on get full marks for it. This student's mark "
            "was already posted to the gradebook and has not been changed; adjust it "
            "there if you want to."
        ),
    )


# --- questions awaiting a second pair of eyes -------------------------------------------------


class QuestionReviewItem(BaseModel):
    """A question whose author has published it to the shared bank, awaiting review.

    Carries the spectra and the whole validation report, not a summary of them. The
    reviewer is being asked whether the question is answerable from the data given, and
    that question cannot be answered without the data: they cannot open the question
    itself, because it is not published and the question endpoints refuse it to everyone
    but its author.
    """

    question_id: int
    title: str
    prompt_md: str
    payload: dict[str, Any]
    version_no: int
    author_name: str
    formula: str
    accepted: list[str]
    validation_report: ValidationReport
    spectra: list[SpectrumOut]


class QuestionReviewDecision(BaseModel):
    """Approve the question, or send it back to its author."""

    approve: bool
    note: str = ""


class QuestionReviewOutcome(BaseModel):
    """What the decision did to the question."""

    question_id: int
    status: str
    message: str


@router.get("/review/questions", response_model=list[QuestionReviewItem])
def list_question_review_queue(session: SessionDep, user: StaffDep):
    """Public questions waiting for a reviewer, excluding this user's own.

    An author never sees their own question here: a second pair of eyes is the entire
    point, so there is nothing for them to do with it.

    Args:
        session: Database session.
        user: The signed-in instructor.

    Returns:
        The queue, oldest first.
    """
    stmt = (
        select(Question)
        .where(
            Question.status == QuestionStatus.in_review,
            Question.author_id != user.id,
            Question.current_version_id.is_not(None),
        )
        .order_by(Question.id)
    )
    items = []
    for question in session.scalars(stmt):
        version = question.current_version
        key = AnswerKey.model_validate(version.answer_key)
        author = session.get(User, question.author_id)
        items.append(
            QuestionReviewItem(
                question_id=question.id,
                title=version.title,
                prompt_md=version.prompt_md,
                payload=version.payload or {},
                version_no=version.version_no,
                author_name=author.display_name if author else "Unknown",
                formula=key.formula,
                accepted=key.accepted,
                validation_report=ValidationReport.model_validate(
                    version.validation_report or {"ok": False, "errors": [], "warnings": []}
                ),
                spectra=[spectrum_out(s) for s in version.spectra],
            )
        )
    return items


@router.post("/review/questions/{question_id}", response_model=QuestionReviewOutcome)
def decide_question(
    question_id: int,
    body: QuestionReviewDecision,
    session: SessionDep,
    user: StaffDep,
):
    """Approve a question into the shared bank, or send it back to its author.

    Sending back returns it to ``draft``, which is the only state its author can edit from.
    The note is the reviewer's reason; it is returned to the caller and shown to the author
    in the outcome rather than stored, because a question sent back is expected to be
    edited and republished rather than argued with.

    Args:
        question_id: The question being decided.
        body: Approve or send back, with an optional note.
        session: Database session.
        user: The signed-in instructor; may not be the author.

    Returns:
        The question's new status.

    Raises:
        HTTPException: 404 if it is not awaiting review, 403 if the caller wrote it.
    """
    question = session.get(Question, question_id)
    if question is None or question.status != QuestionStatus.in_review:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No question awaiting review")
    if not can_review(question, user):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "A question needs a second pair of eyes: its author cannot review it",
        )

    if body.approve:
        question.status = QuestionStatus.published
        message = "Approved and published to the shared bank."
    else:
        question.status = QuestionStatus.draft
        message = "Sent back to the author as a draft."
        if body.note:
            message = f"{message} Note: {body.note}"
    session.commit()
    return QuestionReviewOutcome(question_id=question.id, status=question.status, message=message)
