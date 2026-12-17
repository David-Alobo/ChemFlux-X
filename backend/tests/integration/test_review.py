"""The instructor's review queue.

Grading tells a student their structure "has been sent to your instructor for review" when
it passes every consistency check without being an accepted answer. These tests are about
keeping that promise: the attempt must reach the author, and the author's decision must
change what the next student gets.

The chemistry: ethyl acetate and methyl propanoate are both C4H8O2 with four distinct
carbon environments and three distinct proton environments. A key that accepts the first
and records those counts cannot tell them apart, which is exactly the case review exists
for.
"""

import pytest

from app.models import Role

ETHYL_ACETATE = "CCOC(C)=O"
METHYL_PROPANOATE = "CCC(=O)OC"
# Same formula, but one carbon environment short: fails a check, so it is wrong rather
# than a candidate alternative, and must never reach the queue.
DIOXANE = "C1COCCO1"

KEY = {
    "accepted": [ETHYL_ACETATE],
    "formula": "C4H8O2",
    "observed": {"c13_signals": 4, "h1_signals": 3},
    "allow_alternatives": True,
}


@pytest.fixture()
def question(client):
    """A published question whose key cannot distinguish the two esters.

    Shared with a course rather than publicly, because public publishing goes to peer
    review first and these tests are about attempts, not about that. Access does not
    depend on visibility either way; see app/visibility.py.
    """
    made = client.post(
        "/api/questions",
        json={
            "title": "Unknown ester: C4H8O2",
            "visibility": "course",
            "payload": {"formula": "C4H8O2"},
            "answer_key": KEY,
        },
    )
    assert made.status_code == 201, made.text
    qid = made.json()["id"]
    assert client.post(f"/api/questions/{qid}/publish").status_code == 200
    return qid


def _submit(client, qid: int, structure: str) -> dict:
    """Submit a structure and return the graded result."""
    r = client.post(f"/api/questions/{qid}/attempts", json={"structure": structure})
    assert r.status_code == 200, r.text
    return r.json()


class TestTheQueue:
    def test_a_flagged_attempt_reaches_the_author(self, client, as_user, question):
        """The promise made to the student. Before the queue existed, needs_review was
        written to the database and never read by anything."""
        as_user("Sam", Role.student)
        result = _submit(client, question, METHYL_PROPANOATE)
        assert result["needs_review"] is True

        as_user("Test Instructor")
        queue = client.get("/api/review").json()
        assert [i["attempt_id"] for i in queue] == [result["attempt_id"]]
        assert queue[0]["question_id"] == question

    def test_a_correct_answer_never_reaches_the_queue(self, client, as_user, question):
        as_user("Sam", Role.student)
        assert _submit(client, question, ETHYL_ACETATE)["needs_review"] is False
        as_user("Test Instructor")
        assert client.get("/api/review").json() == []

    def test_a_wrong_answer_never_reaches_the_queue(self, client, as_user, question):
        """Dioxane is C4H8O2 but has two carbon environments, not four. It fails a check,
        so it is simply wrong: the queue is for structures that pass everything."""
        as_user("Sam", Role.student)
        assert _submit(client, question, DIOXANE)["needs_review"] is False
        as_user("Test Instructor")
        assert client.get("/api/review").json() == []

    def test_another_authors_queue_is_not_visible(self, client, as_user, question):
        as_user("Sam", Role.student)
        _submit(client, question, METHYL_PROPANOATE)
        as_user("Someone Else")
        assert client.get("/api/review").json() == []


