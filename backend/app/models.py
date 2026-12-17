"""Database models.

Design notes
- Questions are owned by authors, not courses. Courses reach questions through assignment_items,
  which is what makes sharing and forking across courses possible.
- Every attempt records the exact question_version it was graded against, so fixing a question
  never rewrites past grades.
- answer_key / payload / breakdown are JSON so grading policies can evolve without migrations.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# JSONB on Postgres, plain JSON elsewhere (SQLite for local dev and tests).
JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Role(StrEnum):
    student = "student"
    instructor = "instructor"
    reviewer = "reviewer"
    admin = "admin"


class Visibility(StrEnum):
    private = "private"
    course = "course"
    org = "org"
    public = "public"


class QuestionStatus(StrEnum):
    draft = "draft"
    in_review = "in_review"
    published = "published"
    retired = "retired"


class QuestionType(StrEnum):
    structure_elucidation = "structure_elucidation"
    draw_structure = "draw_structure"
    multiple_choice = "multiple_choice"


class SpectrumKind(StrEnum):
    h1 = "1H"
    c13 = "13C"
    dept = "DEPT"
    cosy = "COSY"
    hsqc = "HSQC"
    hmbc = "HMBC"
    ir = "IR"
    ms = "MS"


# --- identity & tenancy -------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Org(Base):
    __tablename__ = "orgs"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))


class OrgMember(Base):
    __tablename__ = "org_members"
    org_id: Mapped[int] = mapped_column(ForeignKey("orgs.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default=Role.student)


# --- LTI 1.3 plumbing (used from Phase 2) -------------------------------------------------


class LtiPlatform(Base):
    __tablename__ = "lti_platforms"
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer: Mapped[str] = mapped_column(String(500))
    client_id: Mapped[str] = mapped_column(String(200))
    # One organisation per registered platform: an institution registers its VLE once, so
    # the platform is the only thing a launch carries that reliably names the institution.
    # Nullable because platforms registered before organisations existed have none, and a
    # course with no organisation simply never satisfies org visibility.
    org_id: Mapped[int | None] = mapped_column(ForeignKey("orgs.id"))
    auth_login_url: Mapped[str] = mapped_column(String(500))
    auth_token_url: Mapped[str] = mapped_column(String(500))
    jwks_url: Mapped[str] = mapped_column(String(500))
    __table_args__ = (UniqueConstraint("issuer", "client_id"),)


class LtiDeployment(Base):
    __tablename__ = "lti_deployments"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("lti_platforms.id"))
    deployment_id: Mapped[str] = mapped_column(String(200))
    org_id: Mapped[int | None] = mapped_column(ForeignKey("orgs.id"))


class LtiResourceLink(Base):
    __tablename__ = "lti_resource_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    deployment_id: Mapped[int] = mapped_column(ForeignKey("lti_deployments.id"))
    resource_link_id: Mapped[str] = mapped_column(String(200))
    assignment_id: Mapped[int | None] = mapped_column(ForeignKey("assignments.id"))
    ags_lineitem_url: Mapped[str | None] = mapped_column(String(500))


class LtiUserMap(Base):
    __tablename__ = "lti_user_map"
    platform_id: Mapped[int] = mapped_column(ForeignKey("lti_platforms.id"), primary_key=True)
    lti_sub: Mapped[str] = mapped_column(String(255), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class LtiLogin(Base):
    """One OIDC login in flight, between the platform's login request and its launch.

    The state and nonce are generated at /lti/login and must come back at /lti/launch. The
    row is deleted when it is used, which is what stops a captured id_token being replayed:
    the second launch finds no row for the nonce. Expired rows are swept on each login.
    """

    __tablename__ = "lti_logins"
    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64), unique=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("lti_platforms.id"))
    # Where to send the browser once the launch is verified; from target_link_uri.
    target_link_uri: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- courses -------------------------------------------------------------------------------


class Course(Base):
    __tablename__ = "courses"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int | None] = mapped_column(ForeignKey("orgs.id"))
    title: Mapped[str] = mapped_column(String(300))
    lti_context_id: Mapped[str | None] = mapped_column(String(255))


class Enrolment(Base):
    __tablename__ = "enrolments"
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default=Role.student)


# --- question bank -------------------------------------------------------------------------


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(40), default=QuestionType.structure_elucidation)
    visibility: Mapped[str] = mapped_column(String(20), default=Visibility.private)
    licence: Mapped[str] = mapped_column(String(40), default="CC-BY-4.0")
    status: Mapped[str] = mapped_column(String(20), default=QuestionStatus.draft)
    # use_alter: questions <-> question_versions reference each other.
    current_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("question_versions.id", use_alter=True, name="fk_questions_current_version")
    )
    forked_from_id: Mapped[int | None] = mapped_column(ForeignKey("questions.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    versions: Mapped[list["QuestionVersion"]] = relationship(
        back_populates="question",
        foreign_keys="QuestionVersion.question_id",
        order_by="QuestionVersion.version_no",
    )
    current_version: Mapped["QuestionVersion | None"] = relationship(
        foreign_keys=[current_version_id], post_update=True
    )
    tags: Mapped[list["QuestionTag"]] = relationship(cascade="all, delete-orphan")


class QuestionVersion(Base):
    __tablename__ = "question_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    prompt_md: Mapped[str] = mapped_column(Text, default="")
    # What the student is shown: formula, which spectra, staging of data.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # Accepted structures + grading policy + observed-data facts (see app.grading.AnswerKey).
    answer_key: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # Results of publish-time validation (structures parse, formula consistent, ...).
    validation_report: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    question: Mapped[Question] = relationship(back_populates="versions", foreign_keys=[question_id])
    spectra: Mapped[list["Spectrum"]] = relationship(back_populates="question_version")
    __table_args__ = (UniqueConstraint("question_id", "version_no"),)


class Spectrum(Base):
    __tablename__ = "spectra"
    id: Mapped[int] = mapped_column(primary_key=True)
    question_version_id: Mapped[int] = mapped_column(ForeignKey("question_versions.id"))
    kind: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(300))
    storage_key: Mapped[str] = mapped_column(String(500))
    # Always shown to students: real instrument data vs predicted/simulated.
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str | None] = mapped_column(String(300))
    licence: Mapped[str | None] = mapped_column(String(40))
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # solvent, field, ...

    question_version: Mapped[QuestionVersion] = relationship(back_populates="spectra")


class QuestionTag(Base):
    __tablename__ = "question_tags"
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    tag: Mapped[str] = mapped_column(String(80), primary_key=True)


# --- delivery ------------------------------------------------------------------------------


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    title: Mapped[str] = mapped_column(String(300))
    # attempts allowed, hint policy, due date, ...
    settings: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class AssignmentItem(Base):
    __tablename__ = "assignment_items"
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id"), primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    # NULL = always deliver the latest published version.
    pinned_version_id: Mapped[int | None] = mapped_column(ForeignKey("question_versions.id"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    points: Mapped[float] = mapped_column(Numeric(6, 2), default=1)


# --- student work --------------------------------------------------------------------------


class Attempt(Base):
    __tablename__ = "attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    assignment_id: Mapped[int | None] = mapped_column(ForeignKey("assignments.id"))
    question_version_id: Mapped[int] = mapped_column(ForeignKey("question_versions.id"))
    submitted_smiles: Mapped[str] = mapped_column(Text)
    canonical_smiles: Mapped[str | None] = mapped_column(Text)
    inchikey: Mapped[str | None] = mapped_column(String(27))
    score: Mapped[float] = mapped_column(Numeric(5, 4), default=0)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    feedback: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    hints_used: Mapped[int] = mapped_column(Integer, default=0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TutorMessage(Base):
    __tablename__ = "tutor_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("attempts.id"))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    tool_calls: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- quality loop --------------------------------------------------------------------------


class QuestionFlag(Base):
    __tablename__ = "question_flags"
    id: Mapped[int] = mapped_column(primary_key=True)
    question_version_id: Mapped[int] = mapped_column(ForeignKey("question_versions.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")


class ItemStats(Base):
    __tablename__ = "item_stats"
    question_version_id: Mapped[int] = mapped_column(
        ForeignKey("question_versions.id"), primary_key=True
    )
    n_attempts: Mapped[int] = mapped_column(Integer, default=0)
    p_correct: Mapped[float | None] = mapped_column(Numeric(5, 4))
    discrimination: Mapped[float | None] = mapped_column(Numeric(5, 4))
    avg_hints: Mapped[float | None] = mapped_column(Numeric(6, 3))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
