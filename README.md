# Vaani: Real-time Multilingual Speech to Text

Speak a sentence in **Hindi, English, or a mix of both (Hinglish)** and watch it appear on screen as you talk. Every transcription is stored in **PostgreSQL** and managed from a dashboard with full **CRUD**, search, filters and **text to speech** playback.

> *Vaani (वाणी) means "speech" in Sanskrit and Hindi.*

![Dashboard](docs/screenshot.png)

**Live demo:** `<your-deployed-url>`  ·  **API docs:** `<your-deployed-url>/docs`

---

## Features

| Area | What it does |
|---|---|
| 🎙️ **Real-time transcription** | Browser mic → AudioWorklet (16 kHz PCM) → WebSocket → STT engine. Interim text appears while you speak (grey), then finalised text (black). |
| 🌐 **Multilingual / code-switching** | Auto-detects language per utterance, so *"आज की meeting में हम new feature discuss करेंगे"* is transcribed in one pass, with each language in its own script. Modes: Auto, Hindi + English, Hindi, English (India). |
| 🔌 **Two swappable engines** | **Gemini Live API** (`gemini-3.5-transcribe-live`, low-latency streaming) or **Whisper** (self-hosted, open source, runs on your own server). Selected per session from the UI or with `STT_PROVIDER`. |
| 🗄️ **Persistence** | Transcriptions saved to PostgreSQL with title, language mode, detected scripts, engine, duration, word count and timestamps. |
| 📋 **Dashboard + CRUD** | Create (from the mic or typed manually), read, update (edit modal), delete (with confirmation), plus search, a language filter (Hinglish / Hindi / English), pagination, copy and `.txt` download. |
| 📊 **Stats** | Total transcriptions, audio duration, word count and the number of code-mixed transcripts. |
| 🔊 **Text to speech** | Plays any transcript back with the browser's Web Speech API (offline voices, no API key). Picks a `hi-IN` voice for Devanagari / Hinglish text and `en-IN` otherwise. |
| ✅ **Quality** | 22 automated tests (REST, WebSocket protocol, Whisper streaming logic, utilities), CI on GitHub Actions with a PostgreSQL service, ruff lint, Docker, one-click Render blueprint. |

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        MIC[🎙️ Microphone] --> WL[AudioWorklet<br/>48k float → 16k PCM16<br/>100 ms chunks]
        WL -- binary frames --> WS
        UI[Dashboard UI] <-- REST JSON --> API
        UI -- speechSynthesis --> TTS[🔊 Text to speech]
    end

    subgraph "FastAPI server"
        WS["/ws/transcribe<br/>WebSocket"] --> F{STT provider<br/>strategy}
        F --> G[GeminiLiveSession]
        F --> W[WhisperSession]
        API["/api/transcriptions<br/>REST CRUD"] --> CRUD[crud.py<br/>SQLAlchemy 2.0]
        WS -- on stop: auto-save --> CRUD
    end

    G <-- bidirectional stream --> GL[(Gemini Live API)]
    W --> FW[(faster-whisper<br/>local model)]
    CRUD --> PG[(PostgreSQL)]
```

### Real-time flow

1. The browser captures the microphone and an **AudioWorklet** downsamples it on the audio thread to **16 kHz mono PCM16**, sending 100 ms chunks over a WebSocket.
2. The server opens a streaming session with the chosen engine:
   - **Gemini Live:** forwards every chunk to the Live API. The service sends back `interim_input_transcription` (speculative partial text) and `input_transcription` (finalised segments).
   - **Whisper:** buffers audio and re-transcribes the current utterance every 1.5 s with a fast greedy decode, giving live partials. It commits segments longer than 20 s, and a beam-search pass runs on stop for best accuracy. A code-mixed initial prompt nudges Whisper to keep Hindi in Devanagari and English in Latin script.
3. Partial results stream back as `{"type":"partial","committed":…,"interim":…}` and render instantly.
4. On **Stop**, the client flushes its last audio, the server finalises the transcript, **saves it to PostgreSQL** (if auto-save is on) and returns the stored record.

### WebSocket protocol (`/ws/transcribe`)

| Direction | Message |
|---|---|
| → | `{"type":"start","language":"auto","provider":"gemini","autosave":true}` |
| → | binary: PCM16 LE, mono, 16 kHz |
| → | `{"type":"stop"}` |
| ← | `{"type":"ready","provider":"gemini"}` |
| ← | `{"type":"partial","committed":"…","interim":"…"}` |
| ← | `{"type":"final","text":"…","duration_seconds":4.2,"transcription":{…}}` |
| ← | `{"type":"error","message":"…"}` |

### REST API

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/transcriptions?q=&script=hi\|en\|mixed&page=&page_size=` | List, search, filter and paginate |
| `POST` | `/api/transcriptions` | Create |
| `GET` | `/api/transcriptions/{id}` | Read one |
| `PATCH` | `/api/transcriptions/{id}` | Update title / text / language (metadata recomputed) |
| `DELETE` | `/api/transcriptions/{id}` | Delete |
| `GET` | `/api/transcriptions/{id}/download` | Download as `.txt` |
| `GET` | `/api/stats` | Dashboard statistics |
| `GET` | `/api/config` | Available engines and languages |
| `GET` | `/api/health` | Liveness and database check |

Interactive OpenAPI docs: **`/docs`**.

### Database schema

