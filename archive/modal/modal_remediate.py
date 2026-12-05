"""
Modal-based remediation script — full chapter regeneration for faulty audio.

Reads verified faults from faults.db and re-generates faulty chapters by
delegating to the TTS generation pipeline (run_with_config), which handles
TTS synthesis, forced alignment, and timestamps DB update.
After successful remediation, marks each fault as 'remediated' in faults.db.

Decision tree (per chapter):
    [Future — MFA path]  If MFA-derived timestamps exist for this chapter,
                         use chunk-level surgical fix (precise, cheap).
                         See _remediate_chunk_level() stub below.
    [Current path]       Full chapter regeneration — always safe because it
                         does not rely on the potentially corrupt TTS timestamps
                         that triggered the fault in the first place.

Usage:
    # Dry run — shows which chapters would be regenerated, no audio changes
    modal run modal/modal_remediate.py --dry-run

    # Full remediation of all verified faults
    modal run modal/modal_remediate.py

    # Also include unreviewed (pending) faults — skips human review gate
    modal run modal/modal_remediate.py --include-pending

    # Filter by severity
    modal run modal/modal_remediate.py --min-severity major

    # One-off: target a single chapter directly (ignores DB status filter)
    modal run modal/modal_remediate.py --book mat --chapter 2
"""

import modal
import os
import sys
from datetime import datetime, timezone
from typing import List, Optional, Tuple

# ---------------------------------------------------------------------------
# Volumes (same as modal_generate_chatterbox.py)
# ---------------------------------------------------------------------------

data_volume = modal.Volume.from_name(
    "bible-data",        create_if_missing=True)
voices_volume = modal.Volume.from_name(
    "chatterbox-voices",  create_if_missing=True)
audio_volume = modal.Volume.from_name(
    "bible-audio",        create_if_missing=True)

VOLUME_DATA_PATH = "/vol/data"
VOLUME_VOICES_PATH = "/vol/voices"
VOLUME_AUDIO_PATH = "/vol/audio"

# ---------------------------------------------------------------------------
# Image (same as modal_generate_chatterbox.py)
# ---------------------------------------------------------------------------

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg")
    .pip_install_from_requirements("requirements.txt")
    .pip_install(
        "numpy>=1.24.0,<1.26.0",
        "chatterbox-tts==0.1.6",
        "peft==0.18.0",
        "torchaudio",
    )
    .add_local_dir("src", remote_path="/app/src")
    .add_local_file("apps/pipeline/tricycle_alignment.py", remote_path="/app/tricycle_alignment.py")
)

app = modal.App("bible-audio-remediate", image=image)

# ---------------------------------------------------------------------------
# MFA chunk-level path — helpers and stub (not yet active)
#
# These helpers will be used once MFA forced alignment is integrated.
# MFA derives timestamps from the audio itself (not the TTS provider), making
# them trustworthy for accurate cutting and splicing. Until then the full
# chapter regeneration path below is always used.
# ---------------------------------------------------------------------------


def _find_chunk_audio_bounds(
    chunk_start: int,
    chunk_end: int,
    word_rows: List[Tuple],
) -> Tuple[int, int]:
    """Map normalised text positions to audio ms using MFA word rows."""
    start_ms = end_ms = None
    char_count = 0
    for word, wstart, wend in word_rows:
        word_end = char_count + len(word)
        if start_ms is None and char_count >= chunk_start:
            start_ms = wstart
        if char_count < chunk_end <= word_end:
            end_ms = wend
            break
        if char_count >= chunk_end:
            end_ms = wend
            break
        char_count = word_end
    if start_ms is None and word_rows:
        start_ms = word_rows[0][1]
    if end_ms is None and word_rows:
        end_ms = word_rows[-1][2]
    return start_ms, end_ms


