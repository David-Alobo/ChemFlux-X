"""Who the browser is talking as.

The frontend has no other way to know whether to offer the authoring screens: the session
is an HttpOnly cookie it cannot read. This is the one endpoint that tells it.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from app.deps import PrincipalDep
from app.models import Role

router = APIRouter(prefix="/api", tags=["identity"])


class Me(BaseModel):
    """The caller, as the frontend needs them."""

    user_id: int
    display_name: str
    role: Role
    is_staff: bool
    # True when this session came from a real LTI launch rather than the dev fallback.
    launched: bool


@router.get("/me", response_model=Me)
def me(principal: PrincipalDep) -> Me:
    """Describe the caller.

    Args:
        principal: The resolved caller.

    Returns:
        Their id, name, role, whether they may author, and whether they arrived by launch.
    """
    return Me(
        user_id=principal.user.id,
        display_name=principal.user.display_name,
        role=principal.role,
        is_staff=principal.is_staff,
        launched=principal.platform_id is not None,
    )
