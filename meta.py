"""Health, runtime configuration and dashboard statistics."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import __version__, crud
from ..config import get_settings
from ..database import get_db
from ..schemas import Stats
from ..stt import PROVIDER_LABELS, available_providers

router = APIRouter(prefix="/api", tags=["meta"])

LANGUAGE_OPTIONS = [
    {"value": "auto", "label": "Auto-detect (multilingual / code-switching)"},
    {"value": "hi-IN,en-IN", "label": "Hindi + English (Hinglish)"},
    {"value": "hi-IN", "label": "Hindi"},
    {"value": "en-IN", "label": "English (India)"},
]


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok", "version": __version__}


@router.get("/config")
def runtime_config():
    settings = get_settings()
    providers = available_providers(settings)
    default = settings.stt_provider if settings.stt_provider in providers else (providers[0] if providers else None)
    return {
        "providers": [{"value": p, "label": PROVIDER_LABELS[p]} for p in providers],
        "default_provider": default,
        "languages": LANGUAGE_OPTIONS,
        "max_session_seconds": settings.max_session_seconds,
    }


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)):
    return crud.get_stats(db)
