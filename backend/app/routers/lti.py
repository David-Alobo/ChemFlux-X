"""The two endpoints a platform talks to: OIDC login initiation, then the launch itself.

The flow, as the browser sees it:

  1. A student clicks the activity in Moodle. Moodle POSTs (or GETs) /api/lti/login with
     iss, client_id, login_hint and target_link_uri.
  2. This tool records a state and a nonce and redirects the browser to the platform's
     authentication endpoint.
  3. The platform authenticates the user and POSTs an id_token back to /api/lti/launch,
     with the state from step 2.
  4. The token is verified (app.lti.launch), the user is mapped to a local row, a session
     cookie is set, and the browser is redirected into the app.

Setting the activity up runs the same two endpoints with a different message type. An
instructor adding the activity arrives as an LtiDeepLinkingRequest, lands on the picker
instead of the app, and POSTs their choice to /api/lti/deeplink, which signs the response
the browser hands back to the platform. See app.lti.deeplink.
"""

import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import PrincipalDep, SessionDep
from app.lti import identity_from, verify_launch
from app.lti.claims import DEEP_LINKING_REQUEST, SCORE_SCOPE, LaunchIdentity
from app.lti.deeplink import DeepLinkError, content_item, response_jwt
from app.lti.launch import LaunchError
from app.lti.session import SessionClaims, issue
from app.lti.toolkey import public_jwks
from app.models import (
    Course,
    Enrolment,
    LtiDeployment,
    LtiLogin,
    LtiPlatform,
    LtiResourceLink,
    LtiUserMap,
    Org,
    Question,
    QuestionStatus,
    Role,
    User,
)

router = APIRouter(prefix="/api/lti", tags=["lti"])


@router.get("/jwks")
def jwks() -> dict:
    """This tool's public keys, for a platform to verify what we signed.

    Registered with the platform as the tool's keyset URL. A platform reads it when it
    checks a grade we posted. Nothing in a launch needs it, which is why launches worked
    for a whole slice while this endpoint returned 404.

    Returns:
        A JWKS document, empty when no tool key is configured.
    """
    return public_jwks()


def _redirect_uri() -> str:
    """The launch URL registered with the platform.

    Returns:
        settings.tool_base_url with the launch path appended, no trailing slash doubled.
    """
    return f"{settings.tool_base_url.rstrip('/')}/api/lti/launch"


def _sweep(session: Session) -> None:
    """Delete logins that were started and never completed.

    Args:
        session: Database session.
    """
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.lti_login_ttl_s)
    session.query(LtiLogin).filter(LtiLogin.created_at < cutoff).delete()


@router.api_route("/login", methods=["GET", "POST"], include_in_schema=False)
async def login(request: Request, session: SessionDep) -> RedirectResponse:
    """Start an OIDC login: record a state and nonce, then bounce to the platform.

    The platform sends this as a form POST, or as a GET with the same parameters; both are
    accepted because platforms differ and the spec allows either.

    Args:
        request: The incoming request, read for form or query parameters.
        session: Database session.

    Returns:
        A redirect to the platform's authentication endpoint.

    Raises:
        HTTPException: 400 when the request names no issuer, or an issuer with no
            registration here.
    """
    form = dict(await request.form()) if request.method == "POST" else {}
    params = {**request.query_params, **form}

    issuer = str(params.get("iss") or "")
    client_id = str(params.get("client_id") or "")
    if not issuer:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The login request names no issuer.")

    query = session.query(LtiPlatform).filter_by(issuer=issuer)
    if client_id:
        query = query.filter_by(client_id=client_id)
    platforms = query.all()
    if not platforms:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"No platform is registered for issuer {issuer!r}."
        )
    if len(platforms) > 1:
        # Several tool registrations on one platform; the platform must say which.
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Issuer {issuer!r} has several registrations here; the login must send client_id.",
        )
    platform = platforms[0]

    _sweep(session)
    login_row = LtiLogin(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        platform_id=platform.id,
        target_link_uri=str(params.get("target_link_uri") or ""),
    )
    session.add(login_row)
    session.commit()

    authorise = {
        "scope": "openid",
        "response_type": "id_token",
        "response_mode": "form_post",
        "prompt": "none",
        "client_id": platform.client_id,
        "redirect_uri": _redirect_uri(),
        "state": login_row.state,
        "nonce": login_row.nonce,
        "login_hint": str(params.get("login_hint") or ""),
    }
    if message_hint := params.get("lti_message_hint"):
        authorise["lti_message_hint"] = str(message_hint)

    separator = "&" if "?" in platform.auth_login_url else "?"
    return RedirectResponse(
        f"{platform.auth_login_url}{separator}{urlencode(authorise)}",
        status_code=status.HTTP_302_FOUND,
    )


