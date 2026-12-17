"""Verifying an LTI 1.3 resource-link launch.

Everything a launch asserts arrives inside one JWT the platform signed, so this module is
where the app decides what to believe. The order below is deliberate: signature before
claims, claims before any database write, so a forged token never reaches the mapping step.

What is checked, and why each one matters:

  signature   against the platform's published key, RS256 family only. Without this anyone
              who knows a client_id can mint an instructor.
  aud         must be this tool's client_id, so a token minted for a different tool on the
              same platform cannot be presented here.
  iss         must be the platform the login started with. Checked by looking the platform
              up by (issuer, client_id), never by trusting the token's own iss alone.
  exp / iat   with a small skew allowance, so a token cannot be kept and used later.
  nonce       must match the login this launch answers, and that login is then consumed,
              which is what stops the same token being replayed.
  deployment  must be a deployment registered for the platform; a launch from an unknown
              deployment of a known platform is refused rather than silently accepted.
  message     must be version 1.3.0, and either an LtiResourceLinkRequest (someone opening
              the activity) or an LtiDeepLinkingRequest (an instructor choosing what the
              activity should point at). Anything else is refused.
"""

import jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.lti import claims
from app.lti.keys import JwksError, signing_key
from app.models import LtiDeployment, LtiPlatform


class LaunchError(Exception):
    """A launch was not accepted. The message is safe to show: it names no secret."""


def verify_launch(session: Session, id_token: str, nonce: str) -> tuple[LtiPlatform, dict]:
    """Check a launch JWT and return the platform it came from with its claims.

    Args:
        session: Database session, used to look up the platform and its deployments.
        id_token: The compact JWT the platform posted.
        nonce: The nonce this tool generated for the login being answered.

    Returns:
        The platform row, and the token's verified claims.

    Raises:
        LaunchError: Any check failed. Nothing is written and nothing is trusted.
    """
    try:
        header = jwt.get_unverified_header(id_token)
        unverified = jwt.decode(id_token, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise LaunchError(f"The launch token could not be read: {exc}") from exc

    issuer = unverified.get("iss")
    audience = unverified.get("aud")
    # aud is a string or a list; a list is only allowed when azp names us (RFC 7519 / OIDC).
    client_ids = [audience] if isinstance(audience, str) else list(audience or [])
    if len(client_ids) > 1:
        azp = unverified.get("azp")
        if azp not in client_ids:
            raise LaunchError("The launch token has several audiences and names no azp.")
        client_ids = [azp]
    if not issuer or not client_ids:
        raise LaunchError("The launch token names no issuer or no audience.")

    platform = (
        session.query(LtiPlatform).filter_by(issuer=issuer, client_id=client_ids[0]).one_or_none()
    )
    if platform is None:
        raise LaunchError(f"No platform is registered for issuer {issuer!r}.")

    try:
        key = signing_key(platform.jwks_url, header.get("kid"))
    except JwksError as exc:
        raise LaunchError(str(exc)) from exc

    try:
        token = jwt.decode(
            id_token,
            key=key,
            algorithms=["RS256", "RS384", "RS512"],
            audience=platform.client_id,
            issuer=platform.issuer,
            leeway=settings.lti_clock_skew_s,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
        )
    except jwt.PyJWTError as exc:
        raise LaunchError(f"The launch token did not verify: {exc}") from exc

    if token.get("nonce") != nonce:
        raise LaunchError("The launch does not answer the login it claims to.")

    if token.get(claims.VERSION) != claims.SUPPORTED_VERSION:
        raise LaunchError(f"Only LTI {claims.SUPPORTED_VERSION} launches are accepted.")
    message_type = token.get(claims.MESSAGE_TYPE)
    if message_type not in claims.ACCEPTED_MESSAGE_TYPES:
        accepted = " or ".join(sorted(claims.ACCEPTED_MESSAGE_TYPES))
        raise LaunchError(f"Only a {accepted} is accepted here, not {message_type!r}.")

    deployment_id = token.get(claims.DEPLOYMENT_ID)
    known = (
        session.query(LtiDeployment)
        .filter_by(platform_id=platform.id, deployment_id=deployment_id)
        .one_or_none()
    )
    if known is None:
        raise LaunchError(f"Deployment {deployment_id!r} is not registered for this platform.")

    return platform, token


def identity_from(token: dict) -> claims.LaunchIdentity:
    """Read the parts of a verified launch this app stores or acts on.

    Args:
        token: Verified claims, as returned by verify_launch.

    Returns:
        The launching user, their role, and the context and link they came from.
    """
    context = token.get(claims.CONTEXT) or {}
    link = token.get(claims.RESOURCE_LINK) or {}
    ags = token.get(claims.AGS_ENDPOINT) or {}
    deep_link = token.get(claims.DEEP_LINKING_SETTINGS) or {}
    return claims.LaunchIdentity(
        issuer=token["iss"],
        subject=token["sub"],
        deployment_id=token.get(claims.DEPLOYMENT_ID, ""),
        role=claims.role_from_claim(token.get(claims.ROLES)),
        email=token.get("email"),
        display_name=claims.name_from_token(token),
        context_id=context.get("id"),
        context_title=context.get("title"),
        resource_link_id=link.get("id"),
        target_link_uri=token.get(claims.TARGET_LINK_URI, ""),
        ags_lineitem_url=ags.get("lineitem"),
        ags_scopes=list(ags.get("scope") or ()),
        message_type=token.get(claims.MESSAGE_TYPE, claims.RESOURCE_LINK_REQUEST),
        deep_link_return_url=deep_link.get("deep_link_return_url"),
        # Absent is normal; the response claim is then omitted rather than sent as null.
        deep_link_data=deep_link.get("data"),
        question_id=claims.question_id_from(token.get(claims.CUSTOM)),
    )
