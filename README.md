# Bible Audio API

Professionally narrated Bible audio with word-level timestamp precision. Serves verse audio and timing data via a REST API.

See [`VISION.md`](./VISION.md) for the broader goals of this project.

---

## Audio Generation: Local

Local generation runs the pipeline directly on your machine. Useful for development, small-scale testing, or running without Modal.

### Setup

```bash
cp .env.example .env
pip install -r requirements.txt
```

### Scripts (`apps/pipeline/`)

**`tricycle_alignment.py`** — single chapter
```bash
python apps/pipeline/tricycle_alignment.py
```

**`batch_processor.py`** — single book with retry logic
```bash
python apps/pipeline/batch_processor.py --book john --chapters 1-10 --parallel --max-concurrent 4
python apps/pipeline/batch_processor.py --book john --chapters 1-21 --skip-existing
```

**`generate_bible.py`** — full Bible or book range
```bash
python apps/pipeline/generate_bible.py --version web --full-bible --skip-existing
python apps/pipeline/generate_bible.py --version web --start-book mat --end-book rev
```

> For the full validated generation workflow, use the Modal pipeline below.

---

## Audio Generation: Modal (GPU)

Production generation, validation, and remediation run on [Modal](https://modal.com) GPU containers.

The pipeline is:
```
generate → validate → rerun-skips → auto-review → [remediate → re-validate] × N
```

**See [`docs/generation_playbook.md`](./docs/generation_playbook.md) for the full step-by-step workflow and commands.**

### Modal scripts

| Script | Purpose |
|--------|---------|
| `modal/modal_generate_elevenlabs.py` | Ultra-lean CPU generation with ElevenLabs TTS + forced alignment |
| `modal/modal_generate_chatterbox.py` | Generate chapter audio with Chatterbox TTS on GPU (legacy) |
| `modal/modal_validate_tts.py` | STT transcription + LLM judge; writes results to `faults.db` |
| `modal/modal_remediate.py` | Re-generate faulted chapters and update timestamps DB |
| `modal/modal_verify_audio.py` | Verify all expected M4A files exist in the Modal volume |
| `modal/modal_clear_audio.py` | Delete audio files from the Modal volume |
| `modal/modal_upload_data.py` | Upload local data files to the Modal volume |

### Fault management (local)

| Command | Purpose |
|---------|---------|
| `python scripts/faults_db.py rerun-skips` | Re-run LLM judge for previously skipped chapters |
| `python scripts/faults_db.py auto-review --dry-run` | Preview GPT-4o review decisions |
| `python scripts/faults_db.py auto-review` | Commit GPT-4o review decisions |
| `python scripts/faults_db.py review` | Manual interactive review |
| `python scripts/faults_db.py summary` | Fault counts by status/severity |
| `python scripts/faults_db.py report` | Full fault table as Markdown |

---

## API

### Running Locally

```bash
python src/api.py
```

### Endpoints

```
GET /api/verses/{version}/{book}/{chapter}/{verse_range}/info
GET /api/verses/{version}/{book}/{chapter}/{verse_range}/info?include_words=true
GET /api/verses/{version}/{book}/{chapter}/{verse_range}/audio
```

### Examples

```bash
curl "http://localhost:8000/api/verses/web/jas/1/1-3/info" \
  -H "X-API-KEY: $API_SECRET_KEY"

curl "http://localhost:8000/api/verses/web/jas/1/1-3/audio" \
  -H "X-API-KEY: $API_SECRET_KEY" -o jas_1_1-3.m4a
```

---

## Configuration

```bash
# .env
ELEVENLABS_API_KEY=your_key
ELEVENLABS_VOICE_ID=your_voice_id
OPENAI_API_KEY=your_key
GEMINI_API_KEY=your_key
API_SECRET_KEY=your_local_api_key
```

See `.env.example` for all variables.

## Data Layout

```
data/{version}/
├── bible.db                     # Bible text
└── {voice_alias}/
    └── audio_timestamps.db      # Verse + word timestamps

audio/m4a/{version}/{voice_alias}/{book}/{book}_{chapter}.m4a
```

## Tests

```bash
python -m pytest tests/ -v
python -m pytest tests/ --cov=src --cov-report=html
```
