"""Seed the database with the sample structure-elucidation problem.

    uv run python -m app.seed

Idempotent: does nothing if a question with the sample title already exists.
"""

from sqlalchemy import select

from app import storage
from app.db import SessionLocal
from app.deps import current_user
from app.grading import validate_answer_key
from app.models import Question, QuestionStatus, QuestionTag, QuestionVersion, Spectrum
from app.samples import (
    SAMPLE_ANSWER_KEY,
    SAMPLE_C13_PEAKS,
    SAMPLE_H1_PEAKS,
    SAMPLE_PAYLOAD,
    SAMPLE_PROMPT,
    SAMPLE_TITLE,
)
from app.spectra.simulate import simulate_1h, simulate_13c, to_jcamp

SIM_SOURCE = "Simulated by ChemFlux-X from approximate literature shifts (CDCl3)"


def seed() -> int:
    with SessionLocal() as session:
        existing = session.scalar(
            select(QuestionVersion.question_id).where(QuestionVersion.title == SAMPLE_TITLE)
        )
        if existing:
            print(f"Sample question already present (id={existing}).")
            return existing

        user = current_user(session)
        report = validate_answer_key(SAMPLE_ANSWER_KEY)
        assert report.ok, report.errors

        q = Question(
            author_id=user.id,
            visibility="public",
            status=QuestionStatus.published,
            tags=[QuestionTag(tag=t) for t in ("ketone", "aromatic", "ether", "intro")],
        )
        session.add(q)
        session.flush()
        v = QuestionVersion(
            question=q,
            version_no=1,
            title=SAMPLE_TITLE,
            prompt_md=SAMPLE_PROMPT,
            payload=SAMPLE_PAYLOAD,
            answer_key=SAMPLE_ANSWER_KEY.model_dump(),
            validation_report=report.model_dump(),
            created_by=user.id,
        )
        session.add(v)
        session.flush()
        q.current_version = v

        for kind, nucleus, freq, xs_ys in (
            ("1H", "1H", 400.0, simulate_1h(SAMPLE_H1_PEAKS, freq_mhz=400.0)),
            ("13C", "13C", 100.6, simulate_13c(SAMPLE_C13_PEAKS, freq_mhz=100.6)),
        ):
            xs, ys = xs_ys
            text = to_jcamp(xs, ys, title=f"Unknown A {kind} NMR", nucleus=nucleus, freq_mhz=freq)
            name = f"unknown_a_{kind}.jdx"
            session.add(
                Spectrum(
                    question_version_id=v.id,
                    kind=kind,
                    filename=name,
                    storage_key=storage.save(text.encode(), name),
                    is_simulated=True,
                    source=SIM_SOURCE,
                    licence="CC0-1.0",
                    meta={"solvent": "CDCl3", "frequency_mhz": freq},
                )
            )
        session.commit()
        print(f"Seeded sample question id={q.id}")
        return q.id


if __name__ == "__main__":
    seed()
