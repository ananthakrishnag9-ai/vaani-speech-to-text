"""Data-access layer: every database operation on transcriptions lives here."""

import math

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .models import Transcription
from .schemas import TranscriptionCreate, TranscriptionUpdate
from .text_utils import detect_scripts, make_title, word_count


def create_transcription(db: Session, data: TranscriptionCreate) -> Transcription:
    obj = Transcription(
        title=data.title or make_title(data.text),
        text=data.text,
        language=data.language,
        detected_languages=detect_scripts(data.text),
        provider=data.provider,
        duration_seconds=round(data.duration_seconds, 2),
        word_count=word_count(data.text),
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def get_transcription(db: Session, transcription_id: int) -> Transcription | None:
    return db.get(Transcription, transcription_id)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_transcriptions(
    db: Session,
    *,
    q: str | None = None,
    script: str | None = None,
    page: int = 1,
    page_size: int = 10,
) -> tuple[list[Transcription], int, int]:
    stmt = select(Transcription)
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(
            or_(
                Transcription.title.ilike(pattern, escape="\\"),
                Transcription.text.ilike(pattern, escape="\\"),
            )
        )
    if script == "mixed":
        stmt = stmt.where(Transcription.detected_languages == "en,hi")
    elif script in ("hi", "en"):
        stmt = stmt.where(Transcription.detected_languages.contains(script))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Transcription.created_at.desc(), Transcription.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    pages = max(1, math.ceil(total / page_size))
    return list(items), total, pages


def update_transcription(db: Session, obj: Transcription, data: TranscriptionUpdate) -> Transcription:
    changes = data.model_dump(exclude_unset=True)
    if changes.get("text"):
        obj.text = changes["text"]
        obj.word_count = word_count(obj.text)
        obj.detected_languages = detect_scripts(obj.text)
    if "title" in changes:
        obj.title = changes["title"] or make_title(obj.text)
    if changes.get("language"):
        obj.language = changes["language"]
    db.commit()
    db.refresh(obj)
    return obj


def delete_transcription(db: Session, obj: Transcription) -> None:
    db.delete(obj)
    db.commit()


def get_stats(db: Session) -> dict:
    total, duration, words = db.execute(
        select(
            func.count(Transcription.id),
            func.coalesce(func.sum(Transcription.duration_seconds), 0.0),
            func.coalesce(func.sum(Transcription.word_count), 0),
        )
    ).one()
    by_script = dict(
        db.execute(
            select(Transcription.detected_languages, func.count(Transcription.id)).group_by(
                Transcription.detected_languages
            )
        ).all()
    )
    return {
        "total": int(total),
        "total_duration_seconds": round(float(duration), 2),
        "total_words": int(words),
        "mixed_language_count": int(by_script.get("en,hi", 0)),
        "by_script": {k: int(v) for k, v in by_script.items()},
    }
