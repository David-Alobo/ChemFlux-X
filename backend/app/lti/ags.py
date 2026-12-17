"""Posting a grade back to the platform (LTI Assignment and Grade Services 2.0).

This is the only place the tool talks to a platform rather than being talked to. The shape
of it:

  1. Sign a short-lived JWT with this tool's own key (app.lti.toolkey) asserting that we are
     the client the platform registered.
  2. Exchange it at the platform's token endpoint for an OAuth access token, under the
     client_credentials grant, asking only for the score scope.
  3. POST a Score to the line item the launch named.

The access token is cached until shortly before it expires, so a class submitting together
costs one token exchange rather than one each.

Nothing here is allowed to lose a student's work. Every failure raises AgsError, and the
caller records the attempt regardless; a grade that did not reach the gradebook is a problem
for the person running the course, not a reason to throw away the answer.
"""

import logging
import secrets
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit, urlunsplit

import httpx
import jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.lti.claims import SCORE_SCOPE
from app.lti.toolkey import ToolKeyError, key_id, private_key
from app.models import LtiPlatform, LtiResourceLink, LtiUserMap

log = logging.getLogger(__name__)

SCORE_CONTENT_TYPE = "application/vnd.ims.lis.v1.score+json"
ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"

# Token lifetime to ask for, and how long before expiry a cached one is dropped. The margin
# covers the round trip plus any clock difference between us and the platform.
ASSERTION_TTL_S = 300
EXPIRY_MARGIN_S = 60

# (platform id, scope) -> (expires at, access token). The scope is part of the key because a
# token is only good for what it was asked for; handing a score token to a line-item call
# would fail in a way that looks like a configuration problem. Process-local, like the JWKS
# cache: a token is cheap to get again and nothing breaks if two workers hold different ones.
_TOKENS: dict[tuple[int, str], tuple[float, str]] = {}


class AgsError(RuntimeError):
    """Raised when a score could not be reported. Never fatal to the attempt itself."""


def forget_tokens() -> None:
    """Drop every cached access token, so the next call fetches a fresh one."""
    _TOKENS.clear()


def _client_assertion(platform: LtiPlatform) -> str:
    """A JWT proving to the platform that we are the client it registered.

    The audience is the token endpoint rather than the platform's issuer. Both appear in
    the wild; Moodle checks the endpoint, and RFC 7523 names the token endpoint as the
    audience for a client assertion.

    Args:
        platform: The platform to authenticate to.

    Returns:
        A signed JWT.

    Raises:
        AgsError: When this tool has no usable key to sign with.
    """
    now = int(time.time())
    payload = {
        "iss": platform.client_id,
        "sub": platform.client_id,
        "aud": platform.auth_token_url,
        "iat": now,
        "exp": now + ASSERTION_TTL_S,
        # One use. A platform that tracks jti will refuse a replay of this assertion.
        "jti": secrets.token_urlsafe(16),
    }
    try:
        return jwt.encode(payload, private_key(), algorithm="RS256", headers={"kid": key_id()})
    except ToolKeyError as exc:
        raise AgsError(str(exc)) from exc


def access_token(platform: LtiPlatform, scope: str = SCORE_SCOPE) -> str:
    """An OAuth access token for this platform, from cache or freshly exchanged.

    Args:
        platform: The platform to get a token for.
        scope: The scope to request.

    Returns:
        The bearer token.

    Raises:
        AgsError: When the platform refused the assertion or could not be reached.
    """
    cached = _TOKENS.get((platform.id, scope))
    if cached and cached[0] > time.time():
        return cached[1]

    form = {
        "grant_type": "client_credentials",
        "client_assertion_type": ASSERTION_TYPE,
        "client_assertion": _client_assertion(platform),
        "scope": scope,
    }
    try:
        response = httpx.post(platform.auth_token_url, data=form, timeout=settings.ags_timeout_s)
    except httpx.HTTPError as exc:
        raise AgsError(f"Could not reach {platform.auth_token_url}: {exc}") from exc

    if response.status_code != 200:
        # The body carries the platform's reason, which is the only way to tell a key the
        # platform cannot fetch from a scope it will not grant.
        raise AgsError(
            f"{platform.auth_token_url} refused the client assertion "
            f"({response.status_code}): {response.text[:300]}"
        )

    body = response.json()
    token = body.get("access_token")
    if not token:
        raise AgsError(f"{platform.auth_token_url} returned no access_token: {body}")

    lifetime = int(body.get("expires_in", ASSERTION_TTL_S))
    _TOKENS[platform.id, scope] = (time.time() + max(lifetime - EXPIRY_MARGIN_S, 0), token)
    return token


