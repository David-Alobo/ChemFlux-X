"""Who can see and change what. Uses dependency overrides to act as different users."""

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
