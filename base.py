"""Provider-agnostic streaming speech-to-text session interface.

Audio contract (same for every provider): raw 16-bit little-endian PCM, mono, 16 kHz,
streamed in ~100 ms chunks. Providers push transcript updates to the client through
the ``emit`` callback as they arrive.
"""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any

from ..config import Settings
from ..text_utils import smart_join

SAMPLE_RATE = 16_000
BYTES_PER_SECOND = SAMPLE_RATE * 2  # 16-bit mono

Emit = Callable[[dict[str, Any]], Awaitable[None]]


class STTError(RuntimeError):
    """Raised when a provider cannot be started or used."""


class STTSession(ABC):
    name: str = "base"

    def __init__(self, settings: Settings, emit: Emit) -> None:
        self.settings = settings
        self.emit = emit
        self.committed = ""  # finalised text, never changes once committed
        self.interim = ""  # current speculative hypothesis, replaced on every update

    @property
    def text(self) -> str:
        return smart_join(self.committed, self.interim).strip()

    async def publish(self) -> None:
        await self.emit({"type": "partial", "committed": self.committed, "interim": self.interim})

    @abstractmethod
    async def start(self, language: str) -> None:
        """Open the session. ``language`` is "auto" or comma-separated BCP-47 codes."""

    @abstractmethod
    async def feed(self, pcm: bytes) -> None:
        """Consume one chunk of PCM16 audio."""

    @abstractmethod
    async def finish(self) -> str:
        """Flush remaining audio, wait for final results and return the full transcript."""

    @abstractmethod
    async def close(self) -> None:
        """Release resources. Must be safe to call more than once."""
