"""End-to-end API tests against a fresh SQLite database per test."""

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Attempt, QuestionTag, QuestionVersion, Spectrum
from app.samples import SAMPLE_ANSWER_KEY
from app.seed import seed

ANSWER = "COc1ccc(C(C)=O)cc1"
JDX = b"##TITLE=test\n##JCAMP-DX=5.01\n##END=\n"


def _new_question(client, **overrides):
    body = {
        "title": "Test question",
        "prompt_md": "Identify it.",
        "payload": {"formula": "C9H10O2"},
        "answer_key": SAMPLE_ANSWER_KEY.model_dump(),
        "tags": ["ketone", "ketone", "aromatic"],
    }
    body.update(overrides)
    r = client.post("/api/questions", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _upload(client, qid, name="s.jdx", data=JDX, **form):
    return client.post(
        f"/api/questions/{qid}/spectra",
        files={"file": (name, data, "chemical/x-jcamp-dx")},
        data={"kind": "1H", **form},
    )


# --- basics --------------------------------------------------------------------------------


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_root_redirects_to_docs(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/docs"


def test_openapi_schema_lists_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/questions/{question_id}/attempts" in paths


def test_unknown_question_is_404(client):
    assert client.get("/api/questions/999").status_code == 404
    assert client.post("/api/questions/999/attempts", json={"structure": "C"}).status_code == 404
    assert client.get("/api/spectra/999/file").status_code == 404


def test_cors_allows_the_dev_frontend(client):
    r = client.options(
        "/api/questions",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


# --- seed ----------------------------------------------------------------------------------


def test_seed_is_idempotent_and_serves_spectra(client):
    qid = seed()
    assert seed() == qid

    q = client.get(f"/api/questions/{qid}").json()
    assert q["status"] == "published"
    assert "answer_key" not in q  # never leaked to students
    assert {s["kind"] for s in q["spectra"]} == {"1H", "13C"}
    assert all(s["is_simulated"] for s in q["spectra"])

    r = client.get(f"/api/spectra/{q['spectra'][0]['id']}/file")
    assert r.status_code == 200
    assert r.text.startswith("##TITLE=") and "##XYDATA=(X++(Y..Y))" in r.text
    assert r.text.rstrip().endswith("##END=")


# --- question lifecycle --------------------------------------------------------------------


def test_create_returns_draft_with_validation_report(client):
    q = _new_question(client)
    assert q["status"] == "draft" and q["version_no"] == 1
    assert q["validation_report"]["ok"]
    assert q["answer_key"]["accepted"] == [ANSWER]


def test_create_rejects_malformed_answer_key(client):
    r = client.post(
        "/api/questions", json={"title": "x", "answer_key": {"accepted": [], "formula": "C"}}
    )
    assert r.status_code == 422


def test_publish_then_edit_creates_new_version(client):
    q = _new_question(client)
    pub = client.post(f"/api/questions/{q['id']}/publish")
    assert pub.status_code == 200 and pub.json()["status"] == "published"

    body = {"title": "Test question (fixed typo)", "answer_key": SAMPLE_ANSWER_KEY.model_dump()}
    v2 = client.put(f"/api/questions/{q['id']}", json=body).json()
    assert v2["version_no"] == 2 and v2["title"].endswith("(fixed typo)")
    assert v2["version_id"] != q["version_id"]


def test_publish_rejects_broken_answer_key(client):
    key = SAMPLE_ANSWER_KEY.model_dump()
    key["formula"] = "C9H12O2"
    q = _new_question(client, answer_key=key)
    assert not q["validation_report"]["ok"]
    r = client.post(f"/api/questions/{q['id']}/publish")
    assert r.status_code == 422 and "C9H12O2" in str(r.json())
    assert client.get(f"/api/questions/{q['id']}").json()["status"] == "draft"


def test_publish_then_edit_with_a_broken_key_is_refused(client):
    """A published question is in front of students, so its answer key must stay valid."""
    q = _new_question(client)
    assert client.post(f"/api/questions/{q['id']}/publish").status_code == 200

    broken = SAMPLE_ANSWER_KEY.model_dump()
    broken["formula"] = "C9H12O2"
    r = client.put(f"/api/questions/{q['id']}", json={"title": "Broken", "answer_key": broken})
    assert r.status_code == 422 and "C9H12O2" in str(r.json())

    after = client.get(f"/api/questions/{q['id']}").json()
    assert after["status"] == "published"  # not silently unpublished
    assert after["version_id"] == q["version_id"]  # and nothing was written
    assert after["title"] == q["title"]


def test_a_draft_may_still_be_saved_with_a_broken_key(client):
    """Drafts are for work in progress; publish is the gate, not every save."""
    q = _new_question(client)
    broken = SAMPLE_ANSWER_KEY.model_dump()
    broken["formula"] = "C9H12O2"
    body = {"title": "Work in progress", "answer_key": broken}
    r = client.put(f"/api/questions/{q['id']}", json=body)
    assert r.status_code == 200
    assert not r.json()["validation_report"]["ok"]


def test_duplicate_tags_are_collapsed(client):
    q = _new_question(client)  # sends ["ketone", "ketone", "aromatic"]
    with SessionLocal() as s:
        tags = s.scalars(select(QuestionTag.tag).where(QuestionTag.question_id == q["id"])).all()
    assert sorted(tags) == ["aromatic", "ketone"]


def test_validate_key_endpoint(client):
    ok = client.post("/api/validate-key", json=SAMPLE_ANSWER_KEY.model_dump()).json()
    assert ok["ok"]
    bad_key = {**SAMPLE_ANSWER_KEY.model_dump(), "formula": "C2H6O"}
    bad = client.post("/api/validate-key", json=bad_key).json()
    assert not bad["ok"] and bad["errors"]


# --- spectra -------------------------------------------------------------------------------


def test_upload_and_download_spectrum(client):
    q = _new_question(client)
    r = _upload(client, q["id"], "my spectrum.jdx", is_simulated="false", source="AV400")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["kind"] == "1H" and not s["is_simulated"] and s["source"] == "AV400"
    assert s["url"].endswith(f"/api/spectra/{s['id']}/file")
    assert client.get(f"/api/spectra/{s['id']}/file").content == JDX
    assert client.get(f"/api/questions/{q['id']}").json()["spectra"][0]["id"] == s["id"]


@pytest.mark.parametrize(
    ("name", "data", "status"),
    [
        ("notes.txt", JDX, 422),  # wrong extension
        ("fake.jdx", b"just some text", 422),  # no JCAMP labels
    ],
)
def test_upload_rejects_non_jcamp(client, name, data, status):
    q = _new_question(client)
    assert _upload(client, q["id"], name, data).status_code == status


def test_upload_rejects_unknown_kind(client):
    q = _new_question(client)
    r = client.post(
        f"/api/questions/{q['id']}/spectra",
        files={"file": ("s.jdx", JDX)},
        data={"kind": "UV-Vis"},
    )
    assert r.status_code == 422


def test_upload_rejects_oversized_file(client, monkeypatch):
    from app.routers import questions

    monkeypatch.setattr(questions, "MAX_SPECTRUM_BYTES", 10)
    q = _new_question(client)
    assert _upload(client, q["id"]).status_code == 413


def test_spectra_carry_over_to_new_version(client):
    q = _new_question(client)
    _upload(client, q["id"])
    body = {"title": "v2", "answer_key": SAMPLE_ANSWER_KEY.model_dump()}
    v2 = client.put(f"/api/questions/{q['id']}", json=body).json()
    assert len(v2["spectra"]) == 1
    with SessionLocal() as s:
        assert s.query(Spectrum).count() == 2  # one row per version, same stored file
        keys = {sp.storage_key for sp in s.query(Spectrum)}
    assert len(keys) == 1


# --- attempts ------------------------------------------------------------------------------


def test_attempt_correct_partial_and_invalid(client):
    qid = seed()
    ok = client.post(f"/api/questions/{qid}/attempts", json={"structure": ANSWER}).json()
    assert ok["correct"] and ok["score"] == 1.0

    partial = client.post(
        f"/api/questions/{qid}/attempts", json={"structure": "COC(=O)c1ccc(C)cc1"}
    ).json()
    assert not partial["correct"] and 0 < partial["score"] < 1
    assert partial["checks"] and partial["feedback"]

    bad = client.post(f"/api/questions/{qid}/attempts", json={"structure": "C1CC"}).json()
    assert bad["score"] == 0 and bad["canonical_smiles"] is None


# An empty canvas, as Ketcher exports it: a counts line reporting zero atoms.
EMPTY_CANVAS = "\n  Ketcher 12172026152\n\n  0  0  0     0  0            999 V2000\nM  END\n"


@pytest.mark.parametrize("structure", [EMPTY_CANVAS, "", "   ", "\n"])
def test_an_empty_submission_is_refused_and_records_nothing(client, structure):
    """A stray click on Check must not cost a student the mark for the question.

    Graded, an empty canvas scores zero, is saved as an attempt, and posts that zero to the
    gradebook. The refusal has to happen before any of that, so the check here is that no
    attempt row appears, not only that the response is a 422.
    """
    qid = seed()
    with SessionLocal() as s:
        before = s.query(Attempt).count()

    r = client.post(f"/api/questions/{qid}/attempts", json={"structure": structure})
    assert r.status_code == 422
    assert r.json()["detail"] == "Draw a structure before checking it."

    with SessionLocal() as s:
        assert s.query(Attempt).count() == before


def test_a_wrong_drawing_is_still_marked(client):
    """The refusal is for an empty canvas only, not for anything that fails to parse.

    A student who drew something has answered the question, and gets a mark and an attempt
    row for it. If this ever starts returning 422, the guard above has grown too wide.
    """
    qid = seed()
    r = client.post(f"/api/questions/{qid}/attempts", json={"structure": "C1CC"})
    assert r.status_code == 200
    assert r.json()["score"] == 0
    with SessionLocal() as s:
        assert s.query(Attempt).count() == 1


def test_attempt_is_stored_with_exact_version(client):
    q = _new_question(client)
    client.post(f"/api/questions/{q['id']}/attempts", json={"structure": ANSWER, "hints_used": 2})
    client.put(
        f"/api/questions/{q['id']}",
        json={"title": "v2", "answer_key": SAMPLE_ANSWER_KEY.model_dump()},
    )
    client.post(f"/api/questions/{q['id']}/attempts", json={"structure": ANSWER})

    with SessionLocal() as s:
        attempts = s.query(Attempt).order_by(Attempt.id).all()
        versions = [s.get(QuestionVersion, a.question_version_id).version_no for a in attempts]
        first = attempts[0]
        assert versions == [1, 2]
        assert first.hints_used == 2 and float(first.score) == 1.0
        assert first.inchikey and first.canonical_smiles


def test_alternative_answer_is_stored_as_needing_review(client):
    key = SAMPLE_ANSWER_KEY.model_dump()
    key["required_fragments"] = []
    q = _new_question(client, answer_key=key)
    r = client.post(
        f"/api/questions/{q['id']}/attempts", json={"structure": "COC(=O)c1ccc(C)cc1"}
    ).json()
    assert r["needs_review"]
    with SessionLocal() as s:
        assert s.query(Attempt).one().needs_review
