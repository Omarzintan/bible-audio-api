# Bible Audio API

A pipeline for producing complete Bible narrations with millisecond-precise verse and word timestamps, served through a REST API alongside rich Bible text — including red-letter segments, added text, and footnotes. Supports both **ElevenLabs TTS synthesis** and **bulk forced alignment of existing human recordings**, orchestrated on Modal CPU containers, stored in Cloudflare R2, and delivered through a Cloudflare Worker — enabling karaoke-style synchronized audio for any downstream app.

---

## Architecture

```
ElevenLabs TTS (convert_with_timestamps)
   OR Existing Human Audio (MP3/WAV → M4A) + ElevenLabs Forced Alignment
        ↓
Modal CPU Containers (concurrency configurable per run)
        ↓
Cloudflare R2 (audio/m4a files)
        ↓
Cloudflare D1 (verse + word timestamps, Bible text + segments + footnotes)
        ↓
Cloudflare Worker (REST API)
```

---

## API

**Base URL**: `https://api.cadencebible.org`

| Endpoint | Description |
|---|---|
| `GET /api/chapters/{version}/{book}/{chapter}/audio[?voice=]` | Chapter audio URL + all verse and word timestamps |
| `GET /api/verses/{version}/{book}/{chapter}/{verse_range}/audio[?voice=]` | Single verse or range with timestamps |
| `GET /audio/{version}/{voice}/{book}/{chapter}` | Stream raw M4A audio |
| `GET /api/chapters?version=&voice=` | All chapter durations |
| `GET /api/text/{version}/{book}/{chapter}` | Full chapter text with segments and footnotes |
| `GET /api/text/{version}/{book}/{chapter}/{verse}` | Single verse with segments and footnotes |
| `GET /api/text/{version}/{book}/{chapter}/{start}-{end}` | Verse range with segments and footnotes |
| `GET /api/study/{version}/{book}/{chapter}` | Chapter section headings and structured cross-references |
| `GET /api/study/{version}/{book}/{chapter}/{verse}/interlinear` | Word-span interlinear tokens (`start_word_idx`..`end_word_idx`), grammar, Strong's gloss |
| `GET /api/study/strongs/{code}[?version=&limit=&offset=]` | Public-domain Strong's Hebrew/Greek lexicon entry + paginated concordance |
| `GET /api/search?q=&version=&limit=&offset=` | Full-text Scripture verse search across translations (SQLite FTS5) |
| `GET /api/journeys` | Available reading journeys |
| `GET /api/health` | Health check |

### Audio Examples

```bash
# Chapter metadata + timestamps
curl "https://api.cadencebible.org/api/chapters/kjv/gen/1/audio?voice=marcus"

# Specific verse range
curl "https://api.cadencebible.org/api/verses/web/psa/23/1-6/audio?voice=marcus"

# Stream audio directly
curl -o gen_1.m4a "https://api.cadencebible.org/audio/kjv/marcus/gen/1"
```

### Text Examples

```bash
# Full chapter
curl "https://api.cadencebible.org/api/text/web/gen/1"

# Single verse — returns text, segments (with speaker/footnote attributes), footnotes
curl "https://api.cadencebible.org/api/text/web/jhn/3/16"

# Verse range
curl "https://api.cadencebible.org/api/text/web/jhn/3/14-18"
```

#### Text response shape

```json
{
  "version": "web",
  "book": "jhn",
  "chapter": 3,
  "verse": 16,
  "text": "For God so loved the world...",
  "segments": [
    { "order": 0, "text": "For God so loved the world...", "speaker": "Jesus" }
  ],
  "footnotes": [
    { "id": "f1", "marker": "¹", "content": "The Hebrew word..." }
  ]
}
```

Segment attributes:
- `speaker: "Jesus"` — red-letter text
- `transChange: "added"` — translator-added text (italicized in print KJV editions)
- `footnote: "f1"` — inline footnote marker (empty `text`, resolved in the `footnotes` array)
- absent — normal text

### Study Examples (BSB Interlinear, Headings & Strong's)

