"""Building a deep linking response (app.lti.deeplink), and reading one back.

The platform half is not simulated here -- docs/lti-testing.md covers that against real
Moodle. What these tests pin down is the shape of what we sign and the claims we promise to
echo, because a response the platform cannot match is reported as "invalid" with nothing
more to go on.
"""

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import settings
from app.lti import claims
from app.lti.deeplink import DeepLinkError, content_item, response_jwt
from app.lti.toolkey import forget_key, private_key
from app.models import LtiPlatform

ISSUER = "https://moodle.example.org"
CLIENT_ID = "chemflux-client-1"


@pytest.fixture()
def tool_key(monkeypatch):
    """Give the tool a signing key for the duration of one test.

    Args:
        monkeypatch: pytest's patcher.

    Yields:
        The RSA private key the tool will sign with.
    """
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    monkeypatch.setattr(settings, "lti_private_key_file", None)
    monkeypatch.setattr(settings, "lti_private_key", pem)
    forget_key()
    yield key
    forget_key()


@pytest.fixture()
def platform():
    """A platform row, unsaved: nothing here touches the database."""
    return LtiPlatform(
        id=1,
        issuer=ISSUER,
        client_id=CLIENT_ID,
        auth_login_url=f"{ISSUER}/mod/lti/auth.php",
        auth_token_url=f"{ISSUER}/mod/lti/token.php",
        jwks_url=f"{ISSUER}/mod/lti/certs.php",
    )


def decode(token: str, key) -> dict:
    """Read a response the way the platform would.

    Args:
        token: The signed response.
        key: The tool's private key, whose public half verifies it.

    Returns:
        The verified claims.
    """
    return jwt.decode(
        token,
        key=key.public_key(),
        algorithms=["RS256"],
        audience=ISSUER,
        issuer=CLIENT_ID,
    )


class TestContentItem:
    def test_the_question_rides_as_a_custom_parameter(self):
        item = content_item(12, "Unknown A", "https://tool.example.org")
        assert item["type"] == "ltiResourceLink"
        assert item["url"] == "https://tool.example.org"
        assert item["title"] == "Unknown A"
        # A string, not an int: custom parameter values are strings in LTI, and a platform
        # that re-serialises them would otherwise change the type under us.
        assert item["custom"] == {"question_id": "12"}

    def test_it_asks_for_a_gradebook_column(self):
        # Without a lineItem the platform may create the activity with grades off, and then
        # no score can ever be passed back to it.
        item = content_item(12, "Unknown A", "https://tool.example.org")
        assert item["lineItem"]["scoreMaximum"] == 100
        assert item["lineItem"]["label"] == "Unknown A"


class TestResponse:
    def test_the_response_says_what_the_platform_looks_for(self, platform, tool_key):
        items = [content_item(12, "Unknown A", "https://tool.example.org")]
        token = response_jwt(platform, "deployment-1", items, data="opaque-123")
        payload = decode(token, tool_key)

        assert payload[claims.MESSAGE_TYPE] == claims.DEEP_LINKING_RESPONSE
        assert payload[claims.VERSION] == claims.SUPPORTED_VERSION
        assert payload[claims.DEPLOYMENT_ID] == "deployment-1"
        assert payload[claims.CONTENT_ITEMS] == items

    def test_the_issuer_and_audience_are_the_other_way_round_from_a_launch(
        self, platform, tool_key
    ):
        # On the way in the platform is the issuer and we are the audience. On the way back
        # out it is reversed, and a response that keeps the launch's direction is refused.
        payload = decode(response_jwt(platform, "deployment-1", []), tool_key)
        assert payload["iss"] == CLIENT_ID
        assert payload["aud"] == ISSUER

    def test_the_data_string_is_echoed_unchanged(self, platform, tool_key):
        payload = decode(response_jwt(platform, "d1", [], data="  spaces and $ymbols  "), tool_key)
        assert payload[claims.DEEP_LINKING_DATA] == "  spaces and $ymbols  "

    def test_no_data_claim_when_the_request_carried_none(self, platform, tool_key):
        # Sending it as null is not the same as leaving it out, and some platforms reject
        # a response whose data claim is present but does not match.
        payload = decode(response_jwt(platform, "d1", []), tool_key)
        assert claims.DEEP_LINKING_DATA not in payload

    def test_choosing_nothing_is_a_legal_response(self, platform, tool_key):
        # An instructor who backs out gets an empty list, which platforms treat as a cancel.
        payload = decode(response_jwt(platform, "d1", []), tool_key)
        assert payload[claims.CONTENT_ITEMS] == []

    def test_it_is_signed_with_the_tools_key_and_names_it(self, platform, tool_key):
        token = response_jwt(platform, "d1", [])
        assert jwt.get_unverified_header(token)["kid"]
        assert private_key().public_key().public_numbers() == tool_key.public_key().public_numbers()

    def test_without_a_key_it_says_so_rather_than_signing_nothing(self, platform, monkeypatch):
        monkeypatch.setattr(settings, "lti_private_key_file", None)
        monkeypatch.setattr(settings, "lti_private_key", None)
        forget_key()
        with pytest.raises(DeepLinkError, match="CHEMFLUX_LTI_PRIVATE_KEY_FILE"):
            response_jwt(platform, "d1", [])
        forget_key()


class TestQuestionIdFromCustom:
    @pytest.mark.parametrize(
        "custom",
        [
            None,
            {},
            {"question_id": ""},
            {"question_id": "nope"},
            {"question_id": "0"},
            {"question_id": "-3"},
            {"question_id": None},
            {"something_else": "12"},
        ],
    )
    def test_anything_unusable_means_the_question_list(self, custom):
        # An instructor can edit a custom parameter by hand in the activity settings, so
        # this has to survive whatever ends up there. Landing on the list is the safe
        # answer; raising would make a typo break the activity for a whole class.
        assert claims.question_id_from(custom) is None

    @pytest.mark.parametrize("raw", ["12", 12, " 12 "])
    def test_a_positive_integer_is_read_however_it_is_spelled(self, raw):
        assert claims.question_id_from({"question_id": raw}) == 12
