"""Draw a structure as an SVG, for showing one in the browser.

The review queue needs to show an instructor what a student actually drew, and nobody
reads ``CCC(=O)OC`` at a glance. RDKit already runs here for grading, so the picture is
drawn on the server; the alternative was mounting Ketcher's WebAssembly bundle to display
something nobody is going to edit.

Signed in only. A depiction leaks nothing about the answer key on its own — the caller has
to know the structure to ask for it — but questions are not public and neither is this.
"""

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import Response

from app.deps import UserDep
from app.grading import chem

router = APIRouter(prefix="/api", tags=["depict"])

# A day. The drawing of a given structure never changes, and the URL carries the structure,
# so a stale cache is not reachable.
CACHE_SECONDS = 86_400


@router.get("/depict", response_class=Response)
def depict(
    user: UserDep,
    structure: str = Query(..., max_length=4000, description="SMILES or MOL block"),
    width: int = Query(320, ge=80, le=1000),
    height: int = Query(220, ge=80, le=1000),
) -> Response:
    """Draw a structure.

    Args:
        user: The signed-in caller; the endpoint is not public.
        structure: The structure to draw, as SMILES or a MOL block.
        width: Image width in pixels.
        height: Image height in pixels.

    Returns:
        An ``image/svg+xml`` response.

    Raises:
        HTTPException: 422 if the structure will not parse.
    """
    try:
        mol = chem.parse_structure(structure)
    except chem.StructureError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    return Response(
        content=chem.depict(mol, width, height),
        media_type="image/svg+xml",
        headers={
            "Cache-Control": f"private, max-age={CACHE_SECONDS}",
            # The markup is RDKit's, not the caller's, so there is nothing of theirs to
            # execute. Said explicitly anyway: an SVG served from this origin is same-origin
            # if anything ever loads it as a document rather than through <img>.
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
        },
    )
