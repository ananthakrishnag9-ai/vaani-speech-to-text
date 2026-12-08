"""ORM models."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Transcription(Base):
    __tablename__ = "transcriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Language mode requested by the user, e.g. "auto", "hi-IN,en-IN", "hi-IN".
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="auto")
    # Scripts detected in the text: "en", "hi" or "en,hi" (code-mixed / Hinglish).
    detected_languages: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    # Which engine produced it: "gemini", "whisper" or "manual".
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (Index("ix_transcriptions_created_at", "created_at"),)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Transcription id={self.id} title={self.title!r}>"
