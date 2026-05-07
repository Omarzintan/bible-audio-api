# Bible Audio API

Synthesizes Bible audio with word-level timestamp precision. Supports multiple TTS backends (ElevenLabs, Kokoro-ONNX), multiple Bible translations, and parallel batch processing for full-Bible generation.

## Features

- Pluggable TTS backends: ElevenLabs (cloud) or Kokoro-ONNX (local/offline)
- Word-level timestamps for real-time verse highlighting
- Multi-translation support (KJV, WEB — easily extensible)
- Parallel batch processing for full-Bible generation
- Per-translation versioned audio and timestamp databases

## Quick Start

```bash
cp .env.example .env          # add your ElevenLabs API key
pip install -r requirements.txt
python batch_processor.py --book john --chapters 1 --tts-backend kokoro
```

## Scripts

### `tricycle_alignment.py` — single chapter
Direct entry point for processing one book/chapter combination.
```bash
python tricycle_alignment.py --book john --chapters 1
```

### `batch_processor.py` — single book
Flexible chapter selection, retry logic, and run history.
```bash
# Process a range of chapters
python batch_processor.py --book john --chapters 1-10 --parallel --max-concurrent 4

# Skip already-processed chapters
python batch_processor.py --book john --chapters 1-21 --skip-existing

# Retry failed chapters
python batch_processor.py --regenerate-failed

# View run summary
python batch_processor.py --summary <run_id>
```

### `generate_bible.py` — full Bible or book range
Iterates books in canonical order, logs progress to `bible_generation_log.json` after every book, continues on failure and reports at the end.

```bash
# Preview without generating
python generate_bible.py --version web --tts-backend kokoro --full-bible --dry-run

# Full Bible with Kokoro (set --max-concurrent to your CPU core count)
python generate_bible.py --version web --tts-backend kokoro \
  --full-bible --parallel --max-concurrent 8 --skip-existing

# New Testament only
python generate_bible.py --version web --tts-backend kokoro \
  --start-book mat --end-book rev --parallel --max-concurrent 8

# Single book, force regenerate
python generate_bible.py --version web --tts-backend kokoro \
  --start-book jas --end-book jas --regenerate
```

| Flag | Default | Description |
|---|---|---|
| `--full-bible` | — | All books |
| `--start-book` / `--end-book` | — | Canonical book ID range |
| `--version` | `kjv` | Bible translation |
| `--tts-backend` | `elevenlabs` | `elevenlabs` or `kokoro` |
| `--kokoro-voice` | `bm_george` | Kokoro voice name |
| `--kokoro-speed` | `0.85` | Kokoro speed multiplier |
| `--skip-existing` | off | Skip books with all audio on disk |
| `--regenerate` | off | Force re-generation |
| `--parallel` | off | Concurrent chapter processing |
| `--max-concurrent` | `2` | Max parallel chapters |
| `--dry-run` | off | Print plan, do not generate |

## TTS Backends

| | ElevenLabs | Kokoro-ONNX |
|---|---|---|
| Type | Cloud API | Local ONNX model |
| Quality | High | High |
| Cost | Per-character | Free |
| Internet required | Yes | No |
| Recommended concurrency | 2–3 | CPU core count |

## API Endpoints

```bash
# Verse timestamps
GET /api/verses/{version}/{book}/{chapter}/{verse_range}/info
GET /api/verses/{version}/{book}/{chapter}/{verse_range}/info?include_words=true

# Audio clip
GET /api/verses/{version}/{book}/{chapter}/{verse_range}/audio
```

Example:
```bash
curl "http://localhost:8000/api/verses/web/jas/1/1-3/info" \
  -H "X-API-KEY: $API_SECRET_KEY"

curl "http://localhost:8000/api/verses/web/jas/1/1-3/audio" \
  -H "X-API-KEY: $API_SECRET_KEY" -o jas_1_1-3.m4a
```

## Configuration

```bash
# .env
ELEVENLABS_API_KEY=your_key_here
ELEVENLABS_VOICE_ID=your_voice_id       # optional
API_SECRET_KEY=your_local_api_key
BIBLE_VERSION=kjv                        # default translation
```

## Data Layout

```
data/
├── kjv/
│   ├── bible.db                 # Bible text
│   └── default/
│       └── audio_timestamps.db  # Verse + word timestamps
└── web/
    ├── bible.db
    └── default/
        └── audio_timestamps.db

audio/m4a/{version}/{voice_alias}/{book}/{book}_{chapter}.m4a
```

## Project Structure

```
bible-audio-api/
├── src/
│   ├── audio_synthesis.py       # TTS + forced alignment orchestration
│   ├── bible_ingestion.py       # Bible text loading (multi-version)
│   ├── books.py                 # Canonical book/chapter/verse maps
│   ├── config.py                # Settings and path helpers
│   ├── database.py              # SQLAlchemy models
│   ├── forced_alignment.py      # ElevenLabs alignment module
│   ├── tricycle_processor.py    # Core batch processing engine
│   ├── tricycle_progress.py     # Progress dashboard
│   └── tts/                     # TTS backend implementations
│       ├── base.py              # TTSBackend interface
│       ├── elevenlabs.py
│       └── kokoro.py
├── tricycle_alignment.py        # Single-chapter entry point
├── batch_processor.py           # Single-book CLI
├── generate_bible.py            # Full-Bible CLI
└── pythonanywhere/
    └── flask_api.py             # Production Flask API
```

## Tests

```bash
python -m pytest tests/ -v
python -m pytest tests/ --cov=src --cov-report=html
```
