"""Small text helpers used across the app (pure functions, easy to unit test)."""

import re

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"\S+")


def word_count(text: str) -> int:
    return len(_WORD.findall(text or ""))


def detect_scripts(text: str) -> str:
    """Return the scripts present: "en", "hi", "en,hi" (code-mixed) or "unknown".

    Hindi is written in Devanagari and English in Latin script, so script detection is a
    cheap, deterministic way to flag code-mixed (Hinglish) transcripts.
    """
    found = []
    if _LATIN.search(text or ""):
        found.append("en")
    if _DEVANAGARI.search(text or ""):
        found.append("hi")
    return ",".join(found) or "unknown"


def make_title(text: str, max_words: int = 8, max_chars: int = 200) -> str:
    words = (text or "").split()
    if not words:
        return "Untitled transcription"
    title = " ".join(words[:max_words])
    if len(words) > max_words:
        title += "…"
    return title[:max_chars]


def smart_join(left: str, right: str) -> str:
    """Join two transcript fragments with exactly one space between them."""
    if not left:
        return right or ""
    if not right:
        return left
    if left[-1].isspace() or right[0].isspace():
        return left + right
    return f"{left} {right}"


def parse_language_codes(language: str | None) -> list[str]:
    """ "auto" -> [], "hi-IN,en-IN" -> ["hi-IN", "en-IN"]."""
    if not language or language.strip().lower() == "auto":
        return []
    return [c.strip() for c in language.split(",") if c.strip()]