def _remediate_chunk_level(
    book_id: str,
    chapter: int,
    verse_texts: List[str],
    faulty_verse_nums: List[int],
    mfa_word_rows: List[Tuple],
    model,
    chapter_audio_path: str,
    chunk_size: int,
    dry_run: bool,
) -> dict:
    """
    [MFA path — NOT YET IMPLEMENTED]

    Surgical chunk-level fix using MFA-derived timestamps.

    When MFA is integrated this function will:
        1. Use mfa_word_rows to find the sentence-level chunks that cover the
           faulty verses (via find_faulty_chunks).
        2. Regenerate only those chunks with Chatterbox TTS.
        3. Splice them back into the chapter m4a in reverse order (end → start)
           to avoid cumulative timestamp drift.
        4. Re-run MFA alignment on the updated audio.
        5. Update DB timestamps.

    Prerequisites:
        - MFA must be run on the chapter audio first so mfa_word_rows contains
          audio-derived timestamps (not TTS provider timestamps).
        - The chapter audio file must not itself be the source of corruption —
          this path is only safe when the audio is intact but timestamps are wrong.
    """
    # TODO: implement once MFA alignment is integrated
    raise NotImplementedError(
        f"{book_id}.{chapter}: MFA chunk-level remediation not yet implemented. "
        "Use full chapter regeneration instead."
    )


# ---------------------------------------------------------------------------
# Core Modal function — one container per faulty chapter
# ---------------------------------------------------------------------------

@app.function(
    gpu="a10g",
    volumes={
        VOLUME_DATA_PATH:   data_volume,
        VOLUME_VOICES_PATH: voices_volume,
        VOLUME_AUDIO_PATH:  audio_volume,
    },
    secrets=[
        modal.Secret.from_name("hf-token"),
        modal.Secret.from_name("elevenlabs"),
    ],
    timeout=3600,
)
def remediate_chapter(
    book_id:           str,
    chapter:           int,
    # informational — full regen re-generates everything
    faulty_verse_refs: List[str],
    version:           str = "web",
    voice_alias:       str = "marcus",
    audio_prompt_path: Optional[str] = None,
    exaggeration:      float = 0.5,
    cfg_weight:        float = 0.5,
    dry_run:           bool = False,
    use_turbo:         bool = False,
    chunk_size:        int = 120,
    tts_backend:       str = "chatterbox",
    skip_audio:        bool = False,
) -> dict:
    """
    Remediate a faulty chapter by delegating fully to the TTS generation
    pipeline (same code path as initial generation), then updating fault status.

    The actual TTS, forced alignment, and timestamp DB update are all handled
    by run_with_config — so any changes to the generation pipeline are
    automatically picked up here without any drift.
    """
    import sqlite3

    os.chdir("/app")
    sys.path.insert(0, "/app")
    os.environ["BASE_DATA_PATH"] = VOLUME_DATA_PATH
    os.environ["AUDIO_STORAGE_PATH"] = VOLUME_AUDIO_PATH

    from tricycle_alignment import run_with_config

    print(f"📖 Remediating {book_id}.{chapter}  faults={faulty_verse_refs}")

    # --- 1. Verify chapter exists (needed for dry-run reporting too) ---
    db_path = os.path.join(VOLUME_DATA_PATH, version,
                           voice_alias, "audio_timestamps.db")
    if not os.path.exists(db_path):
        return {"status": "skipped", "book_id": book_id, "chapter": chapter,
                "reason": f"DB not found: {db_path}"}

    conn = sqlite3.connect(db_path)
    file_path_row = conn.execute(
        "SELECT file_path FROM verse_timestamps WHERE verse_ref LIKE ? LIMIT 1",
        (f"{book_id}.{chapter}.%",),
    ).fetchone()
    conn.close()

    if not file_path_row:
        return {"status": "skipped", "book_id": book_id, "chapter": chapter,
                "reason": "no verse_timestamps rows found in DB"}

    raw_file_path = file_path_row[0]
    chapter_audio_path = os.path.join(VOLUME_AUDIO_PATH, raw_file_path)
    if not os.path.exists(chapter_audio_path):
        stripped = raw_file_path.replace(f"/{voice_alias}/", "/")
        chapter_audio_path = os.path.join(VOLUME_AUDIO_PATH, stripped)
    if not os.path.exists(chapter_audio_path):
        return {"status": "skipped", "book_id": book_id, "chapter": chapter,
                "reason": f"audio not found: {chapter_audio_path}"}

    if dry_run:
        action = "re-align (skip audio)" if skip_audio else "regenerate"
        print(f"  ℹ️  Dry run — would {action} {book_id}.{chapter} "
              f"(audio={chapter_audio_path})")
        return {"status": "dry_run", "book_id": book_id, "chapter": chapter}

    # --- 2. Run via the TTS pipeline (regen or alignment-only) ---
    resolved_prompt = audio_prompt_path or os.path.join(
        VOLUME_VOICES_PATH, "Marcus.wav")
    config = {
        "book":                         book_id,
        "chapters":                     [chapter],
        "bible_version":                version,
        "tts_backend":                  tts_backend,
        "voice_alias":                  voice_alias,
        "chatterbox_audio_prompt_path": resolved_prompt,
        "chatterbox_exaggeration":      exaggeration,
        "chatterbox_cfg_weight":        cfg_weight,
        "chatterbox_device":            "cuda",
        "skip_alignment":               False,
        "force_realignment":            True,
        "chatterbox_use_turbo":         use_turbo,
        "chatterbox_chunk_size":        chunk_size,
        "skip_existing":                False,
        "regenerate_existing_audio":    not skip_audio,
        "parallel_processing":          False,
        "max_concurrent":               1,
    }
    action = "re-aligning" if skip_audio else "regenerating"
    print(f"  🎙️  {action.capitalize()} {book_id}.{chapter}...")
    try:
        run_with_config(config)
    except Exception as exc:
        return {"status": "failed", "book_id": book_id, "chapter": chapter,
                "reason": str(exc)}

    audio_volume.commit()
    data_volume.commit()

    print(f"  ✅ {book_id}.{chapter} remediated")
    return {
        "status":  "success",
        "book_id": book_id,
        "chapter": chapter,
    }


