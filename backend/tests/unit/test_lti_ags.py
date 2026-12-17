"""Reporting a grade to a platform (app.lti.ags), against a platform these tests invent.

The same caveat as test_lti_launch.py applies and is the reason docs/lti-testing.md exists:
a platform written here agrees with our reading of the specification by construction. What
these tests are good for is the parts that are ours either way — the shape of what we send,
what we do when the platform says no, and the promise that none of it can lose an attempt.
"""

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import settings
from app.lti.ags import (
    AgsError,
    _client_assertion,
    access_token,
    forget_tokens,
    post_score,
    scores_url,
)
from app.lti.claims import SCORE_SCOPE
from app.lti.toolkey import forget_key, public_jwks
from app.models import LtiPlatform, LtiResourceLink, LtiUserMap

TOKEN_URL = "https://moodle.example.org/mod/lti/token.php"
LINEITEM = "https://moodle.example.org/mod/lti/services.php/2/lineitems/7/lineitem?type_id=3"


@pytest.fixture()
def tool_key(monkeypatch):
    """Give this tool a real signing key for the duration of a test."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    monkeypatch.setattr(settings, "lti_private_key_file", None)
    monkeypatch.setattr(settings, "lti_private_key", pem)
    forget_key()
    forget_tokens()
    yield key
    forget_key()
    forget_tokens()


@pytest.fixture()
def platform():
    """A platform row, not persisted: nothing under test reads it back from the database."""
    row = LtiPlatform(
        issuer="https://moodle.example.org",
        client_id="client-123",
        auth_login_url="https://moodle.example.org/mod/lti/auth.php",
        auth_token_url=TOKEN_URL,
        jwks_url="https://moodle.example.org/mod/lti/certs.php",
    )
    row.id = 1
    return row


class FakeHttp:
    """Stands in for httpx.post: answers from a queue and records what was sent.

    Replies are consumed in order, so a test states the conversation it expects and fails
    loudly on an unplanned request rather than quietly returning a default.
    """

    def __init__(self, *replies: httpx.Response):
        """Queue the replies this platform will give.

        Args:
            replies: Responses, in the order they will be returned.
        """
        self.replies = list(replies)
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, **kwargs):
        """Record one request and answer it.

        Args:
            url: The URL posted to.
            kwargs: Everything else httpx.post was given.

        Returns:
            The next queued response.

        Raises:
            AssertionError: When more requests are made than the test planned for.
        """
        # Copy the dicts: production code is free to reuse or mutate what it passed, and
        # a recorder holding live references would report the last state, not what was
        # actually sent at the time.
        self.calls.append(
            (url, {k: dict(v) if isinstance(v, dict) else v for k, v in kwargs.items()})
        )
        assert self.replies, f"unexpected request number {len(self.calls)} to {url}"
        return self.replies.pop(0)


def reply(status: int, body: dict | str = "") -> httpx.Response:
    """A canned httpx response.

    Args:
        status: The status code.
        body: A dict to send as JSON, or text.

    Returns:
        The response.
    """
    if isinstance(body, dict):
        return httpx.Response(status, json=body, request=httpx.Request("POST", TOKEN_URL))
    return httpx.Response(status, text=body, request=httpx.Request("POST", TOKEN_URL))


class TestScoresUrl:
    def test_the_segment_goes_on_the_path_not_the_query(self):
        # Moodle's line item URLs carry ?type_id=. Appending to the whole string would put
        # /scores inside the query value and the post would 404.
        assert scores_url(LINEITEM) == (
            "https://moodle.example.org/mod/lti/services.php/2/lineitems/7/lineitem"
            "/scores?type_id=3"
        )

    def test_a_plain_url_just_gains_the_segment(self):
        assert scores_url("https://x.test/lineitem") == "https://x.test/lineitem/scores"

    def test_a_trailing_slash_does_not_double_up(self):
        assert scores_url("https://x.test/lineitem/") == "https://x.test/lineitem/scores"


class TestClientAssertion:
    def test_the_platform_can_verify_it_with_our_published_key(self, tool_key, platform):
        # The round trip that matters: we sign, they fetch /api/lti/jwks, they check.
        assertion = _client_assertion(platform)
        published = jwt.PyJWK.from_dict(public_jwks()["keys"][0])
        claims = jwt.decode(assertion, published, algorithms=["RS256"], audience=TOKEN_URL)
        assert claims["iss"] == "client-123"
        assert claims["sub"] == "client-123"
        assert claims["exp"] > claims["iat"]

    def test_it_names_the_key_so_the_platform_can_pick_one(self, tool_key, platform):
        header = jwt.get_unverified_header(_client_assertion(platform))
        assert header["kid"] == public_jwks()["keys"][0]["kid"]
        assert header["alg"] == "RS256"

    def test_each_one_is_single_use(self, tool_key, platform):
        first = jwt.decode(_client_assertion(platform), options={"verify_signature": False})
        second = jwt.decode(_client_assertion(platform), options={"verify_signature": False})
        assert first["jti"] != second["jti"]

    def test_without_a_key_it_is_an_ags_error_not_a_crash(self, platform, monkeypatch):
        monkeypatch.setattr(settings, "lti_private_key_file", None)
        monkeypatch.setattr(settings, "lti_private_key", None)
        forget_key()
        with pytest.raises(AgsError, match="CHEMFLUX_LTI_PRIVATE_KEY"):
            _client_assertion(platform)
        forget_key()


class TestAccessToken:
    def test_it_asks_for_the_score_scope_with_a_signed_assertion(
        self, tool_key, platform, monkeypatch
    ):
        http = FakeHttp(reply(200, {"access_token": "tok", "expires_in": 3600}))
        monkeypatch.setattr(httpx, "post", http)

        assert access_token(platform) == "tok"
        url, kwargs = http.calls[0]
        assert url == TOKEN_URL
        form = kwargs["data"]
        assert form["grant_type"] == "client_credentials"
        assert form["scope"] == SCORE_SCOPE
        assert form["client_assertion_type"].endswith("jwt-bearer")
        assert jwt.get_unverified_header(form["client_assertion"])["alg"] == "RS256"

    def test_a_second_call_reuses_the_token(self, tool_key, platform, monkeypatch):
        http = FakeHttp(reply(200, {"access_token": "tok", "expires_in": 3600}))
        monkeypatch.setattr(httpx, "post", http)

        access_token(platform)
        access_token(platform)
        # A class submitting together should cost one exchange, not one each.
        assert len(http.calls) == 1

    def test_a_token_about_to_expire_is_not_reused(self, tool_key, platform, monkeypatch):
        http = FakeHttp(
            reply(200, {"access_token": "first", "expires_in": 30}),
            reply(200, {"access_token": "second", "expires_in": 3600}),
        )
        monkeypatch.setattr(httpx, "post", http)

        # 30s is inside the expiry margin, so it is treated as already gone.
        assert access_token(platform) == "first"
        assert access_token(platform) == "second"

    def test_a_refusal_carries_the_platform_s_reason(self, tool_key, platform, monkeypatch):
        http = FakeHttp(reply(400, "unauthorized_client: no keyset at the tool"))
        monkeypatch.setattr(httpx, "post", http)

        # The body is the only way to tell "cannot fetch our key" from "scope refused".
        with pytest.raises(AgsError, match="no keyset at the tool"):
            access_token(platform)

    def test_an_unreachable_platform_is_an_ags_error(self, tool_key, platform, monkeypatch):
        def boom(url, **kwargs):
            raise httpx.ConnectError("no route to host")

        monkeypatch.setattr(httpx, "post", boom)
        with pytest.raises(AgsError, match="Could not reach"):
            access_token(platform)

    def test_a_200_with_no_token_in_it_is_still_an_error(self, tool_key, platform, monkeypatch):
        http = FakeHttp(reply(200, {"token_type": "Bearer"}))
        monkeypatch.setattr(httpx, "post", http)
        with pytest.raises(AgsError, match="no access_token"):
            access_token(platform)


class TestPostScore:
    @pytest.fixture()
    def link(self):
        row = LtiResourceLink(deployment_id=1, resource_link_id="rl-1")
        row.id = 5
        row.ags_lineitem_url = LINEITEM
        return row

    @pytest.fixture()
    def mapped(self, db):
        """A user known to the platform, as a launch would have left them."""
        from app.db import SessionLocal
        from app.models import User

        with SessionLocal() as s:
            user = User(email="sam@example.org", display_name="Sam")
            s.add(user)
            s.commit()
            s.add(LtiUserMap(platform_id=1, lti_sub="sub-9", user_id=user.id))
            s.commit()
            return user.id

    def test_it_sends_the_score_the_specification_asks_for(
        self, tool_key, platform, link, mapped, monkeypatch, db_session
    ):
        http = FakeHttp(
            reply(200, {"access_token": "tok", "expires_in": 3600}),
            reply(200, {}),
        )
        monkeypatch.setattr(httpx, "post", http)

        post_score(db_session, link, platform, mapped, 0.75)

        url, kwargs = http.calls[1]
        assert url.startswith(
            "https://moodle.example.org/mod/lti/services.php/2/lineitems/7/lineitem/scores"
        )
        assert kwargs["headers"]["Authorization"] == "Bearer tok"
        assert kwargs["headers"]["Content-Type"] == "application/vnd.ims.lis.v1.score+json"
        body = kwargs["json"]
        assert body["userId"] == "sub-9"
        assert body["scoreGiven"] == 0.75
        assert body["scoreMaximum"] == 1.0
        assert body["activityProgress"] == "Completed"
        assert body["gradingProgress"] == "FullyGraded"
        assert body["timestamp"].endswith("+00:00")

    def test_a_link_with_no_line_item_says_what_to_switch_on(
        self, tool_key, platform, link, mapped, db_session
    ):
        link.ags_lineitem_url = None
        with pytest.raises(AgsError, match="Switch grades on"):
            post_score(db_session, link, platform, mapped, 1.0)

    def test_a_user_the_platform_never_sent_us(self, tool_key, platform, link, db_session):
        with pytest.raises(AgsError, match="no LTI identity"):
            post_score(db_session, link, platform, 9999, 1.0)

    def test_an_expired_token_is_retried_once_with_a_fresh_one(
        self, tool_key, platform, link, mapped, monkeypatch, db_session
    ):
        http = FakeHttp(
            reply(200, {"access_token": "stale", "expires_in": 3600}),
            reply(401, "token expired"),
            reply(200, {"access_token": "fresh", "expires_in": 3600}),
            reply(200, {}),
        )
        monkeypatch.setattr(httpx, "post", http)

        post_score(db_session, link, platform, mapped, 1.0)

        assert http.calls[1][1]["headers"]["Authorization"] == "Bearer stale"
        assert http.calls[3][1]["headers"]["Authorization"] == "Bearer fresh"

    def test_a_second_401_gives_up_rather_than_looping(
        self, tool_key, platform, link, mapped, monkeypatch, db_session
    ):
        http = FakeHttp(
            reply(200, {"access_token": "a", "expires_in": 3600}),
            reply(401, "nope"),
            reply(200, {"access_token": "b", "expires_in": 3600}),
            reply(401, "still nope"),
        )
        monkeypatch.setattr(httpx, "post", http)

        with pytest.raises(AgsError, match="refused the score"):
            post_score(db_session, link, platform, mapped, 1.0)
        assert len(http.calls) == 4

    @pytest.mark.parametrize("code", [200, 201, 202, 204])
    def test_every_success_code_a_platform_may_use(
        self, tool_key, platform, link, mapped, monkeypatch, db_session, code
    ):
        http = FakeHttp(reply(200, {"access_token": "t", "expires_in": 3600}), reply(code, {}))
        monkeypatch.setattr(httpx, "post", http)
        post_score(db_session, link, platform, mapped, 1.0)


class TestTokenScopes:
    def test_a_token_is_not_reused_across_scopes(self, platform, tool_key, monkeypatch):
        # Each scope gets its own exchange. Sharing one would send a score token to a
        # line-item call, where the platform's refusal looks like a misconfiguration.
        calls = FakeHttp(
            reply(200, {"access_token": "for-score", "expires_in": 3600}),
            reply(200, {"access_token": "for-lineitem", "expires_in": 3600}),
        )
        monkeypatch.setattr(httpx, "post", calls)
        lineitem = "https://purl.imsglobal.org/spec/lti-ags/scope/lineitem"

        assert access_token(platform) == "for-score"
        assert access_token(platform, lineitem) == "for-lineitem"
        # And each is cached under its own scope, so neither is fetched twice.
        assert access_token(platform) == "for-score"
        assert access_token(platform, lineitem) == "for-lineitem"
        assert len(calls.calls) == 2
        assert [kw["data"]["scope"] for _, kw in calls.calls] == [SCORE_SCOPE, lineitem]