```sql
CREATE TABLE transcriptions (
    id                 SERIAL PRIMARY KEY,
    title              VARCHAR(200) NOT NULL,   -- auto-generated from text if not given
    text               TEXT         NOT NULL,
    language           VARCHAR(32)  NOT NULL,   -- requested mode: auto | hi-IN,en-IN | hi-IN | en-IN
    detected_languages VARCHAR(32)  NOT NULL,   -- scripts found: en | hi | en,hi (Hinglish)
    provider           VARCHAR(32)  NOT NULL,   -- gemini | whisper | manual
    duration_seconds   FLOAT        NOT NULL,
    word_count         INTEGER      NOT NULL,
    created_at         TIMESTAMPTZ  NOT NULL,
    updated_at         TIMESTAMPTZ  NOT NULL
);
CREATE INDEX ix_transcriptions_created_at ON transcriptions (created_at);
```

---

## Project structure

```
app/
├── main.py              # FastAPI app factory, CORS, static dashboard
├── config.py            # 12-factor settings (env / .env)
├── database.py          # SQLAlchemy engine & session
├── models.py            # Transcription ORM model
├── schemas.py           # Pydantic request/response validation
├── crud.py              # Data-access layer
├── text_utils.py        # Script detection, titles, joins (pure functions)
├── routers/
│   ├── transcriptions.py  # REST CRUD
│   ├── stream.py          # Real-time WebSocket
│   └── meta.py            # health, config, stats
└── stt/
    ├── base.py            # Provider interface (strategy pattern)
    ├── gemini_live.py     # Gemini Live API streaming
    └── whisper_local.py   # Self-hosted open-source Whisper
frontend/                # Vanilla JS dashboard (no build step)
├── index.html, styles.css, app.js
└── pcm-worklet.js       # Audio-thread resampler → PCM16
tests/                   # pytest: API, WebSocket, Whisper logic, utils
```

---

## Run locally

**Prerequisites:** Python 3.11+, and either a free [Gemini API key](https://aistudio.google.com/apikey) or the Whisper extras.

```bash
git clone https://github.com/<you>/vaani-speech-to-text.git
cd vaani-speech-to-text
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # then set GEMINI_API_KEY (and DATABASE_URL if using Postgres)
uvicorn app.main:app --reload
```

Open http://localhost:8000. Microphone access works on `localhost` or any HTTPS URL.

Without `DATABASE_URL` the app falls back to a local SQLite file so you can try it instantly. Use PostgreSQL for the real setup.

### With Docker (app + PostgreSQL)

```bash
GEMINI_API_KEY=your_key docker compose up --build
# Self-hosted open-source engine instead:
INSTALL_WHISPER=true STT_PROVIDER=whisper docker compose up --build
```

### Self-hosted Whisper (open source, no external API)

```bash
pip install -r requirements-whisper.txt
STT_PROVIDER=whisper WHISPER_MODEL_SIZE=small uvicorn app.main:app
```

The model downloads on first use. `small` is a good balance for Hindi on CPU, and `medium` / `large-v3` are more accurate if you have a GPU (`WHISPER_DEVICE=cuda`, `WHISPER_COMPUTE_TYPE=float16`).

### Tests

```bash
pip install -r requirements-dev.txt numpy
pytest -q          # 22 tests
ruff check .
```

---

## Deploy (Render, free tier)

1. Push this repo to GitHub.
2. On [Render](https://render.com): **New + → Blueprint →** select the repo. `render.yaml` creates the web service **and** a PostgreSQL database.
3. Enter `GEMINI_API_KEY` when prompted, then deploy.
4. Open `https://<service>.onrender.com`. Render provides HTTPS, which the browser needs for microphone access.

Other platforms (Railway, Fly.io, Google Cloud Run) work with the same `Dockerfile`, which honours `$PORT`, plus a `DATABASE_URL`.

> Free cloud instances (~512 MB RAM) are too small for a Whisper model, so the deployed demo uses Gemini Live. Whisper is fully supported on any machine or VM with ~2 GB RAM.

---

## Design decisions

- **Streaming over WebSockets, not request/response uploads.** Audio is sent continuously in 100 ms frames, so text appears while the user is still speaking.
- **AudioWorklet resampling in the browser.** Converting to 16 kHz PCM16 on the audio thread cuts bandwidth by about 6× compared with sending 48 kHz float audio, keeps the UI thread free, and means the server never needs ffmpeg.
- **Strategy pattern for STT engines.** `STTSession` defines `start / feed / finish / close`. Adding Deepgram, AssemblyAI or AI4Bharat IndicConformer means adding one class.
- **Committed vs interim text.** Mirrors how streaming ASR works: stable text never flickers, and only the tail hypothesis is replaced.
- **Server-side auto-save on stop.** The transcript is persisted even if the client disconnects right after, with no second round-trip.
- **Script detection for code-mixing.** A cheap, deterministic way to label and filter Hinglish transcripts (Devanagari + Latin).
- **Browser TTS.** Offline voices with no key or cost. A server-side open-source TTS engine (Piper / AI4Bharat Indic-TTS) can be added behind the same button.

## Limitations and next steps

- Romanised Hindi ("main theek hoon") is detected as English script. Language-ID per token would fix this.
- Add user accounts (JWT) so each user sees only their own history.
- Speaker diarization and word timestamps (both supported by the Gemini transcription config).
- Server-side open-source TTS (Piper) to produce downloadable audio.
- Alembic migrations for schema evolution (tables are currently created on startup).

---

## Tech stack

**Backend:** Python 3.12 · FastAPI · WebSockets · SQLAlchemy 2.0 · Pydantic v2 · psycopg 3
**Database:** PostgreSQL 16
**Speech to text:** Gemini Live API (`google-genai`) · faster-whisper (OpenAI Whisper, open source)
**Text to speech:** Web Speech API
**Frontend:** Vanilla JS · Web Audio API (AudioWorklet) · CSS (no build step)
**DevOps:** Docker · docker-compose · Render blueprint · GitHub Actions CI · pytest · ruff