# ---------------------------------------------------------------------------
# Data upload entrypoint
# ---------------------------------------------------------------------------

@app.local_entrypoint()
def upload_data(
    version:     str = "web",
    voice_alias: str = "marcus",
):
    """
    Upload the local timestamps DB and bible text DB to the Modal data volume.

    Usage:
        modal run modal/modal_remediate.py::upload_data
        modal run modal/modal_remediate.py::upload_data --version web --voice-alias marcus
    """
    timestamps_db = os.path.join(
        "data", version, voice_alias, "audio_timestamps.db")
    bible_db = os.path.join("data", version, "bible.db")

    for local_path, remote_path in [
        (timestamps_db, f"{version}/{voice_alias}/audio_timestamps.db"),
        (bible_db,      f"{version}/bible.db"),
    ]:
        if not os.path.exists(local_path):
            print(f"❌ Not found locally: {local_path}")
            continue
        size_mb = os.path.getsize(local_path) / 1_048_576
        print(
            f"⬆️  Uploading {local_path}  ({size_mb:.1f} MB) → {remote_path}")
        with data_volume.batch_upload(force=True) as batch:
            batch.put_file(local_path, remote_path)

    print("✅ Upload complete. Data volume is ready for remediation.")


# ---------------------------------------------------------------------------
# Local entrypoint
# ---------------------------------------------------------------------------

_SEVERITY_ORDER = {"critical": 3, "major": 2, "minor": 1}


