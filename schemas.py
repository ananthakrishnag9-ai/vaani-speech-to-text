"""Pydantic request/response schemas."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator


class TranscriptionCreate(BaseModel):
    text: str = Field(..., min_length=1, max_length=100_000)
    title: str | None = Field(None, max_length=200)
    language: str = Field("auto", max_length=32)
    provider: str = Field("manual", max_length=32)
    duration_seconds: float = Field(0.0, ge=0, le=24 * 3600)

    @field_validator("text")
    @classmethod
    def _text_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text must not be blank")
        return v

    @field_validator("title")
    @classmethod
    def _clean_title(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None


class TranscriptionUpdate(BaseModel):
    text: str | None = Field(None, min_length=1, max_length=100_000)
    title: str | None = Field(None, max_length=200)
    language: str | None = Field(None, max_length=32)

    @field_validator("text")
    @classmethod
    def _text_not_blank(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("text must not be blank")
        return v

    @field_validator("title")
    @classmethod
    def _clean_title(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None


class TranscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    text: str
    language: str
    detected_languages: str
    provider: str
    duration_seconds: float
    word_count: int
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def _as_utc(self, value: datetime) -> str:
        # SQLite drops tzinfo; values are always stored in UTC.
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.isoformat()


class TranscriptionPage(BaseModel):
    items: list[TranscriptionOut]
    total: int
    page: int
    page_size: int
    pages: int


class Stats(BaseModel):
    total: int
    total_duration_seconds: float
    total_words: int
    mixed_language_count: int
    by_script: dict[str, int]
