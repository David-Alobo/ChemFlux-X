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


settings = Settings()
