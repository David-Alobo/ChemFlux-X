from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from app.config import Settings, settings
from app.routers import lti, me, questions

app = FastAPI(
    title="ChemFlux-X API",
    version="0.1.0",
    description="Question bank, spectra and RDKit grading for structure-elucidation exercises.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,  # the session cookie an LTI launch sets
    allow_methods=["*"],
    allow_headers=["*"],
)

if (
    not settings.dev_login
    and settings.session_secret == Settings.model_fields["session_secret"].default
):
    raise RuntimeError(
        "CHEMFLUX_SESSION_SECRET is still the development default. Set it before running "
        "with CHEMFLUX_DEV_LOGIN=false: anyone holding that value can forge a session."
    )

app.include_router(lti.router)
app.include_router(me.router)
app.include_router(questions.router)


@app.get("/", include_in_schema=False)
def root():
    """The API has no page of its own; send browsers to the interactive docs."""
    return RedirectResponse("/docs")


@app.get("/api/health")
def health():
    return {"status": "ok"}
