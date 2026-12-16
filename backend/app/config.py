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
    # Public base URL of this API, used to build links to spectrum files.
    public_base_url: str = "http://localhost:8000"


settings = Settings()
