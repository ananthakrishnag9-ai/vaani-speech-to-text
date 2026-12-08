"""Speech-to-text provider registry (strategy pattern: providers are swappable via config)."""

import importlib.util

from ..config import Settings
from .base import BYTES_PER_SECOND, Emit, STTError, STTSession

PROVIDER_LABELS = {
    "gemini": "Gemini Live API (real-time streaming)",
    "whisper": "Whisper (self-hosted, open source)",
}


def available_providers(settings: Settings) -> list[str]:
    providers = []
    if settings.gemini_api_key:
        providers.append("gemini")
    if importlib.util.find_spec("faster_whisper") is not None:
        providers.append("whisper")
    return providers


def resolve_provider(requested: str | None, settings: Settings) -> str:
    available = available_providers(settings)
    if not available:
        raise STTError("No speech-to-text provider is configured. Set GEMINI_API_KEY or install faster-whisper.")
    for candidate in (requested, settings.stt_provider):
        if candidate in available:
            return candidate
    return available[0]


def create_session(provider: str, settings: Settings, emit: Emit) -> STTSession:
    if provider == "gemini":
        from .gemini_live import GeminiLiveSession

        return GeminiLiveSession(settings, emit)
    if provider == "whisper":
        from .whisper_local import WhisperSession

        return WhisperSession(settings, emit)
    raise STTError(f"Unknown provider: {provider}")


__all__ = [
    "BYTES_PER_SECOND",
    "PROVIDER_LABELS",
    "STTError",
    "STTSession",
    "available_providers",
    "create_session",
    "resolve_provider",
]
