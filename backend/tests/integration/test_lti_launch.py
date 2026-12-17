"""The LTI 1.3 launch, end to end, against a platform whose keys this test owns.

A real launch is a signed assertion from Moodle. Here the test plays the platform: it
generates an RSA key, serves it as a JWKS, and mints id_tokens with it. That lets every
check in app.lti.launch be exercised by breaking exactly one thing at a time.
"""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.config import settings
from app.db import SessionLocal
from app.lti import claims as c
from app.lti import keys
from app.main import app
from app.models import Course, Enrolment, LtiDeployment, LtiPlatform, LtiUserMap, Role, User

ISSUER = "https://moodle.example.org"
CLIENT_ID = "chemflux-client-1"
DEPLOYMENT = "deployment-1"
KID = "test-key-1"
LEARNER = "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"
INSTRUCTOR = "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"


@pytest.fixture(scope="module")
def platform_key():
    """One RSA key for the whole module: generating them is slow."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture()
def jwks(platform_key, monkeypatch):
    """Serve the test's public key where app.lti.keys would fetch the platform's."""
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(platform_key.public_key()))
    public |= {"kid": KID, "use": "sig", "alg": "RS256"}
    document = {"keys": [public]}

    keys.forget_keys()
    monkeypatch.setattr(keys, "_fetch", lambda url: jwt.PyJWKSet.from_dict(document))
    yield document
    keys.forget_keys()


@pytest.fixture()
def registered(db):
    """A platform and one deployment, as an administrator would have registered them."""
    with SessionLocal() as s:
        platform = LtiPlatform(
            issuer=ISSUER,
            client_id=CLIENT_ID,
            auth_login_url=f"{ISSUER}/mod/lti/auth.php",
            auth_token_url=f"{ISSUER}/mod/lti/token.php",
            jwks_url=f"{ISSUER}/mod/lti/certs.php",
        )
        s.add(platform)
        s.flush()
        s.add(LtiDeployment(platform_id=platform.id, deployment_id=DEPLOYMENT))
        s.commit()
        return platform.id


@pytest.fixture()
def browser(registered, jwks):
    """A client on https, so the Secure session cookie is actually kept."""
    with TestClient(app, base_url="https://tool.example.org") as client:
        yield client


def start_login(client) -> tuple[str, str]:
    """Do the OIDC login hop and read back the state and nonce the tool generated.

    Args:
        client: The test client.

    Returns:
        The state and nonce to use in the launch.
    """
    response = client.post(
        "/api/lti/login",
        data={
            "iss": ISSUER,
            "client_id": CLIENT_ID,
            "login_hint": "user-42",
            "target_link_uri": "https://tool.example.org/",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302, response.text
    query = parse_qs(urlparse(response.headers["location"]).query)
    return query["state"][0], query["nonce"][0]


def make_token(platform_key, nonce: str, **overrides) -> str:
    """Mint an id_token the way the platform would, with room to break one thing.

    Args:
        platform_key: The RSA private key the fake platform signs with.
        nonce: The nonce the login issued.
        **overrides: Claims to replace. A value of None removes the claim entirely.

    Returns:
        The compact JWT.
    """
    now = datetime.now(UTC)
    payload = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "moodle-user-42",
        "exp": now + timedelta(minutes=5),
        "iat": now,
        "nonce": nonce,
        "name": "Ada Lovelace",
        "email": "ada@example.org",
        c.MESSAGE_TYPE: c.RESOURCE_LINK_REQUEST,
        c.VERSION: c.SUPPORTED_VERSION,
        c.DEPLOYMENT_ID: DEPLOYMENT,
        c.TARGET_LINK_URI: "https://tool.example.org/",
        c.ROLES: [INSTRUCTOR],
        c.CONTEXT: {"id": "course-101", "title": "Organic Spectroscopy"},
        c.RESOURCE_LINK: {"id": "link-1"},
    }
    for claim, value in overrides.items():
        key = getattr(c, claim.upper(), claim)
        if value is None:
            payload.pop(key, None)
        else:
            payload[key] = value
    return jwt.encode(payload, platform_key, algorithm="RS256", headers={"kid": KID})


def do_launch(client, platform_key, **overrides):
    """Run a whole login-then-launch, optionally breaking one claim.

    Args:
        client: The test client.
        platform_key: The platform's signing key.
        **overrides: Passed to make_token. `state` replaces the posted state instead.

    Returns:
        The launch response.
    """
    state, nonce = start_login(client)
    posted_state = overrides.pop("state", state)
    token = make_token(platform_key, overrides.pop("nonce", nonce), **overrides)
    return client.post(
        "/api/lti/launch",
        data={"id_token": token, "state": posted_state},
        follow_redirects=False,
    )


# --- the happy path ------------------------------------------------------------------------


def test_a_launch_signs_the_user_in(browser, platform_key):
    response = do_launch(browser, platform_key)
    assert response.status_code == 303, response.text
    assert response.headers["location"] == "https://tool.example.org/"
    assert settings.session_cookie in response.cookies


def test_the_launch_creates_the_user_the_mapping_and_the_enrolment(browser, platform_key):
    assert do_launch(browser, platform_key).status_code == 303
    with SessionLocal() as s:
        mapping = s.query(LtiUserMap).filter_by(lti_sub="moodle-user-42").one()
        user = s.get(User, mapping.user_id)
        assert user.display_name == "Ada Lovelace"
        assert user.email == "ada@example.org"
        course = s.query(Course).filter_by(lti_context_id="course-101").one()
        assert course.title == "Organic Spectroscopy"
        enrolment = s.get(Enrolment, {"course_id": course.id, "user_id": user.id})
        assert enrolment.role == Role.instructor


def test_launching_twice_reuses_the_same_user(browser, platform_key):
    assert do_launch(browser, platform_key).status_code == 303
    assert do_launch(browser, platform_key).status_code == 303
    with SessionLocal() as s:
        assert s.query(LtiUserMap).filter_by(lti_sub="moodle-user-42").count() == 1
        assert s.query(User).filter_by(display_name="Ada Lovelace").count() == 1


def test_a_renamed_user_is_renamed_here_too(browser, platform_key):
    assert do_launch(browser, platform_key).status_code == 303
    assert do_launch(browser, platform_key, name="Ada King").status_code == 303
    with SessionLocal() as s:
        mapping = s.query(LtiUserMap).filter_by(lti_sub="moodle-user-42").one()
        assert s.get(User, mapping.user_id).display_name == "Ada King"


def test_the_session_then_carries_the_launch_role(browser, platform_key):
    do_launch(browser, platform_key, **{"roles": [LEARNER]})
    # A learner may solve, so the question list is fine...
    assert browser.get("/api/questions").status_code == 200
    # ...but the authoring side is not theirs to see.
    assert browser.post("/api/questions", json={}).status_code in (403, 422)


# --- replay and state ------------------------------------------------------------------------


def test_the_same_state_cannot_be_launched_twice(browser, platform_key):
    state, nonce = start_login(browser)
    token = make_token(platform_key, nonce)
    first = browser.post(
        "/api/lti/launch", data={"id_token": token, "state": state}, follow_redirects=False
    )
    assert first.status_code == 303
    second = browser.post(
        "/api/lti/launch", data={"id_token": token, "state": state}, follow_redirects=False
    )
    assert second.status_code == 400
    assert "already been used" in second.json()["detail"]


def test_an_unknown_state_is_refused(browser, platform_key):
    response = do_launch(browser, platform_key, state="a-state-nobody-issued")
    assert response.status_code == 400


def test_a_token_answering_a_different_login_is_refused(browser, platform_key):
    """The nonce is what ties a token to the login it answers."""
    response = do_launch(browser, platform_key, nonce="a-nonce-from-somewhere-else")
    assert response.status_code == 400
    assert "does not answer the login" in response.json()["detail"]


# --- the token's own claims ------------------------------------------------------------------


def test_an_expired_token_is_refused(browser, platform_key):
    past = datetime.now(UTC) - timedelta(hours=1)
    response = do_launch(browser, platform_key, exp=past, iat=past - timedelta(minutes=5))
    assert response.status_code == 400


def test_a_token_for_another_tool_is_refused(browser, platform_key):
    response = do_launch(browser, platform_key, aud="some-other-tool")
    assert response.status_code == 400


def test_a_token_from_an_unregistered_issuer_is_refused(browser, platform_key):
    response = do_launch(browser, platform_key, iss="https://evil.example.org")
    assert response.status_code == 400
    assert "No platform is registered" in response.json()["detail"]


def test_an_unregistered_deployment_is_refused(browser, platform_key):
    response = do_launch(browser, platform_key, deployment_id="deployment-nobody-added")
    assert response.status_code == 400
    assert "not registered for this platform" in response.json()["detail"]


def test_the_wrong_message_type_is_refused(browser, platform_key):
    response = do_launch(browser, platform_key, message_type="LtiDeepLinkingRequest")
    assert response.status_code == 400


def test_an_older_lti_version_is_refused(browser, platform_key):
    response = do_launch(browser, platform_key, version="1.2.0")
    assert response.status_code == 400


@pytest.mark.parametrize("claim", ["sub", "nonce", "exp", "iat"])
def test_a_token_missing_a_required_claim_is_refused(browser, platform_key, claim):
    response = do_launch(browser, platform_key, **{claim: None})
    assert response.status_code == 400


def test_a_token_signed_by_someone_else_is_refused(browser):
    """The signature is the only thing making any of the rest of it true."""
    impostor = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    response = do_launch(browser, impostor)
    assert response.status_code == 400
    assert "did not verify" in response.json()["detail"]


def test_an_unsigned_token_is_refused(browser, platform_key):
    state, nonce = start_login(browser)
    payload = jwt.decode(make_token(platform_key, nonce), options={"verify_signature": False})
    unsigned = jwt.encode(payload, key="", algorithm="none")
    response = browser.post(
        "/api/lti/launch", data={"id_token": unsigned, "state": state}, follow_redirects=False
    )
    assert response.status_code == 400


# --- the login hop itself ---------------------------------------------------------------------


def test_the_login_redirects_to_the_platform_with_a_state_and_nonce(browser):
    response = browser.post(
        "/api/lti/login",
        data={"iss": ISSUER, "client_id": CLIENT_ID, "login_hint": "user-42"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    query = parse_qs(location.query)
    assert location.netloc == "moodle.example.org"
    assert query["response_type"] == ["id_token"]
    assert query["response_mode"] == ["form_post"]
    assert query["client_id"] == [CLIENT_ID]
    assert query["state"] and query["nonce"]
    assert query["redirect_uri"][0].endswith("/api/lti/launch")


def test_the_login_also_accepts_a_get(browser):
    response = browser.get(
        "/api/lti/login", params={"iss": ISSUER, "client_id": CLIENT_ID}, follow_redirects=False
    )
    assert response.status_code == 302


def test_every_login_gets_its_own_state_and_nonce(browser):
    first, second = start_login(browser), start_login(browser)
    assert first[0] != second[0]
    assert first[1] != second[1]


def test_a_login_from_an_unknown_issuer_is_refused(browser):
    response = browser.post(
        "/api/lti/login", data={"iss": "https://nowhere.example.org"}, follow_redirects=False
    )
    assert response.status_code == 400


def test_a_login_with_no_issuer_is_refused(browser):
    response = browser.post("/api/lti/login", data={}, follow_redirects=False)
    assert response.status_code == 400
