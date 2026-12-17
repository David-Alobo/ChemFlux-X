from typing import Any

from pydantic import BaseModel, Field

from app.grading import AnswerKey, Check, ValidationReport


class SpectrumOut(BaseModel):
    id: int
    kind: str
    filename: str
    url: str
    is_simulated: bool
    source: str | None = None
    meta: dict[str, Any] = {}


class QuestionSummary(BaseModel):
    id: int
    title: str
    type: str
    status: str
    visibility: str
    version_no: int


class QuestionOut(QuestionSummary):
    """What a student sees. Never includes the answer key."""

    version_id: int
    prompt_md: str
    payload: dict[str, Any]
    spectra: list[SpectrumOut]


class QuestionAuthorOut(QuestionOut):
    """What the author sees."""

    answer_key: AnswerKey
    validation_report: ValidationReport


class QuestionIn(BaseModel):
    title: str = Field(..., max_length=300)
    prompt_md: str = ""
    payload: dict[str, Any] = {}
    answer_key: AnswerKey
    visibility: str = "private"
    licence: str = "CC-BY-4.0"
    tags: list[str] = []


class AttemptIn(BaseModel):
    structure: str = Field(..., description="SMILES or MOL block from the structure editor")
    assignment_id: int | None = None
    hints_used: int = 0


class AttemptOut(BaseModel):
    attempt_id: int
    score: float
    correct: bool
    needs_review: bool
    canonical_smiles: str | None
    feedback: list[str]
    checks: list[Check]
    # Whether the score reached the platform's gradebook. None means there was none to
    # reach: a dev login, or an activity launched without grades switched on. False means
    # the platform was asked and said no, which the page should not hide from a student
    # who will otherwise think their mark is recorded.
    grade_reported: bool | None = None
