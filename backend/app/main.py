import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from app.config import SESSION_SECRET_CONFIGURED, settings
from app.routers import depict, lti, me, questions, review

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


def check_identity_settings(dev_login: bool, secret_configured: bool) -> None:
    """Refuse to serve an unsafe identity configuration, and warn about a merely unwise one.

    Called at import, so a bad configuration fails the process rather than the first
    student's launch. A function rather than a bare `if` so the rules can be tested without
    reimporting the app.

    Args:
        dev_login: Whether every unauthenticated request acts as an instructor.
        secret_configured: Whether a session signing key came from the environment, as
            opposed to being generated for this process by app.config.

    Raises:
        RuntimeError: When sessions are the only way in and the key signing them is
            per-process, which cannot work across a restart or a second worker.
    """
    if not dev_login and not secret_configured:
        raise RuntimeError(
            "A session is the only way in, and there is no key to sign one with.\n"
            "  Deploying?  Set CHEMFLUX_SESSION_SECRET. Generate one with\n"
            '                python -c "import secrets; print(secrets.token_urlsafe(32))"\n'
            "  Developing? Set CHEMFLUX_DEV_LOGIN=true to run with no VLE attached. That\n"
            "              makes every request an instructor and every answer key\n"
            "              readable, so never where students can reach it.\n"
            "Without a configured key each process signs with one of its own, so a launch "
            "handled by one worker is refused by the next and all sessions die on restart."
        )
    if dev_login:
        # Loud, and on every start. This is the setting that turns the app into an open
        # answer-key server, and whoever left it on is not re-reading the config file.
        logging.getLogger("app").warning(
            "CHEMFLUX_DEV_LOGIN is on: every request without a session acts as an "
            "instructor, so anyone who can reach this reads every answer key. "
            "Local development only."
        )


check_identity_settings(settings.dev_login, SESSION_SECRET_CONFIGURED)

app.include_router(lti.router)
app.include_router(me.router)
app.include_router(questions.router)
app.include_router(review.router)
app.include_router(depict.router)


@app.get("/", include_in_schema=False)
def root():
    """The API has no page of its own; send browsers to the interactive docs."""
    return RedirectResponse("/docs")


@app.get("/api/health")
def health():
    return {"status": "ok"}
