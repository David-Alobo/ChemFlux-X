"""Answering a Deep Linking request (LTI Deep Linking 2.0).

Deep linking is the other half of a launch, and it runs once, at setup time. An instructor
adding the activity in their VLE is sent here with an `LtiDeepLinkingRequest`; they pick a
question; the tool signs a JWT listing what they picked and the browser posts it back to the
platform. From then on, every ordinary launch of that activity carries the question id as a
custom parameter, so the student lands on the right question instead of a list.

Two things about this module are worth stating because they are easy to get wrong:

  * **The return URL is never taken from the request.** It arrives in the launch the
    platform signed, is kept in the session cookie this tool signs, and is read from there
    when the response is built. A URL in a form field would let anyone with a session
    redirect a signed response wherever they liked.
  * **The `data` string is echoed byte for byte.** The platform uses it to recognise its own
    request; changing or dropping it makes the response unmatchable, which Moodle reports as
    an invalid response with no further detail.
"""

import time
from datetime import UTC, datetime

import jwt

from app.lti import claims
from app.lti.toolkey import ToolKeyError, key_id, private_key
from app.models import LtiPlatform

# How long the platform has to accept the response. The browser posts it immediately, so
# this only has to cover the round trip and any clock difference.
RESPONSE_TTL_S = 300


class DeepLinkError(RuntimeError):
    """A deep linking response could not be built. The message is safe to show."""


def content_item(question_id: int, title: str, tool_url: str) -> dict:
    """One `ltiResourceLink` content item: the activity the platform should create.

    The question is carried as a custom parameter rather than in the URL. A platform stores
    custom parameters against the link and sends them on every launch of it; a query string
    on `url` is only as reliable as the platform's willingness to preserve it, and Moodle
    does not preserve one through its own activity settings form.

    Args:
        question_id: The question this activity should open.
        title: What the activity is called in the course. Shown to students.
        tool_url: Where a launch of it should land, normally this tool's base URL.

    Returns:
        A content item, ready to go in the content_items claim.
    """
    return {
        "type": "ltiResourceLink",
        "url": tool_url,
        "title": title,
        "custom": {claims.CUSTOM_QUESTION_ID: str(question_id)},
        # Ask for a gradebook column. Without this the platform may create the activity with
        # grades off, and then no score can ever be passed back to it (see app.lti.ags).
        "lineItem": {"scoreMaximum": 100, "label": title},
    }


def response_jwt(
    platform: LtiPlatform,
    deployment_id: str,
    items: list[dict],
    data: str | None = None,
) -> str:
    """Sign the JWT the browser posts back to the platform.

    Args:
        platform: The platform the deep linking request came from.
        deployment_id: The deployment the request named. The platform rejects a response
            that does not name the same one.
        items: Content items, from `content_item`. An empty list is legal and means the
            instructor chose nothing, which platforms treat as a cancel.
        data: The opaque string from the request's settings claim, echoed unchanged. Omitted
            from the response entirely when the request carried none.

    Returns:
        A compact JWT.

    Raises:
        DeepLinkError: When this tool has no key to sign with.
    """
    now = int(time.time())
    payload = {
        # The roles are swapped round from a launch: here the tool is the issuer and the
        # platform is the audience.
        "iss": platform.client_id,
        "aud": platform.issuer,
        "iat": now,
        "exp": now + RESPONSE_TTL_S,
        "nonce": datetime.now(UTC).isoformat() + str(now),
        claims.MESSAGE_TYPE: claims.DEEP_LINKING_RESPONSE,
        claims.VERSION: claims.SUPPORTED_VERSION,
        claims.DEPLOYMENT_ID: deployment_id,
        claims.CONTENT_ITEMS: items,
    }
    if data is not None:
        payload[claims.DEEP_LINKING_DATA] = data

    try:
        return jwt.encode(payload, private_key(), algorithm="RS256", headers={"kid": key_id()})
    except ToolKeyError as exc:
        raise DeepLinkError(
            "This tool has no signing key, so it cannot answer a deep linking request. "
            "Set CHEMFLUX_LTI_PRIVATE_KEY_FILE and restart."
        ) from exc
