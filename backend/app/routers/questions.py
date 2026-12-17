import logging

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import storage
from app.config import settings
from app.deps import Principal, PrincipalDep, SessionDep, StaffDep, UserDep
from app.grading import AnswerKey, ValidationReport, chem, grade, validate_answer_key
from app.lti.ags import AgsError, post_score
from app.models import (
    Attempt,
    LtiPlatform,
    LtiResourceLink,
    Question,
    QuestionStatus,
    QuestionTag,
    QuestionVersion,
    Spectrum,
    SpectrumKind,
)
from app.publication import status_after_publish
from app.schemas import (
    AttemptIn,
    AttemptOut,
    QuestionAuthorOut,
    QuestionIn,
    QuestionOut,
    QuestionSummary,
    SpectrumOut,
)
from app.visibility import discoverable

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["questions"])

MAX_SPECTRUM_BYTES = 20 * 1024 * 1024
SPECTRUM_EXTENSIONS = {".jdx", ".dx", ".jcamp", ".jdf"}


# --- helpers -------------------------------------------------------------------------------


def _get_question(session, question_id: int) -> Question:
    q = session.get(Question, question_id)
    if q is None or q.current_version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    return q


def _can_view(q: Question, user) -> bool:
    return q.status == QuestionStatus.published or q.author_id == user.id


def _spectrum_out(s: Spectrum) -> SpectrumOut:
    return SpectrumOut(
        id=s.id,
        kind=s.kind,
        filename=s.filename,
        url=f"{settings.public_base_url}/api/spectra/{s.id}/file",
        is_simulated=s.is_simulated,
        source=s.source,
        meta=s.meta or {},
    )


def _question_out(q: Question) -> dict:
    v = q.current_version
    return dict(
        id=q.id,
        title=v.title,
        type=q.type,
        status=q.status,
        visibility=q.visibility,
        version_no=v.version_no,
        version_id=v.id,
        prompt_md=v.prompt_md,
        payload=v.payload,
        spectra=[_spectrum_out(s) for s in v.spectra],
    )


def _author_out(q: Question) -> QuestionAuthorOut:
    v = q.current_version
    return QuestionAuthorOut(
        **_question_out(q),
        answer_key=AnswerKey.model_validate(v.answer_key),
        validation_report=ValidationReport.model_validate(v.validation_report),
    )


def _new_version(session, q: Question, body: QuestionIn, user, version_no: int):
    report = validate_answer_key(body.answer_key)
    v = QuestionVersion(
        question=q,
        version_no=version_no,
        title=body.title,
        prompt_md=body.prompt_md,
        payload=body.payload,
        answer_key=body.answer_key.model_dump(),
        validation_report=report.model_dump(),
        created_by=user.id,
    )
    session.add(v)
    session.flush()
    q.current_version = v
    return v


# --- question bank -------------------------------------------------------------------------


@router.get("/questions", response_model=list[QuestionSummary])
def list_questions(session: SessionDep, user: UserDep):
    # Visibility governs the bank, not access: a student launched into a question reaches
    # it through the resource link whatever its visibility, so narrowing this list can
    # never stop a running assignment. See app/visibility.py.
    stmt = discoverable(
        select(Question).where(Question.current_version_id.is_not(None)), user, session
    )
    rows = session.scalars(stmt.order_by(Question.id)).all()
    return [
        QuestionSummary(
            id=q.id,
            title=q.current_version.title,
            type=q.type,
            status=q.status,
            visibility=q.visibility,
            version_no=q.current_version.version_no,
        )
        for q in rows
    ]


