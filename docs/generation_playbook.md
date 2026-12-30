# Bible Audio Generation Playbook

A step-by-step guide to generating a complete audio Bible using the ElevenLabs + Modal pipeline and publishing it to the API.

---

## Overview

Each full Bible generation produces:
- ~1,189 M4A audio files stored on a Modal volume and uploaded to Cloudflare R2
- Verse- and word-level timestamps stored in a local SQLite DB (synced to Cloudflare D1)
- A live REST API endpoint for audio streaming and timestamp queries

**Approximate cost**: ~3.8M characters per Bible  
**Approximate wall-clock time**: ~15–20 minutes at 25 concurrent containers (ElevenLabs Business/Scale)

---

## Prerequisites

- ElevenLabs account with a paid tier (check your plan's concurrent-request limit, e.g. 15 for `eleven_multilingual_v2` on Scale/Business)
- Modal account with two volumes: `bible-data` and `bible-audio`
- Cloudflare R2 bucket (`bible-audio`) and Worker deployed (`bible-audio-worker`)
- `bible-audio-api` conda environment
- Modal secrets: `elevenlabs` (API key), `r2-credentials`, `d1-credentials`
- A config file for the translation/voice (e.g. `configs/kjv_marcus.json`)
- A `bible.db` for the translation uploaded to Modal

---

## Step 0 — Check Quota

Before starting, confirm you have enough ElevenLabs credits:

```bash
bash scripts/check_quota.sh
```

A full Bible requires ~3.2M characters. Two Bibles require ~6.4M.

---

## Step 1 — (Optional) Run a Pilot

Before a full run, verify audio quality and pipeline correctness on 5 representative chapters:

```bash
# Genesis 1 — narrative
conda run -n bible-audio-api modal run modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --book gen --chapter 1

# Psalm 23 — poetry
conda run -n bible-audio-api modal run modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --book psa --chapter 23

# Proverbs 3 — wisdom
conda run -n bible-audio-api modal run modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --book pro --chapter 3

# Romans 8 — dense epistolary prose
conda run -n bible-audio-api modal run modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --book rom --chapter 8

# 1 Peter 1 — numbered book announcement test
conda run -n bible-audio-api modal run modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --book 1pe --chapter 1
```

Download and listen locally:

```bash
mkdir -p pilot_audio
conda run -n bible-audio-api modal volume get bible-audio m4a/kjv/marcus/gen/gen_1.m4a pilot_audio/gen_1.m4a
conda run -n bible-audio-api modal volume get bible-audio m4a/kjv/marcus/psa/psa_23.m4a pilot_audio/psa_23.m4a
conda run -n bible-audio-api modal volume get bible-audio m4a/kjv/marcus/pro/pro_3.m4a pilot_audio/pro_3.m4a
conda run -n bible-audio-api modal volume get bible-audio m4a/kjv/marcus/rom/rom_8.m4a pilot_audio/rom_8.m4a
conda run -n bible-audio-api modal volume get bible-audio m4a/kjv/marcus/1pe/1pe_1.m4a pilot_audio/1pe_1.m4a
```

Adjust `voice_settings` in the config if needed (e.g. `similarity_boost`) and re-run any chapter with `--force` to compare.

---

## Step 2 — Full Generation Run

Run the full Bible in detach mode so your terminal can close safely:

```bash
conda run -n bible-audio-api modal run --detach modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --concurrency-limit 25
```

Monitor progress from another terminal:

```bash
conda run -n bible-audio-api modal app logs <app-id>
```

Or watch the Modal dashboard at `https://modal.com/apps/support-6482/main`.

**What happens during the run:**
- Each chapter is synthesized via `convert_with_timestamps` (audio + word timestamps in one call)
- Audio is saved to the Modal `bible-audio` volume
- A per-chapter JSON backup is saved to the `bible-data` volume (`{version}/{voice}/chapters/{book}_{chapter}.json`)
- The chapter is uploaded to Cloudflare R2 (`audio/{version}/{voice}/{book}/{book}_{chapter}.m4a`)
- `skip_existing` skips chapters that already have audio + a JSON backup, so the run is fully restartable

> **Note**: Modal containers do NOT write to the shared SQLite DB during the run (see known issue below). The DB sync happens locally in Step 3.

---

## Step 3 — Post-Run: Local DB Sync

After the run completes, build the timestamps SQLite DB from the JSON backups locally.

**3a. Download JSON backups:**

```bash
mkdir -p /tmp/kjv_chapters
conda run -n bible-audio-api modal volume get bible-data kjv/marcus/chapters /tmp/kjv_chapters
```

> Always download into a fresh, empty directory. Reusing a directory from an earlier, partial download can leave you with a stale subset.

**3a-verify. Confirm the download is complete:**

```bash
conda run -n bible-audio-api modal volume ls bible-data kjv/marcus/chapters | grep -c '\.json$'
ls /tmp/kjv_chapters/chapters/*.json | wc -l
```

Both counts must match, and for a full Bible both should be **1189**. Do not continue if they differ. A KJV sync once ran on 1,134 of 1,189 JSONs, and the D1 import that followed silently lacked timestamps for 37 chapters even though their audio was in R2.

**3b. Run the sync script:**

```bash
conda run -n bible-audio-api python scripts/sync_timestamps.py \
  --chapters-dir /tmp/kjv_chapters/chapters \
  --db-path /tmp/kjv_timestamps.db
```

> For WEB, substitute `web_chapters` and `web_timestamps.db` accordingly.

**3c. Push the DB to Modal:**

```bash
# Delete any existing (possibly corrupted) DB first
conda run -n bible-audio-api modal volume rm bible-data /kjv/marcus/audio_timestamps.db

# Upload the freshly synced DB
conda run -n bible-audio-api modal volume put bible-data /tmp/kjv_timestamps.db kjv/marcus/audio_timestamps.db
```

---

## Step 4 — Import Timestamps to Cloudflare D1

Push verse and word timestamps from the Modal SQLite DB into D1 so the Worker API can serve them:

```bash
conda run -n bible-audio-api modal run modal/modal_import_d1.py \
  --version kjv --voice-alias marcus --clear-version
```

`--clear-version` deletes all timestamp rows for this `version`/`voice` before importing; rows from other versions/voices are untouched. **Always pass it when re-importing.** `INSERT OR REPLACE` only overwrites rows that share a `(version, voice, verse_ref, word_index)` key, so orphaned indices from an older indexing scheme survive otherwise — this once left every WEB verse with its first three words duplicated in the API. Note the version's timestamps are briefly absent from the API between the clear and the import completing.

---

## Step 5 — Verify the API

```bash
# Chapter metadata + timestamps
curl -s "https://api.cadencebible.org/api/chapters/kjv/gen/1/audio?voice=marcus" | python3 -m json.tool | head -20

# Audio stream
curl -s -o /dev/null -w "HTTP %{http_code} | %{content_type} | %{size_download} bytes" \
  "https://api.cadencebible.org/audio/kjv/marcus/gen/1"
```

Both should return HTTP 200 with valid data.

---

## Config Reference

| Field | Description |
|---|---|
| `bible_version` | `"kjv"`, `"web"`, or `"bsb"` — determines which bible.db to read and where audio is stored |
| `voice_alias` | Output namespace and storage path (e.g. `"marcus"`, `"souer"`) |
| `voice_id` | ElevenLabs voice ID (required for AI TTS; omit/null for `realign_only`) |
| `model_id` | ElevenLabs model (use `"eleven_multilingual_v2"` for AI TTS) |
| `voice_settings.stability` | `0.5` recommended — balances expressiveness and consistency |
| `voice_settings.similarity_boost` | `0.60` preferred — sounds natural without over-processing |
| `audio_source_url` | Optional HTTP directory listing URL for `modal_ingest_audio.py` (e.g. `"https://openbible.com/audio/souer/"`) |
| `audio_bitrate` | Target mono AAC bitrate for `modal_ingest_audio.py` (`"96k"` default) |
| `realign_only` | `true` — skip TTS synthesis and run ElevenLabs `/v1/forced-alignment` on existing `.m4a` files |
| `include_announcement` | `true` for TTS (prepends `"Genesis, Chapter 1."`); `false` for human recordings so natural spoken intros are skipped cleanly before verse 1 |
| `max_word_loss` | QA threshold for per-word forced alignment loss (`2.5` default; flags chapters with drifted/mismatched words) |
| `concurrency_limit` | Caps Modal containers via `update_autoscaler` — match to your ElevenLabs plan's concurrent-request limit (e.g. 15); `--concurrency-limit` overrides at runtime |
| `skip_existing` | `true` — makes both TTS and `realign_only` runs restartable without re-spending credits |
| `upload_to_r2` | `true` — uploads each chapter to R2 as it completes |
| `alignment_mode` | `"builtin"` (default) — timestamps included in TTS synthesis at no extra cost |
| `start_book` / `end_book` | Generation scope (e.g. `"gen"` → `"rev"` for a full Bible) |

---

## Aligning Existing Human Recordings

To onboard an existing public-domain Bible recording (e.g. Bob Souer's BSB on `openbible.com/audio/souer/`):

**Approximate cost**: `~0.37` ElevenLabs credits per audio second (`~100K` credits / `~$16.50` for an ~75-hour full Bible)  
**Approximate wall-clock time**: `~2–3` minutes to ingest/transcode + `~3–5` minutes to forced-align at 15 concurrent containers

1. **Create a config** (see `configs/bsb_souer.json`) with `realign_only: true`, `include_announcement: false`, `audio_source_url`, and `max_word_loss: 2.5`.
   - `include_announcement: false` sends only verse text to `/v1/forced-alignment` without modifying the audio file — ElevenLabs skips whatever intro or Psalm superscription precedes verse 1 and anchors `verse 1` `start_ms` on the first spoken verse word.
2. **Dry-run & pilot ingest** (e.g. James 1–5):
   ```bash
   conda run -n bible-audio-api modal run modal/modal_ingest_audio.py \
     --config configs/bsb_souer.json --dry-run

   conda run -n bible-audio-api modal run modal/modal_ingest_audio.py \
     --config configs/bsb_souer.json --book jas
   ```
3. **Pilot forced alignment + R2 upload:**
   ```bash
   conda run -n bible-audio-api modal run modal/modal_generate_elevenlabs.py \
     --config configs/bsb_souer.json --book jas
   ```
   Verify `WER: 0.000`, `high_loss_count: 0` in the chapter JSON backups, and clean playback at `https://api.cadencebible.org/audio/{version}/{voice}/{book}/{chapter}`.
4. **Full Bible run** (resumable — skips pilot chapters automatically):
   ```bash
   conda run -n bible-audio-api modal run --detach modal/modal_ingest_audio.py \
     --config configs/bsb_souer.json

   conda run -n bible-audio-api modal run --detach modal/modal_generate_elevenlabs.py \
     --config configs/bsb_souer.json
   ```
5. **Sync & publish:** Follow Steps 3–5 above (substituting the new `version` / `voice_alias`), then register the new voice in Cloudflare D1's `voices` (`is_ai = 0` for human narrators) and `version_voices` tables so `GET /api/catalog` exposes it.

---

## Known Issues and Fixes

**SQLite corruption under high concurrency**  
Modal containers do not write to the shared SQLite DB during generation. This is intentional — SQLite's file locking doesn't work correctly on Modal's distributed network volume at 25 concurrent writers. The JSON backup + post-run local sync is the workaround. See TODO in `src/elevenlabs_pipeline.py` for the long-term fix.

**KJV paragraph marks (`¶`)**  
The KJV database includes `¶` characters as paragraph separators. These are stripped in `sanitize_verse_text` before synthesis.

**KJV colon and em-dash as sentence boundaries**  
KJV uses `:` as a full sentence boundary (e.g. `"In the beginning God created the heaven and the earth:"`) and WEB uses `—` for parenthetical breaks. Both are included in `BOUNDARY_END` so the gap validator doesn't flag natural pauses after them.

**KJV book IDs**  
The KJV `bible.db` uses WEB-style short book IDs (`psa`, `exo`, `1pe`, etc.), not traditional long-form aliases. `src/books.py` maps these correctly.

**Translations that omit traditional verses (BSB)**  
BSB omits 16 traditional verses across 15 chapters (e.g. `jhn.5.4`, `mrk.9.44`, `act.8.37`). Timestamp refs always use the real `verse_num` values from `bible.db`, so references like `jhn.5.5` are not shifted. `check_chapter_completed` also validates the JSON backup's `verse_ref` list against the database, so any stale/pre-fix chapter backups are regenerated rather than silently skipped.

---

## Resuming an Interrupted Run

If a run crashes or times out midway, simply re-run the same command. Completed chapters (audio file + JSON backup both present) are automatically skipped:

```bash
conda run -n bible-audio-api modal run --detach modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --concurrency-limit 25
```

---

## Regenerating a Single Chapter

```bash
conda run -n bible-audio-api modal run modal/modal_generate_elevenlabs.py \
  --config configs/kjv_marcus.json --book psa --chapter 23 --force
```

After regenerating, re-run Steps 3–5 to sync the new timestamps to D1.

---

---

## Appendix: Legacy Chatterbox (GPU) Pipeline

> This pipeline is no longer the recommended approach. It is preserved here for reference only.

```bash
# 1. Generate
modal run modal/modal_generate_chatterbox.py \
  --start-book {start} --end-book {end} \
  --skip-existing \
  --no-use-turbo \
  --exaggeration 0.4 \
  --cfg-weight 0.75

# 2. Validate
modal run modal/modal_validate_tts.py::main --mode stt --stt-backend elevenlabs --llm-judge gpt4o --start-book {start} --end-book {end}

# 3. Handle skips
python scripts/faults_db.py rerun-skips

# 4. Auto-review
python scripts/faults_db.py auto-review --dry-run
python scripts/faults_db.py auto-review

# 5. Remediate
modal run modal/modal_remediate.py::main --dry-run
modal run modal/modal_remediate.py::main

# 5b. ElevenLabs fallback for stubborn chapters
modal run modal/modal_remediate.py::main --tts-backend elevenlabs --book {book} --chapter {chapter}

# 6. Confirm fixes
modal run modal/modal_validate_tts.py::rerun_remediated
```