@router.post("/launch", include_in_schema=False)
def launch(
    session: SessionDep,
    id_token: str = Form(...),
    state: str = Form(...),
) -> Response:
    """Verify a launch, map the user, set the session cookie and enter the app.

    Args:
        session: Database session.
        id_token: The signed launch JWT from the platform.
        state: The state this tool generated at /login.

    Returns:
        A redirect into the app, carrying the session cookie.

    Raises:
        HTTPException: 400 when the state is unknown or expired, or the token fails any
            check in app.lti.launch.
    """
    login_row = session.get(LtiLogin, state)
    if login_row is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This launch has expired or has already been used. Open the activity again.",
        )
    age = datetime.now(UTC) - login_row.created_at.replace(tzinfo=UTC)
    nonce = login_row.nonce
    # Consume the login whatever happens next: one state, one launch.
    session.delete(login_row)
    session.commit()

    if age > timedelta(seconds=settings.lti_login_ttl_s):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This launch took too long. Open the activity again."
        )

    try:
        platform, token = verify_launch(session, id_token, nonce)
    except LaunchError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    identity = identity_from(token)
    user = _map_user(session, platform, identity)
    context_id = _enrol(session, user, identity, platform)
    link = _record_link(session, platform, identity)
    session.commit()

    deep_linking = identity.message_type == DEEP_LINKING_REQUEST
    if deep_linking:
        # Choosing what an activity points at is an instructor's job, and the platform is
        # not required to have checked. A student who reached this would be handed a list
        # of every question, published or not, and a way to sign a response as this tool.
        if identity.role != Role.instructor:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Only an instructor can choose what this activity opens.",
            )
        if not identity.deep_link_return_url:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "This deep linking request carried no return URL, so there is nowhere to "
                "send a choice back to.",
            )

    response = RedirectResponse(
        _landing(identity, deep_linking), status_code=status.HTTP_303_SEE_OTHER
    )
    response.set_cookie(
        settings.session_cookie,
        issue(
            SessionClaims(
                user_id=user.id,
                role=identity.role,
                platform_id=platform.id,
                context_id=context_id,
                resource_link_id=link.id if link else None,
                deep_link_return_url=identity.deep_link_return_url if deep_linking else None,
                deep_link_data=identity.deep_link_data if deep_linking else None,
                deep_link_deployment_id=identity.deployment_id if deep_linking else None,
            )
        ),
        max_age=settings.session_max_age_s,
        httponly=True,
        secure=True,
        samesite="none",  # the app runs inside the platform's iframe
        path="/",
    )
    return response


def _landing(identity: LaunchIdentity, deep_linking: bool) -> str:
    """Where in the app to drop the browser after a launch.

    Args:
        identity: The verified launch.
        deep_linking: Whether this launch was an instructor setting the activity up.

    Returns:
        An absolute URL. The app routes on the hash, so the question a deep-linked activity
        was pointed at is a fragment rather than a path: the launch URL registered with the
        platform must not change per activity.
    """
    base = identity.target_link_uri or settings.tool_base_url
    if deep_linking:
        return f"{base.rstrip('/')}/#/deeplink"
    if identity.question_id is not None:
        return f"{base.rstrip('/')}/#/{identity.question_id}"
    return base


class DeepLinkChoice(BaseModel):
    """Which question an instructor picked in the deep linking picker."""

    # None means "the question list", for an activity meant to offer everything published in
    # the course rather than one item.
    question_id: int | None = None


class DeepLinkResponse(BaseModel):
    """A signed response and where the browser must post it."""

    return_url: str
    jwt: str


@router.post("/deeplink", response_model=DeepLinkResponse)
def deeplink(
    choice: DeepLinkChoice, session: SessionDep, principal: PrincipalDep
) -> DeepLinkResponse:
    """Sign the deep linking response for the question the instructor picked.

    The browser posts the result to the platform as a form; this endpoint does not do it,
    because the platform expects a top-level form POST from the page the instructor is
    looking at, not a server-to-server call.

    Args:
        choice: The question picked, or none for the question list.
        session: Database session.
        principal: The caller, whose session carries the return URL from the launch.

    Returns:
        The signed JWT and the URL to post it to.

    Raises:
        HTTPException: 409 when this session did not come from a deep linking launch, 404
            when the question does not exist or is not publishable, and 500 when the tool
            has no signing key.
    """
    return_url = principal.deep_link_return_url
    if not return_url or not principal.deep_link_deployment_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This session did not come from a deep linking request, so there is nothing to "
            "answer. Add the activity again from your course.",
        )
    if not principal.is_staff:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only an instructor can choose what an activity opens."
        )

    platform = session.get(LtiPlatform, principal.platform_id)
    if platform is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This session names no platform.")

    items: list[dict] = []
    if choice.question_id is not None:
        question = session.get(Question, choice.question_id)
        if question is None or question.status != QuestionStatus.published:
            # A draft would launch into "not found" for every student in the course, which
            # the instructor would not discover until someone opened it.
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "That question is not published, so an activity cannot point at it yet.",
            )
        # The title is on the version, and the one shown in the course should be the title
        # as it stands now rather than whatever it was when the question was first written.
        title = question.current_version.title if question.current_version else "ChemFlux-X"
        items.append(content_item(question.id, title, settings.tool_base_url))

    try:
        token = response_jwt(
            platform,
            principal.deep_link_deployment_id,
            items,
            principal.deep_link_data,
        )
    except DeepLinkError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc

    return DeepLinkResponse(return_url=return_url, jwt=token)


