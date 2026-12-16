from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import User

SessionDep = Annotated[Session, Depends(get_session)]

DEV_USER_EMAIL = "dev@chemflux.local"


def current_user(session: SessionDep) -> User:
    """PHASE 0 PLACEHOLDER: everyone is the dev user.

    Phase 2 replaces this with the user resolved from the LTI launch session
    (lti_user_map), and adds role checks for instructor-only routes.
    """
    user = session.query(User).filter_by(email=DEV_USER_EMAIL).one_or_none()
    if user is None:
        user = User(email=DEV_USER_EMAIL, display_name="Dev Instructor")
        session.add(user)
        session.commit()
    return user


UserDep = Annotated[User, Depends(current_user)]
