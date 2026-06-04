"""
Modal-based Bible audio validation pipeline.

Fans out DB-mode validation across all books in parallel. Each container
reads from the bible-data volume (audio_timestamps.db + bible.db) and
returns a list of issues. The local entrypoint collects results, writes
faults.json to the data volume, and saves a local copy.

Usage:
    modal run modal/modal_validate_tts.py                          # full WEB Bible, DB mode
    modal run modal/modal_validate_tts.py --version kjv            # KJV
    modal run modal/modal_validate_tts.py --start-book mat         # NT only
    modal run modal/modal_validate_tts.py --mode stt               # Whisper STT (slower, needs audio)
    modal run modal/modal_validate_tts.py --dry-run                # list books only
"""

import json
import modal
import os
import sys
from typing import Optional

# ---------------------------------------------------------------------------
# Volumes
# ---------------------------------------------------------------------------

data_volume = modal.Volume.from_name("bible-data",  create_if_missing=False)
audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=False)

VOLUME_DATA_PATH = "/vol/data"
VOLUME_AUDIO_PATH = "/vol/audio"

# ---------------------------------------------------------------------------
# Image
# ---------------------------------------------------------------------------

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg")
    .pip_install_from_requirements("requirements.txt")
    .pip_install("faster-whisper")
    .add_local_dir("src", remote_path="/app/src")
    .add_local_file("scripts/validate_audio_stt.py", remote_path="/app/validate_audio_stt.py")
)

app = modal.App("bible-audio-validate", image=image)

# ---------------------------------------------------------------------------
# Core: validate one book
# ---------------------------------------------------------------------------


@app.function(
    volumes={
        VOLUME_DATA_PATH:  data_volume,
        VOLUME_AUDIO_PATH: audio_volume,
    },
    timeout=1800,  # 30 min — long books like Psalms
)
def validate_book(
    book_id:         str,
    version:         str = "web",
    voice_alias:     str = "marcus",
    mode:            str = "db",
    wer_threshold:   float = 0.05,
    gap_threshold:   int = 600,
    min_word_dur:    int = 20,
    model_size:      str = "base",
) -> list:
    """Validate all chapters of a single book; return list of issue dicts."""
    import sys
    sys.path.insert(0, "/app")
    os.chdir("/app")

    os.environ["BASE_DATA_PATH"] = VOLUME_DATA_PATH
    os.environ["AUDIO_STORAGE_PATH"] = VOLUME_AUDIO_PATH

    from validate_audio_stt import (
        get_book_chapters,
        process_chapter,
    )

    # Patch DB/bible paths to use volume
    import validate_audio_stt as _v
    _v.get_db_path = lambda ver, alias: (
        f"{VOLUME_DATA_PATH}/{ver}/{alias}/audio_timestamps.db"
    )

    def _get_verse_texts(ver, bk, ch):
        import sqlite3
        bible_db = f"{VOLUME_DATA_PATH}/{ver}/bible.db"
        if not os.path.exists(bible_db):
            return {}
        conn = sqlite3.connect(bible_db)
        rows = conn.execute(
            "SELECT book_id, chapter_num, verse_num, text FROM verses "
            "WHERE book_id=? AND chapter_num=?", (bk, ch)
        ).fetchall()
        conn.close()
        return {f"{r[0]}.{r[1]}.{r[2]}": r[3] for r in rows}

    _v.get_verse_texts = _get_verse_texts

    chapters = get_book_chapters(version, voice_alias, book_id)
    if not chapters:
        print(f"⏭️  {book_id}: no chapters in DB")
        return []

    issues = []
    for chapter in chapters:
        result = process_chapter(
            version=version, voice_alias=voice_alias,
            book_id=book_id, chapter=chapter,
            mode=mode, model_size=model_size,
            threshold=wer_threshold, gap_threshold_ms=gap_threshold,
            min_word_dur_ms=min_word_dur,
            report_only=True, verbose=False,
        )
        if not result.get("skipped"):
            issues.extend(result.get("issues", []))

    print(f"{'✅' if not issues else '⚠️ '} {book_id}: {len(issues)} issue(s) across {len(chapters)} chapters")
    return issues


# ---------------------------------------------------------------------------
# Local entrypoint
# ---------------------------------------------------------------------------

@app.local_entrypoint()
def main(
    version:       str = "web",
    voice_alias:   str = "marcus",
    start_book:    Optional[str] = None,
    end_book:      Optional[str] = None,
    mode:          str = "db",
    wer_threshold: float = 0.05,
    gap_threshold: int = 600,
    min_word_dur:  int = 20,
    model_size:    str = "base",
    output:        str = "faults.json",
    dry_run:       bool = False,
):
    sys.path.insert(0, ".")
    from src.books import get_books

    all_books = get_books(version)

    if start_book:
        if start_book not in all_books:
            print(f"❌ Unknown book '{start_book}' for version '{version}'")
            sys.exit(1)
        start_idx = all_books.index(start_book)
        end_idx = all_books.index(end_book) + 1 if end_book else len(all_books)
        books = all_books[start_idx:end_idx]
    else:
        books = all_books

    print(f"\n🔍 Bible Audio Validation — {mode.upper()} mode")
    print(f"   Version    : {version}  voice={voice_alias}")
    print(f"   Books      : {len(books)}  ({books[0]} → {books[-1]})")
    print(f"   Output     : {output}\n")

    if dry_run:
        for b in books:
            print(f"  {b}")
        return

    # Fan out — one Modal container per book
    results = list(validate_book.starmap([
        (b, version, voice_alias, mode, wer_threshold,
         gap_threshold, min_word_dur, model_size)
        for b in books
    ]))

    # Flatten and group by chapter (faults.json format)
    all_issues = [issue for book_issues in results for issue in book_issues]

    chapters_map = {}
    for issue in all_issues:
        ref = issue["verse_ref"]
        parts = ref.split(".")
        book_id, chapter_num, verse_num = parts[0], int(
            parts[1]), int(parts[2])
        key = f"{book_id}.{chapter_num}"
        if key not in chapters_map:
            chapters_map[key] = {
                "book":      book_id,
                "chapter":   chapter_num,
                "file_path": issue["file_path"],
                "verses":    [],
            }
        chapters_map[key]["verses"].append({
            "ref":       ref,
            "verse_num": verse_num,
            "start_ms":  issue["start_ms"],
            "end_ms":    issue["end_ms"],
            "severity":  issue["severity"],
            "detail":    issue["detail"],
        })

    faults = list(chapters_map.values())

    # Save locally
    with open(output, "w") as f:
        json.dump(faults, f, indent=2)
    print(f"\n💾 Saved {len(faults)} faulty chapters → {output}")

    print(
        f"▶️  Run remediation: modal run modal/modal_remediate.py --faults-path {output} --min-severity major")

    # Summary
    by_severity = {}
    for issue in all_issues:
        s = issue.get("severity", "unknown")
        by_severity[s] = by_severity.get(s, 0) + 1

    print(f"\n{'='*50}")
    print(f"📊 {len(all_issues)} total issues across {len(faults)} chapters")
    for sev in ("critical", "major", "minor"):
        if sev in by_severity:
            print(f"   {sev:8s}: {by_severity[sev]}")
    print(f"{'='*50}")