def _map_user(session: Session, platform: LtiPlatform, identity: LaunchIdentity) -> User:
    """Find or create the local user a launch's subject refers to.

    The platform's `sub` is the identity, not the email: an email can change, be absent
    under a privacy setting, or be shared by test accounts. The email is stored when the
    platform sends one and no other user already holds it.

    Args:
        session: Database session.
        platform: The platform the launch came from.
        identity: The verified launch identity.

    Returns:
        The local user row.
    """
    mapping = (
        session.query(LtiUserMap)
        .filter_by(platform_id=platform.id, lti_sub=identity.subject)
        .one_or_none()
    )
    if mapping is not None:
        user = session.get(User, mapping.user_id)
        if user is not None:
            user.display_name = identity.display_name
            return user
        # The user was deleted but the mapping outlived it; start again.
        session.delete(mapping)

    user = User(email=None, display_name=identity.display_name)
    session.add(user)
    session.flush()
    session.add(LtiUserMap(platform_id=platform.id, lti_sub=identity.subject, user_id=user.id))
    if identity.email:
        taken = session.query(User).filter_by(email=identity.email).one_or_none()
        if taken is None:
            user.email = identity.email
    return user


def _record_link(
    session: Session, platform: LtiPlatform, identity: LaunchIdentity
) -> LtiResourceLink | None:
    """Remember the resource link this launch came through, and where to post its score.

    The line item URL is re-read on every launch rather than only when the row is created.
    A platform may move it, and an activity that had grades switched on after the first
    launch would otherwise keep a row that says there is no gradebook column.

    Args:
        session: Database session.
        platform: The platform the launch came from.
        identity: The verified launch identity.

    Returns:
        The resource link row, or None when the launch named no resource link.
    """
    if not identity.resource_link_id:
        return None

    deployment = (
        session.query(LtiDeployment)
        .filter_by(platform_id=platform.id, deployment_id=identity.deployment_id)
        .one_or_none()
    )
    if deployment is None:
        deployment = LtiDeployment(platform_id=platform.id, deployment_id=identity.deployment_id)
        session.add(deployment)
        session.flush()

    link = (
        session.query(LtiResourceLink)
        .filter_by(deployment_id=deployment.id, resource_link_id=identity.resource_link_id)
        .one_or_none()
    )
    if link is None:
        link = LtiResourceLink(
            deployment_id=deployment.id, resource_link_id=identity.resource_link_id
        )
        session.add(link)

    # Only when the platform offered the scope that lets us use it; a line item URL we may
    # not post to is worse than none, because it looks like grade passback should work.
    link.ags_lineitem_url = (
        identity.ags_lineitem_url if SCORE_SCOPE in identity.ags_scopes else None
    )
    session.flush()
    return link


def _org_for(session: Session, platform: LtiPlatform) -> int:
    """The organisation this platform belongs to, creating it on first use.

    One organisation per registered platform: an institution registers its VLE once, and
    the platform is the only thing a launch carries that reliably names the institution.
    The name is the issuer, which is the institution's own URL and the best label the
    launch offers; an administrator can rename it later without breaking the link.

    Args:
        session: Database session.
        platform: The platform the launch came from.

    Returns:
        The organisation id.
    """
    if platform.org_id is None:
        org = Org(name=platform.issuer)
        session.add(org)
        session.flush()
        platform.org_id = org.id
    return platform.org_id


def _enrol(
    session: Session, user: User, identity: LaunchIdentity, platform: LtiPlatform
) -> str | None:
    """Make sure the launch's course exists and the user is in it with the launch's role.

    Args:
        session: Database session.
        user: The launching user.
        identity: The verified launch identity.
        platform: The platform the launch came from, which names the organisation.

    Returns:
        The LTI context id, or None when the launch carried no context.
    """
    if not identity.context_id:
        return None
    org_id = _org_for(session, platform)
    course = session.query(Course).filter_by(lti_context_id=identity.context_id).one_or_none()
    if course is None:
        course = Course(
            title=identity.context_title or "Course",
            lti_context_id=identity.context_id,
            org_id=org_id,
        )
        session.add(course)
        session.flush()
    elif course.org_id is None:
        # Recorded before organisations existed. Adopt it now, so questions shared at org
        # level become visible to the courses that were already running.
        course.org_id = org_id

    enrolment = session.get(Enrolment, {"course_id": course.id, "user_id": user.id})
    if enrolment is None:
        session.add(Enrolment(course_id=course.id, user_id=user.id, role=identity.role))
    else:
        enrolment.role = identity.role
    return identity.context_id
