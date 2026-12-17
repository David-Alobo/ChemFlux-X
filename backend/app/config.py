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
    # Signs the session cookie an LTI launch sets. The default is fine for a laptop and
    # useless anywhere else: anyone holding it can mint a session as any user, so a real
    # deployment MUST set CHEMFLUX_SESSION_SECRET. app.main refuses to start without one
    # when dev_login is off.
    session_secret: str = "dev-only-not-a-secret-change-this-before-deploying"
    session_cookie: str = "chemflux_session"
    session_max_age_s: int = 60 * 60 * 12

    # Phase 0 behaviour: with no session, every request acts as one dev instructor. This is
    # what makes the app usable with no Moodle attached, and what makes it unsafe to expose.
    # Turn it off (CHEMFLUX_DEV_LOGIN=false) and an unauthenticated request gets 401.
    dev_login: bool = True

    # Where this tool is reachable, used to build the LTI redirect_uri. Must match what is
    # registered with the platform exactly, scheme and all.
    tool_base_url: str = "http://localhost:5173"

    # How long a login's state/nonce stays usable between the OIDC redirect and the launch.
    lti_login_ttl_s: int = 600
    # How long a platform's JWKS is reused before being fetched again.
    lti_jwks_ttl_s: int = 3600
    # Leeway, in seconds, on the id_token's exp/iat, for clock skew between us and Moodle.
    lti_clock_skew_s: int = 30


settings = Settings()
