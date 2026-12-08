"""Exercises the Whisper streaming logic with a stub model (no model download needed)."""

import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from app.config import Settings  # noqa: E402
from app.stt import whisper_local  # noqa: E402
from app.stt.base import BYTES_PER_SECOND  # noqa: E402


class StubModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, samples, **kwargs):
        self.calls.append((len(samples), kwargs))
        seconds = len(samples) / 16000
        return [SimpleNamespace(text=f" मैं ready हूँ {seconds:.0f}s")], None


def test_whisper_session_partials_commits_and_final(monkeypatch):
    stub = StubModel()
    monkeypatch.setattr(whisper_local, "_load_model", lambda *a: stub)
    settings = Settings(whisper_partial_interval_seconds=1.0, whisper_max_segment_seconds=3.0)
    events = []

    async def emit(evt):
        events.append(evt)

    async def run():
        session = whisper_local.WhisperSession(settings, emit)
        await session.start("hi-IN,en-IN")
        chunk = b"\x00\x00" * 1600  # 100 ms
        for _ in range(35):  # 3.5 s of audio
            await session.feed(chunk)
            await asyncio.sleep(0.01)
        return await session.finish()

    final = asyncio.run(run())

    partials = [e for e in events if e["type"] == "partial"]
    assert partials, "expected interim updates while streaming"
    assert "मैं ready हूँ" in final
    # Multiple languages requested -> auto-detect with the code-mixed prompt.
    _, kwargs = stub.calls[0]
    assert kwargs["language"] is None
    assert kwargs["initial_prompt"] == whisper_local.CODE_MIXED_PROMPT
    # Final pass uses beam search for best accuracy.
    assert stub.calls[-1][1]["beam_size"] == 5


def test_whisper_single_language_is_forced(monkeypatch):
    stub = StubModel()
    monkeypatch.setattr(whisper_local, "_load_model", lambda *a: stub)

    async def emit(evt):
        pass

    async def run():
        session = whisper_local.WhisperSession(Settings(), emit)
        await session.start("en-IN")
        await session.feed(b"\x00\x00" * BYTES_PER_SECOND)
        return await session.finish()

    asyncio.run(run())
    assert stub.calls[-1][1]["language"] == "en"
    assert stub.calls[-1][1]["initial_prompt"] is None
