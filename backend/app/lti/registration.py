"""Registering a platform, so a launch from it is one this tool recognises.

app.lti.launch refuses any launch whose issuer and client_id are not a registered platform,
and whose deployment id is not one of that platform's deployments. This module is how those
rows get written. The work lives here rather than in the command so it can be tested without
a subprocess; app/register_platform.py is the command-line wrapper.

Every function is idempotent: registering the same platform twice updates its URLs and adds
no duplicate. Re-running a registration after a VLE moves is the intended way to fix it.
"""

from dataclasses import dataclass
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.models import LtiDeployment, LtiPlatform

# Where a stock Moodle publishes each endpoint, relative to its site URL. Moodle is the only
# platform this has been exercised against; for anything else, pass the three URLs yourself.
MOODLE_PATHS = {
    "auth_login_url": "/mod/lti/auth.php",
    "auth_token_url": "/mod/lti/token.php",
    "jwks_url": "/mod/lti/certs.php",
}


class RegistrationError(ValueError):
    """A registration was refused: a URL was malformed, or a required one was missing."""


@dataclass(frozen=True)
class Registration:
    """What was written, so a command can report it without re-reading the database."""

    platform_id: int
    issuer: str
    client_id: str
    deployment_ids: list[str]
    created: bool
    auth_login_url: str
    auth_token_url: str
    jwks_url: str


def moodle_urls(issuer: str) -> dict[str, str]:
    """The three endpoint URLs a stock Moodle serves, derived from its site URL.

    Args:
        issuer: The Moodle site URL, which is also its LTI issuer.

    Returns:
        auth_login_url, auth_token_url and jwks_url.
    """
    base = issuer.rstrip("/")
    return {name: f"{base}{path}" for name, path in MOODLE_PATHS.items()}


def _check_url(name: str, value: str) -> str:
    """Reject a URL that would only fail later, at launch time.

    Args:
        name: The field being checked, for the message.
        value: The URL.

    Returns:
        The URL, stripped.

    Raises:
        RegistrationError: It is empty, or not an absolute http(s) URL.
    """
    url = (value or "").strip()
    if not url:
        raise RegistrationError(f"{name} is required.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise RegistrationError(f"{name} must be an absolute http(s) URL, not {url!r}.")
    return url


def register_platform(
    session: Session,
    issuer: str,
    client_id: str,
    deployment_ids: list[str],
    auth_login_url: str | None = None,
    auth_token_url: str | None = None,
    jwks_url: str | None = None,
) -> Registration:
    """Create or update a platform registration and its deployments.

    Args:
        session: Database session. Committed by this function.
        issuer: The platform's issuer, exactly as it appears in a launch token's `iss`.
        client_id: The client id the platform assigned this tool.
        deployment_ids: The deployment ids to accept launches from. May be empty, but then
            no launch will be accepted until one is added.
        auth_login_url: The platform's OIDC authentication endpoint. Derived from the
            issuer on the Moodle pattern when omitted.
        auth_token_url: The platform's token endpoint, same default.
        jwks_url: Where the platform publishes its signing keys, same default.

    Returns:
        What was written, including whether the platform was new.

    Raises:
        RegistrationError: The issuer or client id is empty, or a URL is unusable.
    """
    issuer = _check_url("issuer", issuer).rstrip("/")
    if not (client_id := (client_id or "").strip()):
        raise RegistrationError("client_id is required; the platform assigns it.")

    defaults = moodle_urls(issuer)
    urls = {
        "auth_login_url": _check_url(
            "auth_login_url", auth_login_url or defaults["auth_login_url"]
        ),
        "auth_token_url": _check_url(
            "auth_token_url", auth_token_url or defaults["auth_token_url"]
        ),
        "jwks_url": _check_url("jwks_url", jwks_url or defaults["jwks_url"]),
    }

    platform = (
        session.query(LtiPlatform).filter_by(issuer=issuer, client_id=client_id).one_or_none()
    )
    created = platform is None
    if platform is None:
        platform = LtiPlatform(issuer=issuer, client_id=client_id, **urls)
        session.add(platform)
    else:
        for name, value in urls.items():
            setattr(platform, name, value)
    session.flush()

    # Deduplicate first: the check below reads the database, so two of the same id in one
    # call would both pass it, the first add still being pending.
    wanted = dict.fromkeys(d.strip() for d in deployment_ids if d.strip())
    for deployment_id in wanted:
        existing = (
            session.query(LtiDeployment)
            .filter_by(platform_id=platform.id, deployment_id=deployment_id)
            .one_or_none()
        )
        if existing is None:
            session.add(LtiDeployment(platform_id=platform.id, deployment_id=deployment_id))
    session.commit()

    return Registration(
        platform_id=platform.id,
        issuer=platform.issuer,
        client_id=platform.client_id,
        deployment_ids=sorted(d.deployment_id for d in _deployments(session, platform.id)),
        created=created,
        **urls,
    )


def _deployments(session: Session, platform_id: int) -> list[LtiDeployment]:
    """Every deployment registered for a platform.

    Args:
        session: Database session.
        platform_id: The platform.

    Returns:
        The deployment rows.
    """
    return session.query(LtiDeployment).filter_by(platform_id=platform_id).all()


def list_registrations(session: Session) -> list[Registration]:
    """Every registered platform, for a command that prints them.

    Args:
        session: Database session.

    Returns:
        One entry per platform, deployments included, ordered by issuer then client id.
    """
    platforms = session.query(LtiPlatform).order_by(LtiPlatform.issuer, LtiPlatform.client_id).all()
    return [
        Registration(
            platform_id=p.id,
            issuer=p.issuer,
            client_id=p.client_id,
            deployment_ids=sorted(d.deployment_id for d in _deployments(session, p.id)),
            created=False,
            auth_login_url=p.auth_login_url,
            auth_token_url=p.auth_token_url,
            jwks_url=p.jwks_url,
        )
        for p in platforms
    ]


def remove_platform(session: Session, issuer: str, client_id: str) -> bool:
    """Delete a registration and its deployments.

    Args:
        session: Database session. Committed by this function.
        issuer: The platform's issuer.
        client_id: The client id.

    Returns:
        True if something was deleted, False if there was nothing to delete.
    """
    platform = (
        session.query(LtiPlatform)
        .filter_by(issuer=(issuer or "").strip().rstrip("/"), client_id=(client_id or "").strip())
        .one_or_none()
    )
    if platform is None:
        return False
    for deployment in _deployments(session, platform.id):
        session.delete(deployment)
    session.delete(platform)
    session.commit()
    return True
