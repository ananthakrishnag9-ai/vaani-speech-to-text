"""REST CRUD endpoints for stored transcriptions."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from .. import crud
from ..database import get_db
from ..models import Transcription
from ..schemas import TranscriptionCreate, TranscriptionOut, TranscriptionPage, TranscriptionUpdate

router = APIRouter(prefix="/api/transcriptions", tags=["transcriptions"])


def _get_or_404(transcription_id: int, db: Session) -> Transcription:
    obj = crud.get_transcription(db, transcription_id)
    if obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transcription not found")
    return obj


@router.get("", response_model=TranscriptionPage, summary="List / search transcriptions")
def list_transcriptions(
    q: str | None = Query(None, max_length=200, description="Search in title and text"),
    script: Literal["hi", "en", "mixed"] | None = Query(None, description="Filter by detected script"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    items, total, pages = crud.list_transcriptions(db, q=q, script=script, page=page, page_size=page_size)
    return TranscriptionPage(items=items, total=total, page=page, page_size=page_size, pages=pages)


@router.post("", response_model=TranscriptionOut, status_code=status.HTTP_201_CREATED)
def create_transcription(payload: TranscriptionCreate, db: Session = Depends(get_db)):
    return crud.create_transcription(db, payload)


@router.get("/{transcription_id}", response_model=TranscriptionOut)
def get_transcription(transcription_id: int, db: Session = Depends(get_db)):
    return _get_or_404(transcription_id, db)


@router.patch("/{transcription_id}", response_model=TranscriptionOut)
def update_transcription(transcription_id: int, payload: TranscriptionUpdate, db: Session = Depends(get_db)):
    return crud.update_transcription(db, _get_or_404(transcription_id, db), payload)


@router.delete("/{transcription_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transcription(transcription_id: int, db: Session = Depends(get_db)):
    crud.delete_transcription(db, _get_or_404(transcription_id, db))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{transcription_id}/download", response_class=PlainTextResponse)
def download_transcription(transcription_id: int, db: Session = Depends(get_db)):
    obj = _get_or_404(transcription_id, db)
    return PlainTextResponse(
        obj.text,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="transcription-{obj.id}.txt"'},
    )