def scores_url(lineitem_url: str) -> str:
    """The scores endpoint for a line item.

    `/scores` goes on the end of the path, before any query string: Moodle's line item URLs
    carry a `type_id` parameter, and appending to the whole URL would bury the path segment
    inside the query and 404.

    Args:
        lineitem_url: The line item URL from the launch.

    Returns:
        The URL a Score is posted to.
    """
    parts = urlsplit(lineitem_url)
    return urlunsplit(parts._replace(path=parts.path.rstrip("/") + "/scores"))


def lti_sub_for(session: Session, platform_id: int, user_id: int) -> str | None:
    """The platform's own id for a local user, which is what a Score must name.

    Args:
        session: Database session.
        platform_id: The platform the score is going to.
        user_id: The local user.

    Returns:
        The LTI subject, or None if this user never launched from that platform.
    """
    row = (
        session.query(LtiUserMap).filter_by(platform_id=platform_id, user_id=user_id).one_or_none()
    )
    return row.lti_sub if row else None


def post_score(
    session: Session,
    link: LtiResourceLink,
    platform: LtiPlatform,
    user_id: int,
    score: float,
    maximum: float = 1.0,
) -> None:
    """Report one score to the platform's gradebook.

    Args:
        session: Database session.
        link: The resource link the attempt was made through.
        platform: The platform that link belongs to.
        user_id: The local user who made the attempt.
        score: The score, on the same scale as `maximum`.
        maximum: The highest possible score.

    Raises:
        AgsError: When there is nothing to post to, nobody to post about, or the platform
            refused the score.
    """
    if not link.ags_lineitem_url:
        raise AgsError(
            "This launch carried no line item, so the activity has no gradebook column. "
            "Switch grades on for the activity in the platform and launch it again."
        )

    subject = lti_sub_for(session, platform.id, user_id)
    if subject is None:
        raise AgsError(f"User {user_id} has no LTI identity on platform {platform.id}.")

    payload = {
        "userId": subject,
        "scoreGiven": score,
        "scoreMaximum": maximum,
        "activityProgress": "Completed",
        "gradingProgress": "FullyGraded",
        "timestamp": datetime.now(UTC).isoformat(),
    }
    url = scores_url(link.ags_lineitem_url)

    def send() -> httpx.Response:
        """Post the score, with a header set built fresh for this attempt.

        Built rather than mutated, so the retry below shares nothing with the attempt
        before it.

        Returns:
            The platform's response.

        Raises:
            AgsError: When the platform could not be reached.
        """
        headers = {
            "Authorization": f"Bearer {access_token(platform)}",
            "Content-Type": SCORE_CONTENT_TYPE,
        }
        try:
            return httpx.post(url, json=payload, headers=headers, timeout=settings.ags_timeout_s)
        except httpx.HTTPError as exc:
            raise AgsError(f"Could not reach {url}: {exc}") from exc

    response = send()
    if response.status_code == 401:
        # The token may have been revoked early, or the platform rotated something. One
        # retry with a fresh token, then give up: a loop here would hammer the platform.
        forget_tokens()
        response = send()

    if response.status_code not in (200, 201, 202, 204):
        raise AgsError(f"{url} refused the score ({response.status_code}): {response.text[:300]}")

    log.info("Reported %.4f/%.1f for user %s to %s", score, maximum, subject, url)