@router.get("/questions/{question_id}", response_model=QuestionOut)
def get_question(question_id: int, session: SessionDep, user: UserDep):
    q = _get_question(session, question_id)
    if not _can_view(q, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    return QuestionOut(**_question_out(q))


@router.get("/questions/{question_id}/author", response_model=QuestionAuthorOut)
def get_question_for_author(question_id: int, session: SessionDep, user: StaffDep):
    q = _get_question(session, question_id)
    if q.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the author can see the answer key")
    return _author_out(q)


@router.post("/questions", response_model=QuestionAuthorOut, status_code=201)
def create_question(body: QuestionIn, session: SessionDep, user: StaffDep):
    q = Question(author_id=user.id, visibility=body.visibility, licence=body.licence)
    q.tags = [QuestionTag(tag=t) for t in dict.fromkeys(body.tags)]
    session.add(q)
    session.flush()
    _new_version(session, q, body, user, version_no=1)
    session.commit()
    return _author_out(q)


@router.put("/questions/{question_id}", response_model=QuestionAuthorOut)
def update_question(question_id: int, body: QuestionIn, session: SessionDep, user: StaffDep):
    """Edits always create a new version; past attempts keep pointing at the old one.

    Spectra are carried over to the new version unless replaced via the upload endpoint.

    A draft may be saved in any state, broken answer key and all: that is what a draft is for,
    and publish() is the gate. A *published* question is already in front of students, so an
    edit whose answer key fails validation is refused rather than accepted. This keeps the
    invariant the rest of the app relies on: a published question's current version always
    validates. Refusing is preferred to silently unpublishing, which would pull a live question
    out from under a class part way through a session.
    """
    q = _get_question(session, question_id)
    if q.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the author can edit")
    if q.status == QuestionStatus.published:
        report = validate_answer_key(body.answer_key)
        if not report.ok:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                {
                    "message": "This question is published, so its answer key must stay valid. "
                    "Nothing was changed.",
                    "errors": report.errors,
                },
            )
    old = q.current_version
    v = _new_version(session, q, body, user, version_no=old.version_no + 1)
    for s in old.spectra:
        session.add(
            Spectrum(
                question_version_id=v.id,
                kind=s.kind,
                filename=s.filename,
                storage_key=s.storage_key,
                is_simulated=s.is_simulated,
                source=s.source,
                licence=s.licence,
                meta=s.meta,
            )
        )
    q.visibility = body.visibility
    q.licence = body.licence
    q.tags = [QuestionTag(tag=t) for t in dict.fromkeys(body.tags)]
    session.commit()
    session.refresh(v)
    return _author_out(q)


@router.post("/questions/{question_id}/publish", response_model=QuestionAuthorOut)
def publish_question(question_id: int, session: SessionDep, user: StaffDep):
    q = _get_question(session, question_id)
    if q.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the author can publish")
    v = q.current_version
    report = validate_answer_key(AnswerKey.model_validate(v.answer_key))
    v.validation_report = report.model_dump()
    if not report.ok:
        session.commit()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "Answer key failed validation", "errors": report.errors},
        )
    # A public question enters the shared bank, where people who cannot see the answer key
    # will find and set it, so it goes to another instructor first. Anything narrower
    # publishes outright. See app/publication.py for why review stops at public.
    q.status = status_after_publish(q)
    session.commit()
    return _author_out(q)


@router.post("/validate-key", response_model=ValidationReport)
def validate_key(key: AnswerKey):
    """Dry-run validation for the question editor."""
    return validate_answer_key(key)


# --- spectra -------------------------------------------------------------------------------


@router.post("/questions/{question_id}/spectra", response_model=SpectrumOut, status_code=201)
async def upload_spectrum(
    question_id: int,
    session: SessionDep,
    user: StaffDep,
    file: UploadFile = File(...),
    kind: SpectrumKind = Form(...),
    is_simulated: bool = Form(False),
    source: str | None = Form(None),
    licence: str | None = Form(None),
):
    q = _get_question(session, question_id)
    if q.author_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the author can upload spectra")
    name = file.filename or "spectrum.jdx"
    if not any(name.lower().endswith(ext) for ext in SPECTRUM_EXTENSIONS):
        raise HTTPException(422, f"Expected a JCAMP-DX file ({', '.join(SPECTRUM_EXTENSIONS)})")
    data = await file.read(MAX_SPECTRUM_BYTES + 1)
    if len(data) > MAX_SPECTRUM_BYTES:
        raise HTTPException(413, "Spectrum file too large")
    if b"##" not in data[:2000]:
        raise HTTPException(422, "This does not look like a JCAMP-DX file")

    s = Spectrum(
        question_version_id=q.current_version_id,
        kind=kind,
        filename=name,
        storage_key=storage.save(data, name),
        is_simulated=is_simulated,
        source=source,
        licence=licence,
    )
    session.add(s)
    session.commit()
    return _spectrum_out(s)


