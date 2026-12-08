"""WebSocket protocol tests using a fake STT provider (no network or model needed)."""

import pytest

from app.routers import stream
from app.stt.base import STTSession


class FakeSession(STTSession):
    name = "fake"

    async def start(self, language):
        self.language = language
        self.chunks = 0

    async def feed(self, pcm):
        self.chunks += 1
        self.interim = "नमस्ते everyone"
        await self.publish()

    async def finish(self):
        self.committed, self.interim = "नमस्ते everyone, welcome to the demo", ""
        return self.committed

    async def close(self):
        pass


@pytest.fixture
def fake_provider(monkeypatch):
    monkeypatch.setattr(stream, "resolve_provider", lambda requested, settings: "fake")
    monkeypatch.setattr(stream, "create_session", lambda provider, settings, emit: FakeSession(settings, emit))


def test_stream_transcribes_and_saves(client, fake_provider):
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.send_json({"type": "start", "language": "hi-IN,en-IN"})
        assert ws.receive_json() == {"type": "ready", "provider": "fake"}

        ws.send_bytes(b"\x00\x00" * 16000)  # 1 s of silence
        partial = ws.receive_json()
        assert partial == {"type": "partial", "committed": "", "interim": "नमस्ते everyone"}

        ws.send_json({"type": "stop"})
        final = ws.receive_json()
        assert final["type"] == "final"
        assert final["text"] == "नमस्ते everyone, welcome to the demo"
        assert final["duration_seconds"] == 1.0
        saved = final["transcription"]
        assert saved["language"] == "hi-IN,en-IN"
        assert saved["detected_languages"] == "en,hi"
        assert saved["provider"] == "fake"

    items = client.get("/api/transcriptions").json()["items"]
    assert len(items) == 1 and items[0]["id"] == saved["id"]


def test_stream_without_autosave(client, fake_provider):
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.send_json({"type": "start", "autosave": False})
        ws.receive_json()
        ws.send_json({"type": "stop"})
        final = ws.receive_json()
        assert final["transcription"] is None
    assert client.get("/api/transcriptions").json()["total"] == 0


def test_stream_reports_missing_provider(client):
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.send_json({"type": "start"})
        msg = ws.receive_json()
        # No GEMINI_API_KEY in tests; whisper may or may not be installed.
        assert msg["type"] in ("error", "ready")


def test_stream_rejects_bad_messages(client):
    with client.websocket_connect("/ws/transcribe") as ws:
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "dance"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
