"""WebSocket endpoint for real-time transcription.

Protocol
--------
Client -> server
  text   {"type": "start", "language": "auto", "provider": "gemini", "autosave": true}
  binary raw PCM16 mono 16 kHz audio chunks (~100 ms each)
  text   {"type": "stop"}

Server -> client
  {"type": "ready", "provider": "gemini"}
  {"type": "partial", "committed": "...", "interim": "..."}
  {"type": "final", "text": "...", "duration_seconds": 4.2, "transcription": {...} | null}
  {"type": "error", "message": "..."}
"""

import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from .. import crud
from ..config import get_settings
from ..database import SessionLocal
from ..schemas import TranscriptionCreate, TranscriptionOut
from ..stt import BYTES_PER_SECOND, STTError, STTSession, create_session, resolve_provider

logger = logging.getLogger(__name__)
router = APIRouter(tags=["realtime"])


def _save(text: str, language: str, provider: str, duration: float) -> dict:
    db = SessionLocal()
    try:
        obj = crud.create_transcription(
            db,
            TranscriptionCreate(text=text, language=language, provider=provider, duration_seconds=duration),
        )
        return TranscriptionOut.model_validate(obj).model_dump(mode="json")
    finally:
        db.close()


@router.websocket("/ws/transcribe")
async def transcribe(ws: WebSocket) -> None:
    await ws.accept()
    settings = get_settings()
    session: STTSession | None = None
    language = "auto"
    autosave = True
    audio_bytes = 0
    max_bytes = settings.max_session_seconds * BYTES_PER_SECOND

    async def emit(event: dict) -> None:
        try:
            await ws.send_json(event)
        except Exception:  # client already gone
            pass

    async def stop() -> None:
        nonlocal session, audio_bytes
        if session is None:
            return
        current, session = session, None
        text = await current.finish()
        duration = round(audio_bytes / BYTES_PER_SECOND, 2)
        audio_bytes = 0
        saved = None
        if text and autosave:
            saved = await run_in_threadpool(_save, text, language, current.name, duration)
        await emit({"type": "final", "text": text, "duration_seconds": duration, "transcription": saved})

    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break

            if message.get("bytes") is not None:
                if session is None:
                    continue
                chunk = message["bytes"]
                audio_bytes += len(chunk)
                await session.feed(chunk)
                if audio_bytes >= max_bytes:
                    await emit({"type": "info", "message": "Maximum recording length reached."})
                    await stop()
                continue

            try:
                data = json.loads(message.get("text") or "{}")
            except json.JSONDecodeError:
                await emit({"type": "error", "message": "Invalid JSON message."})
                continue

            kind = data.get("type")
            if kind == "start":
                if session is not None:
                    await emit({"type": "error", "message": "A recording is already in progress."})
                    continue
                language = str(data.get("language") or "auto")[:32]
                autosave = bool(data.get("autosave", True))
                audio_bytes = 0
                try:
                    provider = resolve_provider(data.get("provider"), settings)
                    session = create_session(provider, settings, emit)
                    await session.start(language)
                except STTError as exc:
                    session = None
                    await emit({"type": "error", "message": str(exc)})
                    continue
                await emit({"type": "ready", "provider": provider})
            elif kind == "stop":
                await stop()
            elif kind == "ping":
                await emit({"type": "pong"})
            else:
                await emit({"type": "error", "message": f"Unknown message type: {kind!r}"})
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Realtime transcription socket failed")
        await emit({"type": "error", "message": "Unexpected server error."})
    finally:
        if session is not None:
            await session.close()