class TestAccepting:
    def test_accepting_adds_the_structure_as_a_new_version(self, client, as_user, question):
        """A new version, not an edit: attempts point at versions, so rewriting the
        published one would change what earlier attempts were marked against."""
        as_user("Sam", Role.student)
        attempt = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]

        as_user("Test Instructor")
        before = client.get(f"/api/questions/{question}/author").json()["version_no"]
        out = client.post(f"/api/review/{attempt}", json={"accept": True})
        assert out.status_code == 200, out.text
        assert out.json()["new_version_no"] == before + 1

        after = client.get(f"/api/questions/{question}/author").json()
        assert after["version_no"] == before + 1
        assert METHYL_PROPANOATE in after["answer_key"]["accepted"]
        assert ETHYL_ACETATE in after["answer_key"]["accepted"]

    def test_the_next_student_gets_full_marks(self, client, as_user, question):
        """The point of the whole exercise."""
        as_user("Sam", Role.student)
        attempt = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]
        as_user("Test Instructor")
        client.post(f"/api/review/{attempt}", json={"accept": True})

        as_user("Nia", Role.student)
        result = _submit(client, question, METHYL_PROPANOATE)
        assert result["correct"] is True
        assert result["score"] == 1.0
        assert result["needs_review"] is False

    def test_accepting_clears_it_from_the_queue(self, client, as_user, question):
        as_user("Sam", Role.student)
        attempt = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]
        as_user("Test Instructor")
        client.post(f"/api/review/{attempt}", json={"accept": True})
        assert client.get("/api/review").json() == []

    def test_a_second_student_with_the_same_idea_writes_no_second_version(
        self, client, as_user, question
    ):
        """Two students can propose the same alternative. The first acceptance settles it;
        the second must not add a version identical to the one before it."""
        as_user("Sam", Role.student)
        first = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]
        as_user("Nia", Role.student)
        second = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]

        as_user("Test Instructor")
        client.post(f"/api/review/{first}", json={"accept": True})
        after_first = client.get(f"/api/questions/{question}/author").json()["version_no"]

        out = client.post(f"/api/review/{second}", json={"accept": True}).json()
        assert out["new_version_no"] is None
        assert client.get(f"/api/questions/{question}/author").json()["version_no"] == after_first
        assert client.get("/api/review").json() == []


class TestRejecting:
    def test_rejecting_clears_the_flag_and_changes_nothing_else(self, client, as_user, question):
        as_user("Sam", Role.student)
        attempt = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]

        as_user("Test Instructor")
        before = client.get(f"/api/questions/{question}/author").json()["version_no"]
        out = client.post(f"/api/review/{attempt}", json={"accept": False})
        assert out.status_code == 200
        assert out.json()["accepted"] is False
        assert client.get("/api/review").json() == []
        assert client.get(f"/api/questions/{question}/author").json()["version_no"] == before

    def test_the_next_student_still_does_not_get_full_marks(self, client, as_user, question):
        as_user("Sam", Role.student)
        attempt = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]
        as_user("Test Instructor")
        client.post(f"/api/review/{attempt}", json={"accept": False})

        as_user("Nia", Role.student)
        assert _submit(client, question, METHYL_PROPANOATE)["correct"] is False


class TestPermissions:
    def test_only_the_author_may_decide(self, client, as_user, question):
        as_user("Sam", Role.student)
        attempt = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]
        as_user("Someone Else")
        assert client.post(f"/api/review/{attempt}", json={"accept": True}).status_code == 403

    def test_deciding_twice_is_refused(self, client, as_user, question):
        as_user("Sam", Role.student)
        attempt = _submit(client, question, METHYL_PROPANOATE)["attempt_id"]
        as_user("Test Instructor")
        assert client.post(f"/api/review/{attempt}", json={"accept": False}).status_code == 200
        assert client.post(f"/api/review/{attempt}", json={"accept": True}).status_code == 404

    def test_a_student_cannot_read_the_queue(self, client, as_user, question):
        as_user("Sam", Role.student)
        assert client.get("/api/review").status_code == 403

    def test_an_unknown_attempt_is_not_found(self, client):
        assert client.post("/api/review/99999", json={"accept": True}).status_code == 404


def test_the_student_is_told_the_truth(client, as_user, question):
    """The feedback promises review. That sentence is only honest because the queue now
    exists and the author can act on it; this test ties the two together so neither is
    removed without the other being reconsidered."""
    as_user("Sam", Role.student)
    result = _submit(client, question, METHYL_PROPANOATE)
    assert any("sent to your instructor" in f for f in result["feedback"])

    as_user("Test Instructor")
    assert len(client.get("/api/review").json()) == 1
