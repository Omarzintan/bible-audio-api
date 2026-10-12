# Implementation Plan: Ultra-Lean ElevenLabs Generation Pipeline

## 1. Overview & Motivation

Through testing and quality validation, ElevenLabs has proven to produce superior audio quality and natural cadence compared to open-source autoregressive models (like Chatterbox). 

The goal of this initiative is to build a streamlined, declarative, config-driven generation pipeline tailored specifically for ElevenLabs on Modal. This pipeline:
- Replaces heavy GPU containers, 120-character sentence chunking, and complex hallucination workarounds with a clean, fast CPU runner.
- Eliminates external fault tracking infrastructure (`faults.db`, LLM judges, staged triage ceremonies) in favor of **self-contained, inline validation** right inside the chapter worker.
- Preserves battle-tested text parsing, forced alignment, and database schemas.

---

## 2. Architecture & Design Principles

```
┌────────────────────────┐
│ Config: configs/*.json │
└───────────┬────────────┘
            │
            ▼
┌────────────────────────┐
│  modal/modal_generate_ │
│     elevenlabs.py      │
└───────────┬────────────┘
            │ (maps chapter tasks with concurrency_limit)
            ▼
┌────────────────────────────────────────────────────────┐
│  Chapter Worker (CPU Container):                       │
│   1. Read verses from /vol/data/{version}/bible.db     │
│   2. Synthesize audio via ElevenLabs TTS API           │
│   3. Align via ElevenLabs Forced Alignment             │
│   4. Map timestamps to verse boundaries                │
│   5. Inline Validation (WER check, 0ms words, gaps)    │
│      ├── If clean: write M4A & timestamps to DB        │
│      └── If anomalies: auto-retry or report in summary │
└────────────────────────────────────────────────────────┘
```

### Key Principles:
1. **Declarative Configuration**: All generation parameters (translation, voice ID, voice alias, model, concurrency, book range) live in dedicated JSON/YAML configs.
2. **Lean Cloud Footprint**: Runs on lightweight Python 3.10 CPU containers (~2s cold start vs ~45s for A10G GPUs).
3. **Strict Concurrency Control**: Controlled via Modal's `concurrency_limit` parameter to match ElevenLabs plan tiers and prevent HTTP 429 rate limits.
4. **Resilient & Granular**: Operates at the individual chapter level rather than monolithic book loops. If interrupted, `skip_existing` ensures zero duplicate API calls.
5. **Self-Contained Inline Validation**: Verification occurs in-memory at generation time (checking verse coverage, 0ms durations, and word error rates). No separate faults database or review queues.
6. **Full Canonical Output**: Produces a single canonical `.m4a` file per chapter (stitching parts cleanly only for rare chapters exceeding 10,000 characters).

---

## 3. Reusable Components vs. Deprecated Logic

### Components Reused As-Is:
- **`src/bible_ingestion.py` / `src/database.py`**:
  - Reading verse text and chapter metadata from `bible.db`.
  - SQLite schema (`verse_timestamps`, `word_timestamps`) and DB helper functions.
- **`src/forced_alignment.py`**:
  - `_blocking_get_forced_alignment`: ElevenLabs forced alignment API call.
  - `create_verse_timestamps`: Word-to-verse boundary mapping algorithm.
- **Storage Layout (`src/config.py`)**:
  - Audio output: `audio/m4a/{version}/{voice_alias}/{book}/{book}_{chapter}.m4a`.
  - Timestamp DB: `data/{version}/{voice_alias}/audio_timestamps.db`.

### Components Eliminated / Deprecated:
- **No GPU Images**: Eliminated CUDA 12.1, PyTorch, torchaudio, and fragile `peft`/`numpy` version constraints.
- **No Micro-Chunking**: Removed 120-character splitting, newline injections, and chunk audio concatenation.
- **No Text Sanitization Hacks**: Eliminated title-casing of all-caps names (e.g. `YAHWEH` -> `Yahweh`).
- **No Faults DB & Review Ceremonies**: Bypasses `faults.db`, review policies (`review_policy.txt`), and manual triage queues.
- **No LLM Judge in the Critical Path**: GPT-4o / Gemini judge calls are not needed for standard generation.
- **No Book-Level Monoliths**: Eliminated 6-hour timeout book jobs on Modal.

