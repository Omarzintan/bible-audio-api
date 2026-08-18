# R2 + Cloudflare Worker Migration

Move audio storage from PythonAnywhere to Cloudflare R2 and replace the Flask audio-serving layer with a Cloudflare Worker.

---

## Status

| Step | Status |
|------|--------|
| R2 bucket created, 1,193 M4A files uploaded | ✅ Done |
| D1 database created, 31,103 verse + 750,379 word timestamps imported | ✅ Done |
| Cloudflare Worker deployed at `https://bible-audio-worker.bible-audio-api.workers.dev` | ✅ Done |
| Multi-version D1 schema (version + voice columns) | ⏳ Pending |
| Cut over from PythonAnywhere audio serving | ⏳ Pending |

---

## Goals

- Eliminate PythonAnywhere storage costs (audio files are large)
- Zero egress fees via Cloudflare R2
- Thin, fast API layer via Cloudflare Worker (TypeScript)
- PythonAnywhere retained only for endpoints the Worker can't serve (journeys, schedules, search) — or eliminated entirely

---

## Architecture

```
Client
  │
  ▼
Cloudflare Worker (TypeScript)
  ├── Auth (API key validation)
  ├── GET /verses/{version}/{book}/{chapter}/{verse_range}/info
  │     └── Query Cloudflare D1 → return timestamps + R2 audio URL
  ├── GET /verses/{version}/{book}/{chapter}/{verse_range}/stream
  │     └── Query D1 → return chapter R2 URL + verse seek positions
  └── GET /chapters/{version}/{book}/{chapter}/audio
        └── Presigned R2 URL redirect

Cloudflare R2
  └── audio/{version}/{voice}/{book}/{book}_{chapter}.m4a

Cloudflare D1 (SQLite)
  ├── verse_timestamps  (verse_ref, start_ms, end_ms, file_path)
  └── word_timestamps   (verse_ref, word, start_ms, end_ms, word_index)
```

**Audio playback**: The client receives a chapter M4A URL and verse seek positions (`start_ms`, `end_ms`). It seeks within the chapter file client-side — no server-side audio slicing needed.

---

## What Changes

### Generation pipeline (this repo)

After generation, add an upload step to push M4A files from the Modal volume to R2:

```
modal run modal/modal_generate_chatterbox.py   # unchanged
  └─ new: modal run modal/modal_upload_r2.py   # upload generated audio to R2
```

The timestamps DB (`audio_timestamps.db`) also needs to be exported to D1 after each generation run.

### API layer (new repo: `bible-audio-worker`)

A new Cloudflare Worker repo in TypeScript replaces the audio-serving parts of `flask_api.py`. Non-audio endpoints (journeys, schedules, word search) can stay on PythonAnywhere or be migrated later.

---

## Implementation Steps

### Step 1 — Set up Cloudflare R2 bucket

1. Create R2 bucket: `bible-audio`
2. Configure custom domain (e.g. `audio.bible-audio.com`) for public access
3. Decide on access model:
   - **Public bucket**: R2 serves files directly, Worker just returns the URL
   - **Private bucket**: Worker generates presigned URLs (better for auth control)

### Step 2 — Upload audio to R2

Upload all chapter M4As from the Modal volume to R2.

Path structure mirrors the current Modal volume:
```
audio/{version}/{voice_alias}/{book}/{book}_{chapter}.m4a
```

Write `modal/modal_upload_r2.py` — reads from the Modal `bible-audio` volume and uploads to R2 using the S3-compatible API:

```python
import boto3

r2 = boto3.client(
    "s3",
    endpoint_url=f"https://{ACCOUNT_ID}.r2.cloudflarestorage.com",
    aws_access_key_id=R2_ACCESS_KEY_ID,
    aws_secret_access_key=R2_SECRET_ACCESS_KEY,
)
```

R2 is S3-compatible so `boto3` works out of the box.

### Step 3 — Migrate timestamps to D1

1. Create a D1 database: `bible-audio-timestamps`
2. Use `modal/modal_import_d1.py` to read `audio_timestamps.db` from the Modal volume and batch-insert into D1 via the Cloudflare REST API:
   ```bash
   modal run modal/modal_import_d1.py --dry-run   # verify row counts
   modal run modal/modal_import_d1.py             # real import
   ```

> **Note:** `wrangler d1 import` was attempted but is not supported by the CLI. The Modal REST API approach is the correct method. `wrangler d1 import` also cannot handle the 145MB DB size.

This is a one-time bulk operation done after the full Bible generation is complete.

### Step 4 — Build the Cloudflare Worker

Create a new repo `bible-audio-worker`. Key endpoints to implement:

