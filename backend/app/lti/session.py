"""The session a verified launch leaves behind.

A launch is a single POST from the platform; everything after it is the browser talking to
this API on its own. The bridge is a signed cookie holding the user id and the role that
launch carried. It is a JWT signed with settings.session_secret, so the API stays stateless
and a session cannot be edited by whoever holds it.

The cookie is NOT a bearer token for other sites: it is set SameSite=None because the app
runs inside the platform's iframe, which makes Secure mandatory, and a CSRF-sensitive
endpoint must not rely on the cookie alone once this app grows write endpoints beyond the
ones a launch already authorises.
"""

from datetime import UTC, datetime, timedelta

import jwt
from pydantic import BaseModel

from app.config import settings
from app.models import Role

ALGORITHM = "HS256"


class SessionClaims(BaseModel):
    """What this app remembers about a launch once the launch itself is over."""

    user_id: int
    role: Role
    platform_id: int | None = None
    context_id: str | None = None
    # The lti_resource_links row this launch came through, so an attempt submitted later
    # knows which gradebook column it belongs to. None when the launch carried no AGS
    # endpoint, which is every launch into an activity that does not accept grades.
    resource_link_id: int | None = None
    # Set only by a deep linking launch, and the reason this state lives in the cookie
    # rather than in a form field: the return URL comes from a launch the platform signed,
    # so nothing a later request says can redirect a signed response somewhere else.
    deep_link_return_url: str | None = None
    deep_link_data: str | None = None
    deep_link_deployment_id: str | None = None


def issue(claims: SessionClaims) -> str:
    """Sign a session cookie value.

    Args:
        claims: The user and role to remember.

    Returns:
        A compact JWT, valid for settings.session_max_age_s.
    """
    now = datetime.now(UTC)
    payload = claims.model_dump() | {
        "iat": now,
        "exp": now + timedelta(seconds=settings.session_max_age_s),
    }
    return jwt.encode(payload, settings.session_secret, algorithm=ALGORITHM)


def read(cookie: str | None) -> SessionClaims | None:
    """Read a session cookie, returning None for anything not currently valid.

    A bad cookie is not an error worth reporting: an expired session and a forged one look
    the same to the caller, which then falls back to "not signed in".

    Args:
        cookie: The raw cookie value, or None when the request carried none.

    Returns:
        The claims, or None if the cookie is absent, expired, altered or unreadable.
    """
    if not cookie:
        return None
    try:
        payload = jwt.decode(
            cookie,
            settings.session_secret,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat"]},
        )
        return SessionClaims.model_validate(payload)
    except Exception:
        return None
