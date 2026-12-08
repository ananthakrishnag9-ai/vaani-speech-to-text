"""Self-hosted, open-source provider: OpenAI Whisper via faster-whisper (CTranslate2).

Runs fully on your own server, no external API. Real-time behaviour comes from
re-transcribing the growing utterance buffer every ``whisper_partial_interval_seconds``
(fast greedy decode) and emitting the result as interim text. When the buffer reaches
``whisper_max_segment_seconds`` it is committed and cleared. A final beam-search pass
runs when recording stops.

Whisper is multilingual and handles Hindi-English code-mixing; an initial prompt
written in mixed Hindi/English nudges it to keep each language in its own script.
"""

import asyncio
import logging
from functools import lru_cache

from ..text_utils import parse_language_codes, smart_join
from .base import BYTES_PER_SECOND, STTError, STTSession

logger = logging.getLogger(__name__)

CODE_MIXED_PROMPT = "नमस्ते, आज की meeting बहुत important है. Let's start the discussion. मैं ready हूँ."


@lru_cache(maxsize=2)
def _load_model(size: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel

    logger.info("Loading Whisper model %s (%s/%s)…", size, device, compute_type)
    return WhisperModel(size, device=device, compute_type=compute_type)


class WhisperSession(STTSession):
    name = "whisper"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._buffer = bytearray()
        self._since_last = 0
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._language: str | None = None
        self._prompt: str | None = None
        self._model = None

    async def start(self, language: str) -> None:
        codes = parse_language_codes(language)
        # One language -> force it; several or "auto" -> let Whisper detect per segment.
        self._language = codes[0].split("-")[0] if len(codes) == 1 else None
        self._prompt = CODE_MIXED_PROMPT if self._language in (None, "hi") else None
        s = self.settings
        try:
            self._model = await asyncio.to_thread(
                _load_model, s.whisper_model_size, s.whisper_device, s.whisper_compute_type
            )
        except ImportError as exc:
            raise STTError("faster-whisper is not installed (pip install -r requirements-whisper.txt).") from exc

    async def feed(self, pcm: bytes) -> None:
        self._buffer.extend(pcm)
        self._since_last += len(pcm)
        interval_bytes = int(self.settings.whisper_partial_interval_seconds * BYTES_PER_SECOND)
        if self._since_last >= interval_bytes and (self._task is None or self._task.done()):
            self._since_last = 0
            self._task = asyncio.create_task(self._partial_pass())

    async def _partial_pass(self) -> None:
        try:
            async with self._lock:
                audio = bytes(self._buffer)
                text = await asyncio.to_thread(self._transcribe, audio, 1)
                if len(audio) >= self.settings.whisper_max_segment_seconds * BYTES_PER_SECOND:
                    self.committed = smart_join(self.committed, text)
                    self.interim = ""
                    del self._buffer[: len(audio)]
                else:
                    self.interim = text
            await self.publish()
        except Exception as exc:  # pragma: no cover - depends on model runtime
            logger.exception("Whisper partial pass failed")
            await self.emit({"type": "error", "message": f"Whisper error: {exc}"})

    def _transcribe(self, audio: bytes, beam_size: int) -> str:
        if len(audio) < BYTES_PER_SECOND * 0.3:
            return ""
        import numpy as np

        samples = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _info = self._model.transcribe(
            samples,
            language=self._language,
            beam_size=beam_size,
            vad_filter=True,
            initial_prompt=self._prompt,
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    async def finish(self) -> str:
        if self._task is not None:
            await asyncio.gather(self._task, return_exceptions=True)
        async with self._lock:
            audio = bytes(self._buffer)
            self._buffer.clear()
            text = await asyncio.to_thread(self._transcribe, audio, 5)
            self.committed = smart_join(self.committed, text)
            self.interim = ""
        await self.publish()
        return self.committed.strip()

    async def close(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._buffer.clear()
