"""Application settings, loaded from environment variables (and an optional .env file)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Vaani - Speech to Text"
    log_level: str = "INFO"

    # Database: any SQLAlchemy URL. PostgreSQL in production, SQLite fallback for local dev.
    database_url: str = "sqlite:///./vaani.db"

    # Speech-to-text engine: "gemini" (Gemini Live API) or "whisper" (self-hosted faster-whisper).
    stt_provider: str = "gemini"

    # Gemini Live API
    gemini_api_key: str | None = None
    gemini_live_model: str = "gemini-3.5-transcribe-live"
    # Comma-separated words/phrases that bias recognition (names, brands, jargon).
    custom_vocabulary: str = ""

    # Self-hosted open-source Whisper (faster-whisper / CTranslate2)
    whisper_model_size: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_partial_interval_seconds: float = 1.5
    whisper_max_segment_seconds: float = 20.0

    # Streaming limits
    max_session_seconds: int = 300
    finalize_timeout_seconds: float = 5.0

    cors_origins: str = "*"

    @property
    def sqlalchemy_url(self) -> str:
        """Normalise provider URLs (Render/Heroku use postgres://) to the psycopg3 driver."""
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @property
    def vocabulary_list(self) -> list[str]:
        return [w.strip() for w in self.custom_vocabulary.split(",") if w.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()] or ["*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
