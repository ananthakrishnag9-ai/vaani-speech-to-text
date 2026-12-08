"""Gemini Live API real-time transcription provider.

Streams microphone PCM to the dedicated low-latency transcription model over a
bidirectional WebSocket and relays two kinds of results:

* ``interim_input_transcription`` - speculative partial text while the user is speaking
* ``input_transcription``         - finalised text for a completed speech segment

Automatic language detection (``language_codes=[]``) handles code-switching, so a
sentence that mixes Hindi and English is transcribed in one pass.
"""

import asyncio
import logging
import time

from ..text_utils import parse_language_codes, smart_join
from .base import STTError, STTSession

logger = logging.getLogger(__name__)


class GeminiLiveSession(STTSession):
    name = "gemini"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._ctx = None
        self._session = None
        self._receiver: asyncio.Task | None = None
        self._types = None
        self._closing = False
        self._last_update = time.monotonic()

    async def start(self, language: str) -> None:
        if not self.settings.gemini_api_key:
            raise STTError("GEMINI_API_KEY is not configured on the server.")
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:  # pragma: no cover
            raise STTError("google-genai is not installed.") from exc

        self._types = types
        fields = types.AudioTranscriptionConfig.model_fields
        transcription_kwargs: dict = {}
        if "language_codes" in fields:
            transcription_kwargs["language_codes"] = parse_language_codes(language)
        if self.settings.vocabulary_list and "custom_vocabulary" in fields:
            transcription_kwargs["custom_vocabulary"] = self.settings.vocabulary_list

        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.TEXT],
            input_audio_transcription=types.AudioTranscriptionConfig(**transcription_kwargs),
        )
        client = genai.Client(api_key=self.settings.gemini_api_key)
        try:
            self._ctx = client.aio.live.connect(model=self.settings.gemini_live_model, config=config)
            self._session = await self._ctx.__aenter__()
        except Exception as exc:
            raise STTError(f"Could not connect to Gemini Live API: {exc}") from exc

        self._receiver = asyncio.create_task(self._receive_loop(), name="gemini-live-receiver")
        logger.info("Gemini Live session opened (model=%s, language=%s)", self.settings.gemini_live_model, language)

    async def feed(self, pcm: bytes) -> None:
        if self._session is None or self._closing:
            return
        await self._session.send_realtime_input(audio=self._types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))

    async def _receive_loop(self) -> None:
        try:
            while not self._closing:
                received = 0
                # receive() yields messages until the end of a model turn, so loop around it.
                async for message in self._session.receive():
                    received += 1
                    content = message.server_content
                    if content is None:
                        continue
                    changed = False
                    interim = getattr(content, "interim_input_transcription", None)
                    if interim is not None and interim.text is not None:
                        self.interim = interim.text
                        changed = True
                    final = getattr(content, "input_transcription", None)
                    if final is not None and final.text:
                        self.committed = smart_join(self.committed, final.text)
                        self.interim = ""
                        changed = True
                    if changed:
                        self._last_update = time.monotonic()
                        await self.publish()
                if received == 0:
                    await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not self._closing:
                logger.exception("Gemini Live receive loop failed")
                await self.emit({"type": "error", "message": f"Transcription service error: {exc}"})

    async def finish(self) -> str:
        if self._session is not None and not self._closing:
            try:
                # Tells server-side VAD the stream is over so it finalises the last segment.
                await self._session.send_realtime_input(audio_stream_end=True)
            except Exception:
                logger.warning("Failed to send audio_stream_end", exc_info=True)
            self._last_update = time.monotonic()
            deadline = time.monotonic() + self.settings.finalize_timeout_seconds
            while time.monotonic() < deadline:
                await asyncio.sleep(0.2)
                quiet_for = time.monotonic() - self._last_update
                if not self.interim and quiet_for > 1.0:
                    break
        text = self.text
        await self.close()
        return text

    async def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self._receiver is not None:
            self._receiver.cancel()
            await asyncio.gather(self._receiver, return_exceptions=True)
        if self._ctx is not None:
            try:
                await self._ctx.__aexit__(None, None, None)
            except Exception:
                logger.debug("Error closing Gemini Live session", exc_info=True)
        self._session = None
