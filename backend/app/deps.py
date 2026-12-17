"""Who is making this request, and what they are allowed to do.

Identity comes from the session cookie an LTI launch sets (app.lti.session). With no valid
cookie the behaviour depends on settings.dev_login:

  dev_login on  (the default)  every request acts as one dev instructor, so the app runs
                               with no Moodle attached. Unsafe to expose: anyone reaching
                               it is an instructor and can read every answer key.
  dev_login off                an unauthenticated request gets 401, and the only way in is
                               a launch.
"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session
from app.lti import session as lti_session
from app.models import Role, User

SessionDep = Annotated[Session, Depends(get_session)]

DEV_USER_EMAIL = "dev@chemflux.local"


def dev_user(session: Session) -> User:
    """The single stand-in user used when dev_login is on, created on first use.

    Also the author the seed script attributes its sample question to, which is why this is
    public: seeding is a development action and the sample belongs to the development user.

    Args:
        session: Database session.

    Returns:
        The dev instructor.
    """
    user = session.query(User).filter_by(email=DEV_USER_EMAIL).one_or_none()
    if user is None:
        user = User(email=DEV_USER_EMAIL, display_name="Dev Instructor")
        session.add(user)
        session.commit()
    return user


class Principal:
    """The caller: a user row, the role their launch carried, and where it came from."""

    def __init__(
        self,
        user: User,
        role: Role,
        platform_id: int | None = None,
        resource_link_id: int | None = None,
        deep_link_return_url: str | None = None,
        deep_link_data: str | None = None,
        deep_link_deployment_id: str | None = None,
    ):
        """Hold a resolved caller.

        Args:
            user: The user row this request acts as.
            role: The role to enforce for this request.
            platform_id: The LTI platform the session came from, None for a dev session.
            resource_link_id: The lti_resource_links row the launch came through, which is
                what says where a grade for this work belongs. None for a dev session, and
                for a launch into an activity that does not accept grades.
            deep_link_return_url: Where a deep linking response is posted. Set only by a
                deep linking launch, and carried here rather than taken from a request so
                that nothing a later caller says can redirect a signed response.
            deep_link_data: The opaque string to echo in that response.
            deep_link_deployment_id: The deployment the deep linking request named, which
                the response must name too.
        """
        self.user = user
        self.role = role
        self.platform_id = platform_id
        self.resource_link_id = resource_link_id
        self.deep_link_return_url = deep_link_return_url
        self.deep_link_data = deep_link_data
        self.deep_link_deployment_id = deep_link_deployment_id

    @property
    def id(self) -> int:
        """The user's id, so a Principal can be used where a User was."""
        return self.user.id

    @property
    def is_staff(self) -> bool:
        """Whether this caller may author questions and read answer keys."""
        return self.role in (Role.instructor, Role.admin, Role.reviewer)


def current_principal(request: Request, session: SessionDep) -> Principal:
    """Resolve the caller from the session cookie, or from dev_login.

    Args:
        request: The incoming request, read for its session cookie.
        session: Database session.

    Returns:
        The caller.

    Raises:
        HTTPException: 401 when there is no valid session and dev_login is off, or when a
            session names a user who no longer exists.
    """
    claims = lti_session.read(request.cookies.get(settings.session_cookie))
    if claims is None:
        if not settings.dev_login:
            raise HTTPException(
                status.HTTP_401_UNAUTHORIZED,
                "Sign in through your course to use ChemFlux-X.",
            )
        return Principal(dev_user(session), Role.instructor)

    user = session.get(User, claims.user_id)
    if user is None:
        # The session outlived the user: treat it as signed out rather than 500.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session is no longer valid.")
    return Principal(
        user,
        claims.role,
        claims.platform_id,
        claims.resource_link_id,
        claims.deep_link_return_url,
        claims.deep_link_data,
        claims.deep_link_deployment_id,
    )


def current_user(principal: Annotated[Principal, Depends(current_principal)]) -> User:
    """The caller's user row, for routes that only need identity.

    Args:
        principal: The resolved caller.

    Returns:
        The user.
    """
    return principal.user


def require_staff(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
    """Allow only instructors, reviewers and admins past.

    Authoring routes expose answer keys, so a learner reaching one is refused rather than
    shown an empty list.

    Args:
        principal: The resolved caller.

    Returns:
        The caller, unchanged.

    Raises:
        HTTPException: 403 when the caller launched as a student.
    """
    if not principal.is_staff:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only instructors can author questions.",
        )
    return principal


UserDep = Annotated[User, Depends(current_user)]
PrincipalDep = Annotated[Principal, Depends(current_principal)]
StaffDep = Annotated[Principal, Depends(require_staff)]
