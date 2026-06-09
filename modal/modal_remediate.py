"""
Modal-based remediation script — re-generate faulty verse chunks and restitch chapter audio.

Reads a faults.json produced by validate_audio_stt.py --output json, finds the sentence-level
Chatterbox chunks that contain the faulty verses, regenerates only those chunks with the same
voice reference, splices them back into the original chapter m4a, then re-runs forced alignment
and updates the timestamps DB.

Usage:
    # Dry run — shows which chunks would be regenerated, no audio changes
    modal run modal/modal_remediate.py --faults-path faults.json --dry-run

    # Full remediation
    modal run modal/modal_remediate.py --faults-path faults.json

    # Filter by severity (only run on critical/major issues)
    modal run modal/modal_remediate.py --faults-path faults.json --min-severity major
"""

import json
import modal
import os
import re
import sys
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
# Pure helpers (no Modal deps — duplicated here so they run inside the container)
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
    """
    Map normalized text positions [chunk_start, chunk_end) to audio ms.
    word_rows: [(word, start_ms, end_ms), ...] ordered by word_index.
    """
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

    # Fallbacks
    if start_ms is None and word_rows:
        start_ms = word_rows[0][1]
    if end_ms is None and word_rows:
        end_ms = word_rows[-1][2]
    return start_ms, end_ms


