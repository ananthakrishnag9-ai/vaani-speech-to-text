from app.config import Settings
from app.text_utils import detect_scripts, make_title, parse_language_codes, smart_join, word_count


def test_detect_scripts():
    assert detect_scripts("Hello") == "en"
    assert detect_scripts("नमस्ते") == "hi"
    assert detect_scripts("नमस्ते friends") == "en,hi"
    assert detect_scripts("123 !!") == "unknown"


def test_word_count_and_title():
    assert word_count("  मैं   ready हूँ ") == 3
    assert make_title("one two three", max_words=2) == "one two…"
    assert make_title("") == "Untitled transcription"


def test_smart_join():
    assert smart_join("", "hi") == "hi"
    assert smart_join("hello", "world") == "hello world"
    assert smart_join("hello ", "world") == "hello world"
    assert smart_join("hello", " world") == "hello world"


def test_parse_language_codes():
    assert parse_language_codes("auto") == []
    assert parse_language_codes(None) == []
    assert parse_language_codes("hi-IN, en-IN") == ["hi-IN", "en-IN"]


def test_database_url_normalisation():
    assert Settings(database_url="postgres://u:p@h/db").sqlalchemy_url == "postgresql+psycopg://u:p@h/db"
    assert Settings(database_url="postgresql://u:p@h/db").sqlalchemy_url == "postgresql+psycopg://u:p@h/db"
    assert Settings(database_url="sqlite:///x.db").sqlalchemy_url == "sqlite:///x.db"
