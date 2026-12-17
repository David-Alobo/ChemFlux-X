"""Who can see and change what. Uses dependency overrides to act as different users."""

from app.models import Role
from app.samples import SAMPLE_ANSWER_KEY

BODY = {
    "title": "Alice's draft",
    "prompt_md": "Identify it.",
    "answer_key": SAMPLE_ANSWER_KEY.model_dump(),
}
JDX = b"##TITLE=t\n##JCAMP-DX=5.01\n##END=\n"


def _create(client, **overrides):
    r = client.post("/api/questions", json={**BODY, **overrides})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_drafts_are_private_to_their_author(client, as_user):
    as_user("Alice")
    qid = _create(client)
    assert any(q["id"] == qid for q in client.get("/api/questions").json())

    as_user("Bob")
    assert all(q["id"] != qid for q in client.get("/api/questions").json())
    assert client.get(f"/api/questions/{qid}").status_code == 404
    r = client.post(f"/api/questions/{qid}/attempts", json={"structure": "CCO"})
    assert r.status_code == 404


def test_published_questions_are_visible_to_everyone(client, as_user):
    as_user("Alice")
    qid = _create(client)
    client.post(f"/api/questions/{qid}/publish")

    as_user("Bob")
    assert client.get(f"/api/questions/{qid}").status_code == 200
    r = client.post(f"/api/questions/{qid}/attempts", json={"structure": "COc1ccc(C(C)=O)cc1"})
    assert r.status_code == 200 and r.json()["correct"]


def test_only_the_author_sees_the_answer_key(client, as_user):
    as_user("Alice")
    qid = _create(client)
    client.post(f"/api/questions/{qid}/publish")
    assert client.get(f"/api/questions/{qid}/author").status_code == 200

    as_user("Bob")
    assert client.get(f"/api/questions/{qid}/author").status_code == 403
    assert "answer_key" not in client.get(f"/api/questions/{qid}").json()


def test_only_the_author_can_edit_publish_or_upload(client, as_user):
    as_user("Alice")
    qid = _create(client)

    as_user("Bob")
    assert client.put(f"/api/questions/{qid}", json=BODY).status_code == 403
    assert client.post(f"/api/questions/{qid}/publish").status_code == 403
    r = client.post(
        f"/api/questions/{qid}/spectra",
        files={"file": ("x.jdx", JDX)},
        data={"kind": "1H"},
    )
    assert r.status_code == 403


class TestBankVisibility:
    """The bank list honours visibility; see tests/unit/test_visibility.py for the rule.

    These check the wiring only: that /api/questions goes through the filter at all, and
    that visibility does not leak into access, which is governed by the resource link.
    """

    def _publish(self, client, visibility: str) -> int:
        """Create and publish a question at this visibility, returning its id."""
        made = client.post(
            "/api/questions",
            json={
                "title": "Unknown ester",
                "visibility": visibility,
                "payload": {"formula": "C4H8O2"},
                "answer_key": {"accepted": ["CCOC(C)=O"], "formula": "C4H8O2"},
            },
        )
        assert made.status_code == 201, made.text
        qid = made.json()["id"]
        assert client.post(f"/api/questions/{qid}/publish").status_code == 200
        return qid

    def test_a_private_question_is_not_in_another_users_bank(self, client, as_user):
        qid = self._publish(client, "private")
        as_user("Stranger")
        listed = {q["id"] for q in client.get("/api/questions").json()}
        assert qid not in listed

    def test_a_public_question_is(self, client, as_user):
        """Public is the one visibility that goes to a second instructor first, so it
        reaches the bank only once approved. See tests/integration/test_question_review.py.
        """
        qid = self._publish(client, "public")
        as_user("Reviewer")
        approved = client.post(f"/api/review/questions/{qid}", json={"approve": True})
        assert approved.status_code == 200, approved.text
        as_user("Stranger")
        listed = {q["id"] for q in client.get("/api/questions").json()}
        assert qid in listed

    def test_the_author_still_sees_their_private_question(self, client):
        qid = self._publish(client, "private")
        assert qid in {q["id"] for q in client.get("/api/questions").json()}

    def test_visibility_does_not_gate_access(self, client, as_user):
        """The point of the design: a student launched into a private question can still
        open it. Narrowing visibility must never break a running assignment."""
        qid = self._publish(client, "private")
        as_user("Sam", Role.student)
        assert client.get(f"/api/questions/{qid}").status_code == 200