def find_faulty_chunks(
    verse_texts: List[str],
    faulty_verse_nums: List[int],
    word_rows: List[Tuple],
    chunk_size: int = 200,
) -> List[dict]:
    """
    Find the sentence-level chunks that contain the faulty verses and return
    their text and audio boundaries.

    verse_texts:       All verse text strings for the chapter (1-indexed: [0] = verse 1).
    faulty_verse_nums: 1-indexed verse numbers that need remediation.
    word_rows:         [(word, start_ms, end_ms), ...] from word_timestamps, ordered.

    Returns list of {chunk_idx, chunk_text, start_ms, end_ms}.
    """
    full_text = " ".join(verse_texts)
    chunks = _chunk_text(full_text, chunk_size)
    full_text_norm = _normalize_text(full_text)

    # Map each verse to its position range in full_text_norm
    faulty_set = set(faulty_verse_nums)
    faulty_ranges = []
    search_from = 0
    for vi, verse_text in enumerate(verse_texts):
        norm = _normalize_text(verse_text)
        pos = full_text_norm.find(norm, search_from)
        if pos != -1:
            if (vi + 1) in faulty_set:
                faulty_ranges.append((pos, pos + len(norm)))
            search_from = pos + len(norm)

    if not faulty_ranges:
        return []

    # Map each chunk to its position range in full_text_norm
    result = []
    seen = set()
    chunk_pos = 0
    for ci, chunk in enumerate(chunks):
        chunk_text = chunk.replace("\n", " ")
        chunk_norm = _normalize_text(chunk_text)
        cp = full_text_norm.find(chunk_norm, chunk_pos)
        if cp == -1:
            continue
        ce = cp + len(chunk_norm)
        chunk_pos = ce

        # Check overlap with any faulty verse
        overlaps = any(cp < ve and ce > vp for (vp, ve) in faulty_ranges)
        if not overlaps or ci in seen:
            continue
        seen.add(ci)

        start_ms, end_ms = _find_chunk_audio_bounds(cp, ce, word_rows)
        result.append({
            "chunk_idx":  ci,
            "chunk_text": chunk_text,
            "start_ms":   start_ms,
            "end_ms":     end_ms,
        })

    return result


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
    faulty_verse_nums: List[int],
    version:           str = "web",
    voice_alias:       str = "marcus",
    audio_prompt_path: Optional[str] = None,
    exaggeration:      float = 0.5,
    cfg_weight:        float = 0.5,
    dry_run:           bool = False,
    skip_alignment:    bool = False,
    use_turbo:         bool = True,
    chunk_size:        int = 120,
) -> dict:
    """
    1. Find which sentence-level chunks contain the faulty verses.
    2. Regenerate those chunks with Chatterbox (same voice reference).
    3. Splice them back into the chapter m4a (reverse order to avoid drift).
    4. Re-run forced alignment on the updated audio.
    5. Update DB timestamps.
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

    print(
        f"📖 Remediating {book_id}.{chapter}  faulty_verses={faulty_verse_nums}")

    # --- 1. Load verse texts ---
    with BibleIngestion(version=version) as bible:
        metadata = bible.get_chapter_metadata(book_id, chapter)
    verse_texts = metadata["verses"]

    # --- 2. Load word timestamps from DB ---
    db_path = os.path.join(VOLUME_DATA_PATH, version,
                           voice_alias, "audio_timestamps.db")
    if not os.path.exists(db_path):
        return {"status": "skipped", "book_id": book_id, "chapter": chapter, "reason": f"DB not found: {db_path}"}

    conn = sqlite3.connect(db_path)
    _vref_prefix = f"{book_id}.{chapter}."
    word_rows = conn.execute(
        "SELECT word, start_ms, end_ms FROM word_timestamps "
        "WHERE verse_ref LIKE ? "
        f"ORDER BY CAST(substr(verse_ref, {len(_vref_prefix) + 1}) AS INTEGER), word_index",
        (f"{book_id}.{chapter}.%",),
    ).fetchall()
    file_path_row = conn.execute(
        "SELECT file_path FROM verse_timestamps WHERE verse_ref LIKE ? LIMIT 1",
        (f"{book_id}.{chapter}.%",),
    ).fetchone()
    conn.close()

    if not file_path_row or not word_rows:
        return {"status": "skipped", "book_id": book_id, "chapter": chapter, "reason": f"no timestamps in DB (file_path={file_path_row}, words={len(word_rows)})"}

    # The DB stores paths with the voice alias (local convention), but Modal-generated
    # audio omits it. Try both: with voice alias, then without.
    raw_file_path = file_path_row[0]
    chapter_audio_path = os.path.join(VOLUME_AUDIO_PATH, raw_file_path)
    if not os.path.exists(chapter_audio_path):
        stripped = raw_file_path.replace(f"/{voice_alias}/", "/")
        chapter_audio_path = os.path.join(VOLUME_AUDIO_PATH, stripped)
    if not os.path.exists(chapter_audio_path):
        return {"status": "skipped", "book_id": book_id, "chapter": chapter, "reason": f"audio not found: {chapter_audio_path}"}

    # --- 3. Find which chunks need regeneration ---
    faulty_chunks = find_faulty_chunks(
        verse_texts, faulty_verse_nums, word_rows, chunk_size=chunk_size)
    if not faulty_chunks:
        return {"status": "skipped", "book_id": book_id, "chapter": chapter, "reason": "could not locate faulty chunks in word timeline"}

    print(f"🔍 {len(faulty_chunks)} chunk(s) to regenerate:")
    for fc in faulty_chunks:
        print(f"   chunk[{fc['chunk_idx']}] {fc['start_ms']}-{fc['end_ms']}ms  "
              f"text={fc['chunk_text'][:80]!r}")

    if dry_run:
        return {"status": "dry_run", "book_id": book_id, "chapter": chapter,
                "chunks": faulty_chunks}

    # --- 4. Load Chatterbox model ---
    resolved_prompt = audio_prompt_path or os.path.join(
        VOLUME_VOICES_PATH, "Marcus.wav")
    if use_turbo:
        print(f"🔄 Loading ChatterboxTurbo...")
        model = ChatterboxTurboTTS.from_pretrained(device="cuda")
    else:
        print(f"🔄 Loading Chatterbox (full)...")
        model = ChatterboxFullTTS.from_pretrained(device="cuda")
    gen_kwargs = {"exaggeration": exaggeration, "cfg_weight": cfg_weight}
    if os.path.exists(resolved_prompt):
        gen_kwargs["audio_prompt_path"] = resolved_prompt

    # --- 5. Load chapter audio ---
    chapter_audio = AudioSegment.from_file(chapter_audio_path, format="mp4")
    original_dur = len(chapter_audio)

    # --- 6. Splice chunks in reverse order (end → start avoids timestamp drift) ---
    for fc in sorted(faulty_chunks, key=lambda x: x["start_ms"], reverse=True):
        chunk_text = fc["chunk_text"]
        start_ms, end_ms = fc["start_ms"], fc["end_ms"]
        print(f"🎙️  Regenerating: {chunk_text[:70]!r}")

        # Generate each sentence in the chunk separately (same as original pipeline)
        wav_parts = [model.generate(sub, **gen_kwargs)
                     for sub in _chunk_text(chunk_text, chunk_size=chunk_size)]
        wav = torch.cat(wav_parts, dim=-1)

        buf = io.BytesIO()
        ta.save(buf, wav, model.sr, format="wav")
        buf.seek(0)
        new_segment = AudioSegment.from_file(buf, format="wav")

        chapter_audio = chapter_audio[:start_ms] + \
            new_segment + chapter_audio[end_ms:]
        print(f"   ✅ Spliced: {end_ms - start_ms}ms → {len(new_segment)}ms")

    print(f"📏 Chapter audio: {original_dur}ms → {len(chapter_audio)}ms")

    # --- 7. Save updated chapter audio ---
    print(f"💾 Writing updated chapter audio...")
    buf = io.BytesIO()
    chapter_audio.export(buf, format="mp4", codec="aac")
    buf.seek(0)
    with open(chapter_audio_path, "wb") as f:
        f.write(buf.read())

    if skip_alignment:
        audio_volume.commit()
        print(f"✅ {book_id}.{chapter} spliced (alignment skipped)")
        return {
            "status":             "success",
            "book_id":            book_id,
            "chapter":            chapter,
            "chunks_regenerated": len(faulty_chunks),
        }

    # --- 8. Re-run forced alignment on the updated audio ---
    print(f"🎯 Re-running forced alignment...")
    full_text = " ".join(verse_texts)
    alignment_data = asyncio.run(
        get_forced_alignment(chapter_audio_path, full_text))
    if not alignment_data or "words" not in alignment_data:
        return {"status": "failed", "reason": "forced alignment failed after splice"}

    # --- 9. Update DB timestamps ---
    synthesis = AudioSynthesis(version=version, voice_alias=voice_alias)
    timestamps_data = synthesis.map_alignment_to_timestamps(
        book_id, chapter, verse_texts, chapter_audio_path, alignment_data
    )
    synthesis.save_timestamps_to_database(timestamps_data)

    audio_volume.commit()
    data_volume.commit()

    print(f"✅ {book_id}.{chapter} remediated")
    return {
        "status":             "success",
        "book_id":            book_id,
        "chapter":            chapter,
        "chunks_regenerated": len(faulty_chunks),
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
    faults_path:       str = "faults.json",
    version:           str = "web",
    voice_alias:       str = "marcus",
    audio_prompt_path: Optional[str] = None,
    exaggeration:      float = 0.5,
    cfg_weight:        float = 0.5,
    min_severity:      str = "minor",   # minor | major | critical
    dry_run:           bool = False,
    skip_alignment:    bool = False,
    use_turbo:         bool = True,
    chunk_size:        int = 120,
    limit:             int = 0,          # 0 = no limit
):
    """
    Read faults.json and fan out one Modal container per faulty chapter.
    Use --min-severity major to skip minor ghost-word issues.

    NOTE: Full remediation requires that your audio and DB are on Modal volumes.
    Use --dry-run to preview chunk targets on Modal without making audio changes.
    Run upload_data first to ensure the timestamps DB is on the data volume.
    """
    with open(faults_path) as f:
        faults = json.load(f)

    min_level = _SEVERITY_ORDER.get(min_severity, 1)

    # Filter: only include chapters that have at least one verse meeting min_severity
    filtered = []
    for fault in faults:
        qualifying = [
            v for v in fault["verses"]
            if _SEVERITY_ORDER.get(v.get("severity", "minor"), 1) >= min_level
        ]
        if qualifying:
            filtered.append({**fault, "verses": qualifying})

    if not filtered:
        print(f"✅ No faults at severity >= {min_severity}.")
        return

    if limit > 0:
        filtered = filtered[:limit]

    print(f"\n🔧 Bible Audio Remediation")
    print(f"   Version      : {version}  voice={voice_alias}")
    print(
        f"   Chapters     : {len(filtered)}{f'  (limit={limit})' if limit else ''}")
    print(f"   Min severity : {min_severity}")
    print(f"   Dry run      : {dry_run}")
    print(f"   Alignment    : {'skip' if skip_alignment else 'run'}\n")

    tasks = [
        (
            fault["book"],
            fault["chapter"],
            [v["verse_num"] for v in fault["verses"]],
            version,
            voice_alias,
            audio_prompt_path,
            exaggeration,
            cfg_weight,
            dry_run,
            skip_alignment,
            use_turbo,
            chunk_size,
        )
        for fault in filtered
    ]

    results = list(remediate_chapter.starmap(tasks, return_exceptions=True))

    # Unhandled container exceptions come back as Exception objects
    exceptions = [r for r in results if isinstance(r, Exception)]
    results_ok = [r for r in results if not isinstance(r, Exception)]
    succeeded = [r for r in results_ok if r["status"] == "success"]
    failed = [r for r in results_ok if r["status"] == "failed"] + [
        {"book_id": "?", "chapter": "?", "reason": str(e)} for e in exceptions
    ]
    skipped = [r for r in results_ok if r["status"] in ("skipped", "dry_run")]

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
            print(
                f"   {r.get('book_id','?')}.{r.get('chapter','?')}: {r.get('reason','?')}")
    print(f"{'=' * 50}\n")