```bash
# Chapter section headings & cross-references (fetch in parallel with /api/text/bsb/...)
curl "https://api.cadencebible.org/api/study/bsb/gen/1"

# Verse word-span interlinear (aligned to word_timestamps word_index)
curl "https://api.cadencebible.org/api/study/bsb/jhn/3/16/interlinear"

# Strong's lexicon entry + paginated concordance occurrences
curl "https://api.cadencebible.org/api/study/strongs/G25?limit=20&offset=0"
curl "https://api.cadencebible.org/api/study/strongs/H7225?limit=20&offset=0"
```

### Search Examples (Full-Text FTS5)

```bash
# Multi-word search in default translation (bsb), exact phrase matches first then canonical order
curl "https://api.cadencebible.org/api/search?q=living+water"

# Paginated search in another translation (kjv or web)
curl "https://api.cadencebible.org/api/search?q=shepherd&version=kjv&limit=25&offset=0"
```

---

## Generating a Bible

See **[`docs/generation_playbook.md`](./docs/generation_playbook.md)** for the full step-by-step workflow.

**Quick start:**

```bash
# 1. Check ElevenLabs quota
bash scripts/check_quota.sh

# 2. Run full Bible (detach mode — safe to close terminal)
conda run -n bible-audio-api modal run --detach modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --concurrency-limit 25

# 3. After run completes — sync timestamps locally
mkdir -p /tmp/kjv_chapters
conda run -n bible-audio-api modal volume get bible-data kjv/marcus/chapters /tmp/kjv_chapters
conda run -n bible-audio-api python scripts/sync_timestamps.py \
  --chapters-dir /tmp/kjv_chapters/chapters \
  --db-path /tmp/kjv_timestamps.db

# 4. Push DB to Modal
conda run -n bible-audio-api modal volume rm bible-data /kjv/marcus/audio_timestamps.db
conda run -n bible-audio-api modal volume put bible-data /tmp/kjv_timestamps.db kjv/marcus/audio_timestamps.db

# 5. Import timestamps to Cloudflare D1
conda run -n bible-audio-api modal run modal/modal_import_d1.py \
  --version kjv --voice-alias marcus --clear-version
```

---

## Aligning Existing Audio (Human Recordings)

The same pipeline can ingest and word-align existing public-domain chapter recordings (e.g. from `openbible.com/audio/...` or any HTTP directory of MP3/WAV/M4A chapter files) using ElevenLabs Forced Alignment (`realign_only: true`, `include_announcement: false`).

```bash
# 1. Ingest & transcode remote chapter MP3s -> 96k mono AAC M4A on Modal
conda run -n bible-audio-api modal run --detach modal/modal_ingest_audio.py \
  --config configs/bsb_souer.json

# 2. Bulk forced-align all chapters + upload M4As to R2 (~0.37 credits/s, ~100K credits/Bible)
conda run -n bible-audio-api modal run --detach modal/modal_generate_elevenlabs.py \
  --config configs/bsb_souer.json

# 3–5. Same local SQLite sync + Modal upload + D1 import as above
#      (substituting bsb / souer)
```

For ad-hoc sources without a config file, pass `--source-url`, `--version`, and `--voice-alias` directly to `modal/modal_ingest_audio.py` (supports `BSB_01_Gen_001.mp3`, `_H`/`_G` narrator suffixes, `KJV_01_Gen_001.mp3`, or a custom `--filename-regex`).

---

## Available Configurations

| Config | Translation | Voice | Mode | Status |
|---|---|---|---|---|
| `configs/kjv_marcus.json` | KJV | Marcus | AI TTS | ✅ Live |
| `configs/web_marcus.json` | WEB | Marcus | AI TTS | ✅ Live |
| `configs/bsb_marcus.json` | BSB | Marcus | AI TTS | ✅ Live |
| `configs/bsb_souer.json` | BSB | Bob Souer | Human (Forced Alignment) | ✅ Live |

AI TTS voice settings: `stability: 0.5`, `similarity_boost: 0.60`

---

## Adding a Bible Translation

