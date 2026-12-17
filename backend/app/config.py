import secrets
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """App settings, read from environment variables prefixed CHEMFLUX_ (or a .env file)."""

    model_config = SettingsConfigDict(env_prefix="CHEMFLUX_", env_file=".env", extra="ignore")

    # SQLite by default so the backend runs with zero setup; docker-compose sets Postgres.
    database_url: str = f"sqlite:///{BACKEND_DIR / 'chemflux.db'}"
    # Where uploaded spectrum files (JCAMP-DX) are stored. Swap for S3/MinIO in a later phase.
    storage_dir: Path = BACKEND_DIR / "storage"
    # Origins allowed to call the API from a browser (the Vite dev server by default).
    cors_origins: list[str] = ["http://localhost:5173"]
    # Prefix for links to spectrum files. Empty = relative URLs (/api/...), which work behind
    # the dev-server proxy and nginx. Set to e.g. https://api.example.org if served elsewhere.
    public_base_url: str = ""

    # --- identity -------------------------------------------------------------------------
    #
    # Signs the session cookie an LTI launch sets. There is deliberately no default: a
    # signing key written into a public repository is a key everyone has, and a default that
    # works is a default nobody replaces. Left unset, one is generated for this process
    # (below), which is right for a laptop and wrong for anything else.
    session_secret: str | None = None
    session_cookie: str = "chemflux_session"
    session_max_age_s: int = 60 * 60 * 12

    # With no session, every request acts as one dev instructor. That is what lets the app
    # run with no VLE attached, and what makes every answer key readable by anyone who can
    # reach it. An insecure mode is opt-in, so it is off here: local development turns it on
    # through .env (see .env.example), and the published image does not.
    dev_login: bool = False

    # Where this tool is reachable, used to build the LTI redirect_uri. Must match what is
    # registered with the platform exactly, scheme and all.
    tool_base_url: str = "http://localhost:5173"

    # This tool's own RSA signing key, used to prove who we are when posting a grade back
    # (app.lti.toolkey). Configuration, for the same reason the session secret is: a key in
    # a repository is a key everyone has. Set the file or the value, not both; with neither,
    # launches and grading work and only grade passback is unavailable. Generate one with
    #   openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out lti-key.pem
    lti_private_key_file: Path | None = None
    lti_private_key: str | None = None

    # How long to wait on the platform when reporting a grade. Short on purpose: a student
    # is watching a spinner while this happens, and a late grade is better than a late page.
    ags_timeout_s: float = 10.0

    # How long a login's state/nonce stays usable between the OIDC redirect and the launch.
    lti_login_ttl_s: int = 600
    # How long a platform's JWKS is reused before being fetched again.
    lti_jwks_ttl_s: int = 3600
    # Leeway, in seconds, on the id_token's exp/iat, for clock skew between us and Moodle.
    lti_clock_skew_s: int = 30


settings = Settings()

# Whether a signing key was configured, as opposed to generated below. An empty string
# counts as unset: docker-compose passes `${CHEMFLUX_SESSION_SECRET:-}`, which arrives as
# "" when the variable is absent from .env.
SESSION_SECRET_CONFIGURED = bool(settings.session_secret)

if not SESSION_SECRET_CONFIGURED:
    # Fresh per process, so sessions do not survive a restart and every worker of a
    # multi-worker server would sign with a different key. Usable on a laptop, which is why
    # app.main allows it only while dev_login is on and refuses to serve otherwise.
    settings.session_secret = secrets.token_urlsafe(32)