---

## 4. Self-Contained Validation & Rerun Flow

### Inline Validation Checks:
Immediately after forced alignment generates verse and word timestamps:
1. **Verse Coverage**: Confirms all expected verses for the chapter are accounted for.
2. **0ms Words Check**: Detects unaligned word placeholders (words with `end_ms == start_ms`).
3. **Suspicious Silence Gaps**: Flags unexpected intra-verse gaps (>600ms) outside punctuation.
4. **Text Match / Low WER**: Verifies alignment text matches canonical verse text (WER < 2%).

### Handling Failures & Reruns:
- If an inline check fails:
  - Worker logs a clear warning and marks the chapter status as `flagged` (with the reason) in the run output.
- Simple rerun commands (no state transitions needed):
  ```bash
  # Regenerate a single chapter from scratch (new audio + alignment):
  modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --book mat --chapter 5 --force

  # Re-run forced alignment only (free, reuses existing M4A audio):
  modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --book mat --chapter 5 --realign-only
  ```

---

## 5. Phased Implementation Steps

### Phase 1: Git Branch & Configuration Modeling
- [ ] Create and check out git branch `feature/elevenlabs-pipeline`.
- [ ] Define `GenerationConfig` and `ElevenLabsVoiceSettings` schema in `src/pipeline_config.py` using Pydantic.
- [ ] Support loading configs from JSON with CLI overrides (`--start-book`, `--end-book`, `--dry-run`, `--skip-existing`, `--force`, `--realign-only`).
- [ ] Create initial config file: `configs/web_marcus.json`.

### Phase 2: Chapter Worker Core Logic
- [ ] Implement `is_chapter_complete(book_id, chapter_num, version, voice_alias)` to verify existing M4A and verse row counts.
- [ ] Implement audio synthesis handler:
  - Standard chapter synthesis (<10,000 chars) -> MP3 -> export M4A via `pydub`.
  - Long chapter handler (>10,000 chars) -> synthesize parts on verse boundaries -> stitch into single M4A.
- [ ] Implement inline validation logic (`validate_chapter_alignment`).
- [ ] Connect forced alignment and persist timestamps to SQLite database upon passing validation.

### Phase 3: Modal Orchestration (`modal/modal_generate_elevenlabs.py`)
- [ ] Define lightweight CPU Modal image (`debian_slim` + `ffmpeg` + `elevenlabs` + `pydub` + `sqlalchemy`).
- [ ] Configure volume mounts: `bible-data` (`/vol/data`) and `bible-audio` (`/vol/audio`).
- [ ] Attach `elevenlabs` secret (`ELEVENLABS_API_KEY`).
- [ ] Define `@app.function` for chapter generation with dynamic `concurrency_limit`.
- [ ] Define `@app.local_entrypoint` accepting `--config` and execution flags.
- [ ] Fan out chapter tasks using `.starmap()` across the selected book range.
- [ ] Print concise run summary (completed, skipped, flagged/failed).

### Phase 4: Testing & Verification
- [ ] Test `--dry-run` to verify task discovery and completion checking across books.
- [ ] End-to-end smoke test on a short chapter (e.g., James 1 or Philemon 1).
- [ ] Verify generated `.m4a` playback and inspect `verse_timestamps` / `word_timestamps` entries in SQLite.
- [ ] Verify inline validation properly flags or passes the chapter.
- [ ] Test long chapter edge case (e.g., Matthew 26) to ensure character threshold and audio stitching work seamlessly.

### Phase 5: Documentation & Playbook
- [ ] Document CLI commands and config templates in `docs/generation_playbook.md` or a new guide.
- [ ] Document concurrency settings based on ElevenLabs account tiers.