**`GET /verses/{version}/{book}/{chapter}/{verse_range}/info`**
- Query D1 for `verse_timestamps` and optionally `word_timestamps`
- Construct the R2 audio URL from route params directly — do **not** use the `file_path` column from D1, as it contains local paths with a different format (`audio/m4a/web/marcus/jhn/jhn_3.m4a`) vs the R2 key structure. Derive the key as:
  ```ts
  const r2Key = `audio/${version}/${voice}/${book}/${book}_${chapter}.m4a`
  const audioUrl = `https://audio.bible-audio.com/${r2Key}`
  ```
- Return timestamps + constructed R2 audio URL

**`GET /verses/{version}/{book}/{chapter}/{verse_range}/stream`**
- Same as `/info` but response shaped for client-side audio seeking:
  ```json
  {
    "url": "https://audio.bible-audio.com/audio/web/marcus/jhn/jhn_3.m4a",
    "start_ms": 45200,
    "end_ms": 52800,
    "verses": [...]
  }
  ```

**Auth**: Validate `X-API-KEY` header against a secret stored in Worker environment variables.

**Serving audio from R2 in the Worker**: Do not use boto3 presigned URLs for client access — that is only for the upload side (Modal → R2). In the Worker, use either:
- **Public bucket**: Return the public R2 URL directly (simplest)
- **Private bucket**: Use the R2 binding to stream — `const obj = await env.R2.get(key)` — or generate a short-lived URL via `env.R2.createSignedUrl(key, { expiresIn: 3600 })`

### Step 5 — Test in parallel

Run the Worker and the existing Flask API side by side. Point a test client at the Worker and validate responses match.

### Step 6 — Cut over

Update DNS / client configuration to point to the Worker. Decommission audio files on PythonAnywhere.

---

## R2 Cost Estimate

| | Amount | Cost |
|---|---|---|
| Storage (~9 GB) | Within 10 GB free tier | **$0/month** |
| Egress | Free always | **$0** |
| Class B reads (serves) | 10M free/month | **$0** at current scale |
| D1 reads | 5M free/month | **$0** at current scale |

---

## New Modal Script Needed

`modal/modal_upload_r2.py` — runs after generation to sync the Modal volume to R2:

```
modal run modal/modal_upload_r2.py                          # full sync
modal run modal/modal_upload_r2.py --start-book mat         # NT only
modal run modal/modal_upload_r2.py --book jhn --chapter 3   # single chapter
```

Requires `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` as Modal secrets.

---

## Updated Generation Playbook (current state)

```bash
# 1. Generate + validate + remediate (unchanged)
# ...

# Once the full Bible is done — bulk upload to R2 and D1:

# 2. Upload audio to R2
modal run modal/modal_upload_r2.py

# 3. Import timestamps into D1 via Modal REST API
modal run modal/modal_import_d1.py --dry-run   # verify first
modal run modal/modal_import_d1.py

# 4. Redeploy Worker (only needed if Worker code changed)
cd worker && wrangler deploy
```

---

## Endpoints Staying on PythonAnywhere (for now)

These are non-audio endpoints not worth migrating immediately:

- `GET /api/v1/schedule/{commitment}` — Bible reading schedule plans
- `GET /api/v1/journeys/{journey_id}/day/{day}` — Journey day data
- `GET /api/words/search/{term}` — Word search (hits SQLite directly)

These can be migrated to the Worker + D1 later or kept on PythonAnywhere indefinitely since they have no storage cost.

---

## Pending: Multi-version D1 Schema

The current D1 schema has no `version` or `voice` column. This means D1 can only hold timestamps for one version/voice at a time — importing a second voice would overwrite existing rows (the `verse_ref` column is `UNIQUE`).

### Changes required

**1. D1 schema** — drop and recreate with composite uniqueness:
```sql
CREATE TABLE verse_timestamps (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    version   TEXT    NOT NULL,
    voice     TEXT    NOT NULL,
    verse_ref TEXT    NOT NULL,
    start_ms  INTEGER NOT NULL,
    end_ms    INTEGER NOT NULL,
    UNIQUE (version, voice, verse_ref)
);
CREATE TABLE word_timestamps (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    version    TEXT    NOT NULL,
    voice      TEXT    NOT NULL,
    verse_ref  TEXT    NOT NULL,
    word       TEXT    NOT NULL,
    start_ms   INTEGER NOT NULL,
    end_ms     INTEGER NOT NULL,
    word_index INTEGER
);
CREATE INDEX idx_verse_version ON verse_timestamps (version, voice, verse_ref);
CREATE INDEX idx_word_version  ON word_timestamps  (version, voice, verse_ref);
```

**2. `modal/modal_import_d1.py`** — add `version` and `voice` to the column list and row data.

**3. `worker/src/index.ts`** — add `AND version = ? AND voice = ?` to all D1 queries. The `version` comes from the URL path; `voice` from the `?voice=` query param (default: `marcus`).

**4. Generation pipeline** — add `version` and `voice` columns to the local `audio_timestamps.db` schema (`src/database.py`) so the source DB stays in sync.

### Migration plan

1. Update schema SQL in `modal_import_d1.py`
2. Update column lists in `modal_import_d1.py`
3. Update D1 queries in `worker/src/index.ts`
4. Add columns to `src/database.py` (generation pipeline)
5. Drop D1 tables and re-run import: `modal run modal/modal_import_d1.py`
6. Redeploy Worker: `cd worker && wrangler deploy`

### Storage note

The composite index keeps query performance constant regardless of how many versions are in the table. The practical limit is D1 free tier storage (500MB). With 3-4 voice/version combinations (~70MB each) you would need the Workers Paid plan ($5/month, 10GB limit).