@router.get("/spectra/{spectrum_id}/file")
def get_spectrum_file(spectrum_id: int, session: SessionDep):
    s = session.get(Spectrum, spectrum_id)
    if s is None:
        raise HTTPException(404, "Spectrum not found")
    return FileResponse(
        storage.path_for(s.storage_key), media_type="chemical/x-jcamp-dx", filename=s.filename
    )


# --- attempts ------------------------------------------------------------------------------


def _report_grade(session: Session, principal: Principal, score: float) -> bool | None:
    """Send a score to the gradebook the launch came from, if there is one.

    Never raises. A grade that did not arrive is the course organiser's problem to chase;
    losing the student's attempt over it would be a worse answer to the same situation.

    Args:
        session: Database session.
        principal: The caller, carrying the launch this attempt belongs to.
        score: The score, from 0 to 1.

    Returns:
        True if the platform accepted it, False if it refused or could not be reached, and
        None when there was no gradebook to post to — a dev login, an activity launched
        without grades switched on, or an instructor trying the question themselves.
    """
    if principal.platform_id is None or principal.resource_link_id is None:
        return None
    # An instructor working through a question is not a submission, and the platform knows
    # it: Moodle answers 400 to a score for anyone who is not a graded participant. Asking
    # and being refused would tell them their mark went missing, which is not what happened.
    if principal.is_staff:
        return None
    link = session.get(LtiResourceLink, principal.resource_link_id)
    platform = session.get(LtiPlatform, principal.platform_id)
    if link is None or platform is None or not link.ags_lineitem_url:
        return None
    try:
        post_score(session, link, platform, principal.id, score)
    except AgsError as exc:
        log.warning("Grade passback failed for user %s: %s", principal.id, exc)
        return False
    return True


@router.post("/questions/{question_id}/attempts", response_model=AttemptOut)
def submit_attempt(question_id: int, body: AttemptIn, session: SessionDep, principal: PrincipalDep):
    user = principal.user
    q = _get_question(session, question_id)
    if not _can_view(q, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    v = q.current_version
    # An empty canvas is a mis-click, not an answer. Graded, it would score zero, be saved
    # as an attempt, and post that zero to the gradebook, so one stray click on Check could
    # cost a student the mark for the question. Refused here: nothing is recorded and
    # nothing is sent to the platform. A drawing that is merely wrong is still marked.
    if chem.is_empty(body.structure):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Draw a structure before checking it.",
        )
    result = grade(body.structure, AnswerKey.model_validate(v.answer_key))

    attempt = Attempt(
        user_id=user.id,
        assignment_id=body.assignment_id,
        question_version_id=v.id,
        submitted_smiles=body.structure,
        canonical_smiles=result.canonical_smiles,
        inchikey=result.inchikey,
        score=result.score,
        breakdown={c.id: c.passed for c in result.checks},
        feedback=result.feedback,
        hints_used=body.hints_used,
        needs_review=result.needs_review,
    )
    session.add(attempt)
    session.commit()
    # After the commit, on purpose: the attempt is saved whatever the platform does next.
    reported = _report_grade(session, principal, float(result.score))
    return AttemptOut(
        attempt_id=attempt.id,
        score=result.score,
        correct=result.correct,
        needs_review=result.needs_review,
        canonical_smiles=result.canonical_smiles,
        feedback=result.feedback,
        checks=result.checks,
        grade_reported=reported,
    )
