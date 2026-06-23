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

## Modal Pipeline (GPU)

Generation, validation, and remediation run on [Modal](https://modal.com) GPU containers. The workflow is:

```
generate
  └─ validate (STT + LLM judge)
       └─ handle skips
            └─ [review → remediate → confirm fixes → handle skips] × N
                 └─ until no verified faults remain
```

- **generate** — synthesize chapters (full Bible or a book range) with Chatterbox TTS on GPU
  ```bash
  modal run modal/modal_generate_chatterbox.py --skip-existing
  modal run modal/modal_generate_chatterbox.py --start-book mat --end-book rev --skip-existing
  ```

- **validate** — run STT transcription + LLM semantic judge; results are upserted into `faults.db`
  ```bash
  modal run modal/modal_validate_tts.py --mode stt --stt-backend elevenlabs --llm-judge gemini
  ```

- **handle skips** — re-run the LLM judge for chapters the LLM previously skipped (e.g. due to API errors); transcripts are already stored in `faults.db` so no re-transcription is needed
  ```bash
  modal run modal/modal_validate_tts.py::rerun_skips   # re-transcribe + re-judge (no stored transcripts)
  python scripts/faults_db.py rerun-skips              # LLM-only rerun using stored transcripts
  ```

- **review** — human manually pages through pending faults, marking each as `verified` (queue for remediation) or `dismissed` (false positive)
  ```bash
  python scripts/faults_db.py review --min-severity minor
  ```

- **remediate** — re-generate full chapters for all `verified` faults, re-run forced alignment, update timestamps DB; then re-validate to confirm fixes
  ```bash
  modal run modal/modal_remediate.py::main --dry-run   # preview
  modal run modal/modal_remediate.py::main             # run
  modal run modal/modal_validate_tts.py::rerun_remediated  # confirm fixes
  ```

### 1. Generate

```bash
# Full WEB Bible (default voice: marcus)
modal run modal/modal_generate_chatterbox.py

# Specific book range
modal run modal/modal_generate_chatterbox.py --start-book mat --end-book rev

# Skip already-generated chapters
modal run modal/modal_generate_chatterbox.py --skip-existing

# Use full model instead of Turbo (slower, more expressive)
modal run modal/modal_generate_chatterbox.py --no-use-turbo
```

### 2. Validate

Runs STT and/or DB timestamp checks across all books in parallel. Results are upserted into `faults.db`.

```bash
# DB timestamp checks only (fast, no GPU)
modal run modal/modal_validate_tts.py --mode db

# STT + DB (thorough — uses GPU Whisper)
modal run modal/modal_validate_tts.py --mode both

# New Testament only
modal run modal/modal_validate_tts.py --start-book mat

# Preview which books would be scanned
modal run modal/modal_validate_tts.py --dry-run

# Use ElevenLabs Scribe for STT (API-based, no GPU needed for transcription)
modal run modal/modal_validate_tts.py --mode stt --stt-backend elevenlabs

# Add Gemini Flash LLM judge for semantic scoring on top of WER
modal run modal/modal_validate_tts.py --mode stt --stt-backend elevenlabs --llm-judge gemini

# Single book with full LLM judging
modal run modal/modal_validate_tts.py --mode stt --start-book mat --end-book mat \
  --stt-backend elevenlabs --llm-judge gemini

# Re-run STT transcription + LLM judge only for chapters where the LLM was
# previously skipped due to API errors (avoids re-transcribing the whole Bible)
modal run modal/modal_validate_tts.py::rerun_skips --dry-run   # preview chapters
modal run modal/modal_validate_tts.py::rerun_skips             # re-transcribe + re-judge
```

| Flag | Default | Description |
|---|---|---|
| `--stt-backend` | `whisper` | `whisper` (local GPU) or `elevenlabs` (API — requires `ELEVENLABS_API_KEY`) |
| `--llm-judge` | `none` | `none`, `gemma` (local GPU), or `gemini` (API — requires `GEMINI_API_KEY`) |

### 3. Review

Page through pending faults locally and mark each as `verified` (queued for remediation) or `dismissed` (false positive).

```bash
# Interactive review of all pending faults
python scripts/faults_db.py review

# Only show major/critical faults
python scripts/faults_db.py review --min-severity major

# Quick overview of fault counts by status/severity
python scripts/faults_db.py summary

# Dump all faults to a Markdown table (stdout)
python scripts/faults_db.py report

# Save to a file, filtered to pending major/critical only
python scripts/faults_db.py report --status pending --min-severity major --output faults_report.md

# Filter by source (auto-names file: faults_report_stt.md)
python scripts/faults_db.py report --source stt
python scripts/faults_db.py report --source db

# Re-run LLM judge for chapters where it was skipped due to API errors
# Chapters that pass are auto-dismissed; failures are updated with real scores
python scripts/faults_db.py rerun-skips
```

Commands during review: **`v`** verify · **`d`** dismiss · **`s`** skip · **`q`** quit

### 4. Remediate

Re-generates entire chapters for all `verified` faults, re-runs forced alignment, updates the timestamps DB, and marks each fault as `remediated`.

```bash
# Remediate all verified faults
modal run modal/modal_remediate.py

# Dry run — shows which chapters would be regenerated
modal run modal/modal_remediate.py --dry-run

# Only critical/major faults
modal run modal/modal_remediate.py --min-severity major

# Include unreviewed faults (skips human review gate)
modal run modal/modal_remediate.py --include-pending

# One-off: target a single chapter
modal run modal/modal_remediate.py --book mat --chapter 5
```

> **Before first remediation**, upload the local timestamps DB to the Modal data volume:
> ```bash
> modal run modal/modal_remediate.py::upload_data
> ```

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
