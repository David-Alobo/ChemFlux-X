"""Peer review of questions before they enter the shared bank.

Publishing a question for your own class is your own business; publishing it `public` puts
it in front of people who cannot see the answer key, so another instructor looks first.
Review stops at `public` on purpose - see app/publication.py.
"""

import pytest

from app.models import Role


def _key(**over) -> dict:
    """A valid answer key, with overrides."""
    return {
        "accepted": ["CCOC(C)=O"],
        "formula": "C4H8O2",
        "observed": {"c13_signals": 4, "h1_signals": 3},
        **over,
    }


def _make(client, visibility: str, title: str = "Unknown ester: C4H8O2") -> int:
    """Create a question at this visibility and return its id."""
    made = client.post(
        "/api/questions",
        json={
            "title": title,
            "prompt_md": "Formula C4H8O2.",
            "visibility": visibility,
            "payload": {"formula": "C4H8O2"},
            "answer_key": _key(),
        },
    )
    assert made.status_code == 201, made.text
    return made.json()["id"]


class TestPublishing:
    @pytest.mark.parametrize("visibility", ["private", "course", "org"])
    def test_a_narrower_question_publishes_outright(self, client, visibility):
        """Review is something another instructor has to do, and the author may be the
        only one there is. Requiring it below `public` would strand them."""
        qid = _make(client, visibility)
        out = client.post(f"/api/questions/{qid}/publish")
        assert out.status_code == 200
        assert out.json()["status"] == "published"

    def test_a_public_question_goes_to_review(self, client):
        qid = _make(client, "public")
        out = client.post(f"/api/questions/{qid}/publish")
        assert out.status_code == 200
        assert out.json()["status"] == "in_review"

    def test_a_question_in_review_is_not_yet_in_the_bank(self, client, as_user):
        """It must not be discoverable until someone has approved it: that is the point."""
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Stranger")
        assert qid not in {q["id"] for q in client.get("/api/questions").json()}

    def test_an_invalid_key_still_blocks_publishing(self, client):
        """Validation runs before review, so a reviewer never sees a broken key."""
        made = client.post(
            "/api/questions",
            json={
                "title": "Broken",
                "prompt_md": "",
                "visibility": "public",
                "payload": {},
                "answer_key": _key(formula="C9H10O2"),  # disagrees with the structure
            },
        )
        qid = made.json()["id"]
        assert client.post(f"/api/questions/{qid}/publish").status_code == 422


class TestTheQueue:
    def test_another_instructor_sees_it(self, client, as_user):
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        queue = client.get("/api/review/questions").json()
        assert [i["question_id"] for i in queue] == [qid]
        assert queue[0]["author_name"] == "Test Instructor"
        assert queue[0]["accepted"] == ["CCOC(C)=O"]

    def test_the_author_does_not_see_their_own(self, client):
        """A second pair of eyes is the whole point."""
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        assert client.get("/api/review/questions").json() == []

    def test_a_published_question_is_not_in_the_queue(self, client, as_user):
        qid = _make(client, "private")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        assert client.get("/api/review/questions").json() == []

    def test_a_student_cannot_read_it(self, client, as_user):
        as_user("Sam", Role.student)
        assert client.get("/api/review/questions").status_code == 403

    def test_the_reviewer_is_shown_the_whole_validation_report(self, client, as_user):
        """The deterministic checks RDKit already ran, in full, so a reviewer is not
        re-deriving by hand what the machine already knows."""
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        report = client.get("/api/review/questions").json()[0]["validation_report"]
        assert report["ok"] is True
        assert report["errors"] == []
        # The computed figures the author sees in the editor, not just a pass/fail.
        assert report["computed"]["dbe"] == 1
        assert report["computed"]["accepted"][0]["formula"] == "C4H8O2"

    def test_the_reviewer_is_given_the_data_the_question_rests_on(self, client, as_user):
        """A reviewer is asked whether the question is answerable from the data given, and
        cannot open the question itself to find out: it is not published."""
        qid = _make(client, "public")
        up = client.post(
            f"/api/questions/{qid}/spectra",
            files={"file": ("ester_1h.jdx", b"##TITLE=ester\n##JCAMP-DX=4.24\n##END=\n")},
            data={"kind": "1H"},
        )
        assert up.status_code == 201, up.text
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        item = client.get("/api/review/questions").json()[0]
        assert [s["kind"] for s in item["spectra"]] == ["1H"]
        assert item["spectra"][0]["url"].endswith("/file")
        assert item["payload"] == {"formula": "C4H8O2"}


class TestDeciding:
    def test_approving_publishes_it(self, client, as_user):
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        out = client.post(f"/api/review/questions/{qid}", json={"approve": True})
        assert out.status_code == 200
        assert out.json()["status"] == "published"
        assert client.get("/api/review/questions").json() == []

    def test_an_approved_question_reaches_the_bank(self, client, as_user):
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        client.post(f"/api/review/questions/{qid}", json={"approve": True})
        as_user("Stranger")
        assert qid in {q["id"] for q in client.get("/api/questions").json()}

    def test_sending_it_back_makes_it_a_draft(self, client, as_user):
        """Draft is the only state its author can edit from."""
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        out = client.post(
            f"/api/review/questions/{qid}",
            json={"approve": False, "note": "The 1H count does not match the structure."},
        )
        assert out.json()["status"] == "draft"
        assert "1H count" in out.json()["message"]

    def test_the_author_cannot_approve_their_own(self, client):
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        out = client.post(f"/api/review/questions/{qid}", json={"approve": True})
        assert out.status_code == 403
        assert "second pair of eyes" in out.text

    def test_a_question_not_in_review_cannot_be_decided(self, client, as_user):
        qid = _make(client, "private")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        assert (
            client.post(f"/api/review/questions/{qid}", json={"approve": True}).status_code == 404
        )

    def test_deciding_twice_is_refused(self, client, as_user):
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Reviewer")
        assert (
            client.post(f"/api/review/questions/{qid}", json={"approve": True}).status_code == 200
        )
        assert (
            client.post(f"/api/review/questions/{qid}", json={"approve": True}).status_code == 404
        )

    def test_a_student_cannot_decide(self, client, as_user):
        qid = _make(client, "public")
        client.post(f"/api/questions/{qid}/publish")
        as_user("Sam", Role.student)
        assert (
            client.post(f"/api/review/questions/{qid}", json={"approve": True}).status_code == 403
        )


def test_the_round_trip(client, as_user):
    """Published public, sent back, fixed, republished, approved, and in the bank."""
    qid = _make(client, "public")
    assert client.post(f"/api/questions/{qid}/publish").json()["status"] == "in_review"

    as_user("Reviewer")
    client.post(f"/api/review/questions/{qid}", json={"approve": False, "note": "unclear"})

    as_user("Test Instructor")
    edited = client.put(
        f"/api/questions/{qid}",
        json={
            "title": "Unknown ester: C4H8O2",
            "prompt_md": "Formula **C4H8O2**. Four 13C environments, three 1H environments.",
            "visibility": "public",
            "payload": {"formula": "C4H8O2"},
            "answer_key": _key(),
        },
    )
    assert edited.status_code == 200
    assert client.post(f"/api/questions/{qid}/publish").json()["status"] == "in_review"

    as_user("Reviewer")
    client.post(f"/api/review/questions/{qid}", json={"approve": True})

    as_user("Stranger")
    assert qid in {q["id"] for q in client.get("/api/questions").json()}
