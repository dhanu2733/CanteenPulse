"""Application configuration (environment driven, never hardcoded secrets)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# CanteenPulse/  (config.py -> core -> app -> backend -> CanteenPulse)
BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=(BASE_DIR / ".env", BASE_DIR / "backend" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    APP_NAME: str = "CanteenPulse API"
    APP_VERSION: str = "1.0.0"
    ENV: str = "development"
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = "sqlite:///./canteen_pulse.db"

    # Security
    JWT_SECRET: str = "dev-only-insecure-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    ALLOW_OPEN_ADMIN_REGISTRATION: bool = True

    # CORS
    CORS_ORIGINS: str = "http://localhost:8501,http://127.0.0.1:8501"

    # Machine learning
    MODEL_DIR: str = str(BASE_DIR / "data_science" / "models" / "artifacts")
    MIN_TRAINING_SAMPLES: int = 30
    DEMO_MODE: bool = True
    STALE_AFTER_MINUTES: int = 30

    # Scheduled retraining. The job writes a row to ``model_training_runs`` on
    # every run, whether it trained, kept the baseline or found too little data.
    RETRAIN_ENABLED: bool = True
    RETRAIN_INTERVAL_HOURS: float = 24.0

    @field_validator("DATABASE_URL")
    @classmethod
    def _absolutize_sqlite(cls, value: str) -> str:
        """Make relative SQLite paths independent of the process working directory."""
        prefix = "sqlite:///"
        if value.startswith(prefix + "./"):
            relative = value[len(prefix) + 2 :]
            return prefix + (BASE_DIR / relative).as_posix()
        return value

    @field_validator("MODEL_DIR")
    @classmethod
    def _absolutize_model_dir(cls, value: str) -> str:
        path = Path(value)
        if not path.is_absolute():
            path = BASE_DIR / path
        return str(path)

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.ENV.lower() in {"production", "prod"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
