# Bible Audio Generation Playbook

A systematic guide to generating, validating, and remediating audio for the entire Bible using the Modal pipeline.

For the full workflow commands see the [Modal Pipeline section in README](../README.md#audio-generation-modal-gpu).  
For book IDs and groupings see [Bible Book Groups](./bible_book_groups.md).

---

## Ultra-Lean ElevenLabs Pipeline (Recommended)

Production generation runs directly via ElevenLabs TTS and forced alignment on lightweight Modal CPU containers with config files.

```bash
# 1. Preview chapters to generate (dry run)
modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --start-book {start} --end-book {end} --dry-run

# 2. Run generation (saves to Modal volume)
modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --start-book {start} --end-book {end}

# 2b. Run generation AND upload directly to Cloudflare R2
modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --start-book {start} --end-book {end} --upload-r2

# 3. Targeted chapter regeneration (if needed)
modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --book {book} --chapter {chapter} --force

# 4. Re-align only (reuse audio, free of TTS cost)
modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --book {book} --chapter {chapter} --realign-only
```

---

## Legacy Chatterbox (GPU) Pipeline (Archived)

Replace `{start}` and `{end}` with the book IDs for the group you are working on.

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

# ── repeat steps 3–6 until no verified faults remain ────────

# 3. Handle skips
python scripts/faults_db.py rerun-skips

# 4. Auto-review (dry-run first to audit decisions, then commit)
python scripts/faults_db.py auto-review --dry-run
python scripts/faults_db.py auto-review
# If any faults were skipped or stuck, handle them manually:
python scripts/faults_db.py review --min-severity minor

# 5. Remediate
modal run modal/modal_remediate.py::main --dry-run
modal run modal/modal_remediate.py::main

# 5b. [If Chatterbox keeps failing after multiple remediations] fallback to ElevenLabs
#     Run per-chapter (one-off):
modal run modal/modal_remediate.py::main --tts-backend elevenlabs --book {book} --chapter {chapter}
#     Or batch (all verified faults):
modal run modal/modal_remediate.py::main --tts-backend elevenlabs

# 6. Confirm fixes
modal run modal/modal_validate_tts.py::rerun_remediated

# ─────────────────────────────────────────────────────────────
```

> Steps 3–6 operate on all pending/verified faults in `faults.db`. Working one group at a time means they will naturally only affect the current group.

---

## Progress

### Old Testament

| Group | Books | Generated | Validated | Faults resolved |
|-------|-------|:---------:|:---------:|:---------------:|
| [Pentateuch](./bible_book_groups.md#pentateuch-5-books) | `gen` → `deu` | - [x] | - [x] | - [x] |
| [Historical Books](./bible_book_groups.md#historical-books-12-books) | `jos` → `est` | - [x] | - [x] | - [x] |
| [Wisdom & Poetry](./bible_book_groups.md#wisdom--poetry-5-books) | `job` → `sng` | - [x] | - [x] | - [x] |
| [Major Prophets](./bible_book_groups.md#major-prophets-5-books) | `isa` → `dan` | - [x] | - [x] | - [x] |
| [Minor Prophets](./bible_book_groups.md#minor-prophets-12-books) | `hos` → `mal` | - [x] | - [x] | - [x] |

### New Testament

| Group | Books | Generated | Validated | Faults resolved |
|-------|-------|:---------:|:---------:|:---------------:|
| [Gospels](./bible_book_groups.md#gospels-4-books) | `mat` → `jhn` | - [x] | - [x] | - [x] |
| [Historical Narrative](./bible_book_groups.md#historical-narrative-1-book) | `act` | - [x] | - [x] | - [x] |
| [Pauline Epistles](./bible_book_groups.md#pauline-epistles-13-books) | `rom` → `phm` | - [x] | - [x] | - [x] |
| [General Epistles](./bible_book_groups.md#general-epistles-8-books) | `heb` → `jud` | - [x] | - [x] | - [x] |
| [Revelation](./bible_book_groups.md#revelation-1-book) | `rev` | - [x] | - [x] | - [x] |
