"""
Modal-based remediation script — full chapter regeneration for faulty audio.

Reads verified faults from faults.db, re-generates entire chapters from scratch
using Chatterbox TTS, re-runs forced alignment, and updates the timestamps DB.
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
import re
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


def _normalize_text(text: str) -> str:
    """Remove spaces (except inside parentheses) — matches forced_alignment._normalize_text."""
    text = " ".join(text.split())
    result, in_parens = "", False
    for char in text:
        if char == "(":
            in_parens = True
            result += char
        elif char == ")":
            in_parens = False
            result += char
        elif char == " ":
            if in_parens:
                result += char
        else:
            result += char
    return result


def _chunk_text(text: str, chunk_size: int = 200) -> List[str]:
    """Split text into sentence-level chunks — matches ChatterboxTTS._chunk_text."""
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    chunks, current = [], ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= chunk_size:
            current = current + "\n" + sentence
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    return chunks or [text]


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
    exaggeration:      float = 0.4,
    cfg_weight:        float = 0.75,
    dry_run:           bool = False,
    use_turbo:         bool = False,
    chunk_size:        int = 120,
) -> dict:
    """
    Remediate a faulty chapter.

    Decision tree:
        1. [Future — MFA path] If MFA-derived timestamps exist for this chapter,
           delegate to _remediate_chunk_level() for a surgical chunk-level fix.
           Activate by uncommenting the MFA block below once integration is done.

        2. [Current path] Full chapter regeneration:
               re-generate all verses with Chatterbox TTS
               → concatenate audio
               → forced alignment
               → update DB timestamps.
           Safe because it makes no assumptions about the accuracy of existing
           timestamps — the very thing that may be corrupt.
    """
    import asyncio
    import io
    import sqlite3
    import torch
    import torchaudio as ta
    from pydub import AudioSegment
    from chatterbox.tts_turbo import ChatterboxTurboTTS
    from chatterbox.tts import ChatterboxTTS as ChatterboxFullTTS

    os.chdir("/app")
    sys.path.insert(0, "/app")
    os.environ["BASE_DATA_PATH"] = VOLUME_DATA_PATH
    os.environ["AUDIO_STORAGE_PATH"] = VOLUME_AUDIO_PATH

    from src.bible_ingestion import BibleIngestion
    from src.audio_synthesis import AudioSynthesis
    from src.forced_alignment import get_forced_alignment
    from src.tts.chatterbox import ChatterboxTTS

    print(f"📖 Remediating {book_id}.{chapter}  faults={faulty_verse_refs}")

    # --- 1. Load verse texts ---
    with BibleIngestion(version=version) as bible:
        metadata = bible.get_chapter_metadata(book_id, chapter)
    verse_texts = metadata["verses"]

    # --- 2. Resolve chapter audio path from DB ---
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

    # -----------------------------------------------------------------------
    # Decision tree
    # -----------------------------------------------------------------------

    # [Future — MFA path]
    # When MFA integration is complete, load MFA timestamps here and take the
    # surgical chunk-level path instead of regenerating the whole chapter:
    #
    # mfa_word_rows = _load_mfa_timestamps(db_path, book_id, chapter)
    # if mfa_word_rows:
    #     model = _load_chatterbox(audio_prompt_path, use_turbo)
    #     return _remediate_chunk_level(
    #         book_id, chapter, verse_texts,
    #         [int(r.split(".")[-1]) for r in faulty_verse_refs],
    #         mfa_word_rows, model, chapter_audio_path, chunk_size, dry_run,
    #     )

    # [Current path] Full chapter regeneration
    # -----------------------------------------------------------------------

    print(
        f"  � Strategy: full chapter regeneration ({len(verse_texts)} verses)")

    if dry_run:
        print(f"  ℹ️  Dry run — would regenerate {book_id}.{chapter} "
              f"({len(verse_texts)} verses, audio={chapter_audio_path})")
        return {"status": "dry_run", "book_id": book_id, "chapter": chapter,
                "verses": len(verse_texts)}

    # --- 3. Load Chatterbox model ---
    resolved_prompt = audio_prompt_path or os.path.join(
        VOLUME_VOICES_PATH, "Marcus.wav")
    if use_turbo:
        print(f"  🔄 Loading ChatterboxTurbo...")
        model = ChatterboxTurboTTS.from_pretrained(device="cuda")
    else:
        print(f"  🔄 Loading Chatterbox (full)...")
        model = ChatterboxFullTTS.from_pretrained(device="cuda")
    gen_kwargs = {"exaggeration": exaggeration, "cfg_weight": cfg_weight}
    if os.path.exists(resolved_prompt):
        gen_kwargs["audio_prompt_path"] = resolved_prompt

    # --- 4. Regenerate all verses ---
    print(f"  🎙️  Generating {len(verse_texts)} verses...")
    segments = []
    for i, verse_text in enumerate(verse_texts, 1):
        verse_text = ChatterboxTTS._sanitize_text(verse_text)
        wav_parts = [
            model.generate(chunk, **gen_kwargs)
            for chunk in _chunk_text(verse_text, chunk_size=chunk_size)
        ]
        wav = torch.cat(wav_parts, dim=-1)
        buf = io.BytesIO()
        ta.save(buf, wav, model.sr, format="wav")
        buf.seek(0)
        segments.append(AudioSegment.from_file(buf, format="wav"))
        if i % 10 == 0 or i == len(verse_texts):
            print(f"    verse {i}/{len(verse_texts)}")

    # --- 5. Concatenate and save chapter audio ---
    if not segments:
        return {"status": "failed", "book_id": book_id, "chapter": chapter,
                "reason": "no segments generated (verse_texts was empty)"}
    chapter_audio = segments[0]
    for seg in segments[1:]:
        chapter_audio += seg
    print(f"  � New chapter duration: {len(chapter_audio)}ms")

    buf = io.BytesIO()
    chapter_audio.export(buf, format="mp4", codec="aac")
    buf.seek(0)
    with open(chapter_audio_path, "wb") as f:
        f.write(buf.read())
    print(f"  💾 Saved → {chapter_audio_path}")

    # --- 6. Re-run forced alignment ---
    print(f"  🎯 Running forced alignment...")
    full_text = " ".join(verse_texts)
    alignment_data = asyncio.run(
        get_forced_alignment(chapter_audio_path, full_text))
    if not alignment_data or "words" not in alignment_data:
        return {"status": "failed", "book_id": book_id, "chapter": chapter,
                "reason": "forced alignment failed on regenerated audio"}

    # --- 7. Update DB timestamps ---
    synthesis = AudioSynthesis(version=version, voice_alias=voice_alias)
    timestamps_data = synthesis.map_alignment_to_timestamps(
        book_id, chapter, verse_texts, chapter_audio_path, alignment_data
    )
    synthesis.save_timestamps_to_database(timestamps_data)

    audio_volume.commit()
    data_volume.commit()

    print(
        f"  ✅ {book_id}.{chapter} remediated ({len(verse_texts)} verses regenerated)")
    return {
        "status":  "success",
        "book_id": book_id,
        "chapter": chapter,
        "verses_regenerated": len(verse_texts),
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
    exaggeration:      float = 0.4,
    cfg_weight:        float = 0.75,
    min_severity:      str = "minor",    # minor | major | critical
    include_pending:   bool = False,     # also remediate unreviewed faults
    dry_run:           bool = False,
    use_turbo:         bool = False,
    chunk_size:        int = 120,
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
    if succeeded and not (book and chapter):
        run_note = f"remediated {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
        for r in succeeded:
            fdb.mark_chapter_remediated(
                faults_db, r["book_id"], r["chapter"], run_note, statuses)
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