1. **Generate a `bible.db`** — the database needs a `verses` table with `book_id`, `chapter_num`, `verse_num`, and `text` columns. The [bible_parser_flutter](https://github.com/Omarzintan/bible_parser_flutter) desktop app is one way to generate this from a Bible XML file.

2. **Upload to Modal**
   ```bash
   conda run -n bible-audio-api modal run modal/modal_upload_data.py \
     --local-path data/asv/bible.db --remote-path asv/bible.db
   ```

3. **Create a config file**
   ```bash
   cp configs/web_marcus.json configs/asv_marcus.json
   # Set "bible_version": "asv" in the new file
   ```

4. **Run a pilot** (5 representative chapters) before the full run. The pilot will surface two translation-specific issues if they exist:
   - **Book ID mismatch** — a "no verses found" error means the new `bible.db` uses different book IDs than expected. Fix by adding the translation's ID map to `BOOK_IDS` in `src/books.py`.
   - **Text quirks** — flagged chapters with suspicious gaps usually indicate unusual punctuation (e.g. KJV uses `¶` and `:` as paragraph/sentence separators). Fix by updating `sanitize_verse_text` or `BOUNDARY_END` in `src/text_utils.py`.
   - Translations that omit traditional verses (e.g. BSB omits `jhn.5.4`) are handled automatically — timestamp refs always use the real `verse_num` values from `bible.db`.

   Once all pilot chapters pass with WER `0.000`, follow the full [generation playbook](./docs/generation_playbook.md).

---

## Modal Scripts

| Script | Purpose |
|---|---|
| `modal/modal_generate_elevenlabs.py` | Main pipeline — AI TTS synthesis or bulk forced alignment + R2 upload |
| `modal/modal_ingest_audio.py` | Download & transcode remote chapter audio (MP3/WAV → M4A) to Modal volume |
| `modal/modal_import_d1.py` | Import timestamps from Modal SQLite into Cloudflare D1 |
| `modal/modal_import_text_d1.py` | Import Bible text, segments, and footnotes into D1 |
| `modal/modal_import_study_d1.py` | Import BSB study data (headings, cross-refs, interlinear, Strong's) into D1 |
| `modal/modal_import_journeys.py` | Import reading journey data into D1 |
| `modal/modal_upload_data.py` | Upload local Bible DB files to Modal volume |
| `modal/modal_reupload_audio.py` | Re-upload specific chapters from Modal volume to R2 |
| `modal/modal_clear_audio.py` | Delete audio files from Modal volume |

---

## Repository Layout

```
bible-audio-api/
├── configs/          # Generation configs per translation/voice
├── docs/             # Generation playbook and supporting docs
├── modal/            # Modal cloud scripts
├── scripts/          # check_quota.sh, sync_timestamps.py, build_bsb_study_db.py
├── src/              # Core pipeline logic
│   ├── elevenlabs_pipeline.py
│   ├── pipeline_config.py
│   ├── database.py
│   ├── text_utils.py
│   ├── books.py
│   ├── r2_utils.py
│   ├── forced_alignment.py
│   ├── audio_ingest.py
│   ├── bible_ingestion.py
│   └── tts/elevenlabs.py
├── tests/            # test_elevenlabs_pipeline.py, test_bsb_study_etl.py, test_generate_journeys.py
└── worker/           # Cloudflare Worker (TypeScript)
    └── src/index.ts
```

---

## Setup

Works on any machine (Mac, Linux, Raspberry Pi). The heavy lifting runs in Modal's cloud — the local machine is just an orchestration client.

**1. Install system dependencies**
```bash
# macOS
brew install ffmpeg

# Linux / Raspberry Pi
sudo apt install ffmpeg
```

**2. Install Python dependencies**
```bash
pip install -r requirements.txt
```

**3. Configure environment**
```bash
cp .env.example .env
# Set ELEVENLABS_API_KEY
```

**4. Authenticate with Modal**
```bash
modal token new
```

**5. Modal secrets** — set once in your Modal account; all authenticated machines inherit them automatically:
- `elevenlabs` — ElevenLabs API key
- `r2-credentials` — Cloudflare R2 access key + secret
- `d1-credentials` — Cloudflare D1 API token + account ID

## Tests

```bash
python -m pytest tests/ -v
```