@app.local_entrypoint()
def main(
    faults_db:         str = "faults.db",
    version:           str = "web",
    voice_alias:       str = "marcus",
    audio_prompt_path: Optional[str] = None,
    exaggeration:      float = 0.5,
    cfg_weight:        float = 0.5,
    min_severity:      str = "minor",    # minor | major | critical
    include_pending:   bool = False,     # also remediate unreviewed faults
    dry_run:           bool = False,
    use_turbo:         bool = False,
    chunk_size:        int = 120,
    tts_backend:       str = "chatterbox",
    skip_audio:        bool = False,     # only re-run forced alignment
    limit:             int = 0,          # 0 = no limit
    # one-off: target a specific chapter
    book:              Optional[str] = None,
    chapter:           Optional[int] = None,   # one-off: requires --book
):
    """
    Read verified faults from faults.db and fan out one Modal container per
    faulty chapter for full regeneration.

    Fault selection:
        By default only 'verified' faults (human-reviewed) are remediated.
        Use --include-pending to also include unreviewed faults.
        Use --book / --chapter for a targeted one-off fix (bypasses status filter).

    After each successful remediation the fault row is marked 'remediated'
    in faults.db so it won't be re-queued on the next run.
    """
    sys.path.insert(0, os.path.join(
        os.path.dirname(__file__), "..", "scripts"))
    import faults_db as fdb

    if book and not chapter:
        print(f"❌ --chapter is required when --book is specified.")
        return

    if not os.path.exists(faults_db):
        print(f"❌ faults.db not found at '{faults_db}'. Run validation first.")
        return

    min_level = _SEVERITY_ORDER.get(min_severity, 1)

    # --- Build the target list ---
    if book and chapter:
        # One-off mode: target a specific chapter regardless of DB status
        targets = [{"book": book, "chapter": chapter, "verse_refs": []}]
        print(f"\n🔧 One-off remediation: {book}.{chapter}")
    else:
        # Batch mode: read from faults.db
        statuses = ["verified"]
        if include_pending:
            statuses.append("pending")

        rows = fdb.query_faults(faults_db, statuses)

        # Group by chapter, filter by severity
        chapters_map: dict = {}
        for row in rows:
            if _SEVERITY_ORDER.get(row["severity"], 1) < min_level:
                continue
            key = f"{row['book']}.{row['chapter']}"
            if key not in chapters_map:
                chapters_map[key] = {
                    "book":       row["book"],
                    "chapter":    row["chapter"],
                    "verse_refs": [],
                }
            chapters_map[key]["verse_refs"].append(row["verse_ref"])

        targets = list(chapters_map.values())

    if not targets:
        print(f"✅ No faults to remediate "
              f"(status={'verified+pending' if include_pending else 'verified'}, "
              f"severity>={min_severity}).")
        return

    if limit > 0:
        targets = targets[:limit]

    print(f"\n🔧 Bible Audio Remediation")
    print(f"   Faults DB    : {faults_db}")
    print(f"   Version      : {version}  voice={voice_alias}")
    print(f"   Chapters     : {len(targets)}"
          f"{f'  (limit={limit})' if limit else ''}")
    print(f"   Min severity : {min_severity}")
    print(
        f"   Include      : {'verified+pending' if include_pending else 'verified only'}")
    print(f"   Dry run      : {dry_run}\n")

    tasks = [
        (
            t["book"],
            t["chapter"],
            t["verse_refs"],
            version,
            voice_alias,
            audio_prompt_path,
            exaggeration,
            cfg_weight,
            dry_run,
            use_turbo,
            chunk_size,
            tts_backend,
            skip_audio,
        )
        for t in targets
    ]

    results = list(remediate_chapter.starmap(tasks, return_exceptions=True))

    exceptions = [r for r in results if isinstance(r, Exception)]
    results_ok = [r for r in results if not isinstance(r, Exception)]
    succeeded = [r for r in results_ok if r["status"] == "success"]
    failed = [r for r in results_ok if r["status"] == "failed"] + [
        {"book_id": "?", "chapter": "?", "reason": str(e)} for e in exceptions
    ]
    skipped = [r for r in results_ok if r["status"] in ("skipped", "dry_run")]

    # Mark successful remediations in faults.db
    if succeeded:
        run_note = f"remediated {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
        one_off_statuses = ["verified", "pending"]
        effective_statuses = statuses if not (
            book and chapter) else one_off_statuses
        for r in succeeded:
            fdb.mark_chapter_remediated(
                faults_db, r["book_id"], r["chapter"], run_note, effective_statuses)
        print(
            f"💾 Marked {len(succeeded)} chapter(s) as 'remediated' in {faults_db}")

    print(f"\n{'=' * 50}")
    print(f"✅ Succeeded : {len(succeeded)}")
    print(f"⏭️  Skipped   : {len(skipped)}")
    if skipped:
        reasons: dict = {}
        for r in skipped:
            reason = r.get("reason", "dry_run")
            reasons[reason] = reasons.get(reason, 0) + 1
        for reason, count in sorted(reasons.items(), key=lambda x: -x[1]):
            print(f"   ({count}x) {reason}")
    if failed:
        print(f"❌ Failed    : {len(failed)}")
        for r in failed:
            print(f"   {r.get('book_id','?')}.{r.get('chapter','?')}: "
                  f"{r.get('reason','?')}")
    print(f"{'=' * 50}\n")
