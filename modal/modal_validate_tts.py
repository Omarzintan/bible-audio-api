"""
Modal-based Bible audio validation pipeline.

Fans out DB-mode validation across all books in parallel. Each container
reads from the bible-data volume (audio_timestamps.db + bible.db) and
returns a list of issues. The local entrypoint collects results and upserts
them into faults.db for review.

Usage:
    modal run modal/modal_validate_tts.py                          # full WEB Bible, DB mode
    modal run modal/modal_validate_tts.py --version kjv            # KJV
    modal run modal/modal_validate_tts.py --start-book mat         # NT only
    modal run modal/modal_validate_tts.py --mode stt               # Whisper STT (slower, needs audio)
    modal run modal/modal_validate_tts.py --dry-run                # list books only
"""

import modal
import os
import sys
from datetime import datetime, timezone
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

gpu_image = (
    modal.Image.from_registry(
        "nvidia/cuda:12.1.1-cudnn8-runtime-ubuntu22.04",
        add_python="3.10",
    )
    .apt_install("ffmpeg")
    .pip_install_from_requirements("requirements.txt")
    .pip_install("faster-whisper", "transformers", "bitsandbytes", "accelerate",
                 "google-genai", "openai")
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
            mode=mode,
            threshold=wer_threshold, gap_threshold_ms=gap_threshold,
            min_word_dur_ms=min_word_dur,
            report_only=True, verbose=False,
        )
        if not result.get("skipped"):
            issues.extend(result.get("issues", []))

    print(f"{'✅' if not issues else '⚠️ '} {book_id}: {len(issues)} issue(s) across {len(chapters)} chapters")
    return issues


# ---------------------------------------------------------------------------
# STT validation — GPU, faster-whisper
# ---------------------------------------------------------------------------

@app.function(
    gpu="a10g",
    image=gpu_image,
    volumes={
        VOLUME_DATA_PATH:  data_volume,
        VOLUME_AUDIO_PATH: audio_volume,
    },
    secrets=[modal.Secret.from_name("hf-token"),
             modal.Secret.from_name("gemini-api"),
             modal.Secret.from_name("elevenlabs"),
             modal.Secret.from_name("openai-api")],
    timeout=3600,
)
def validate_book_stt(
    book_id:         str,
    version:         str = "web",
    voice_alias:     str = "marcus",
    wer_threshold:   float = 0.15,
    model_size:      str = "base",
    llm_judge:       str = "none",
    stt_backend:     str = "whisper",
    chapters_filter: str = "",
) -> list:
    """STT validation: transcribe audio with Whisper on GPU, detect hallucinations."""
    import sys
    sys.path.insert(0, "/app")
    os.chdir("/app")

    os.environ["BASE_DATA_PATH"] = VOLUME_DATA_PATH
    os.environ["AUDIO_STORAGE_PATH"] = VOLUME_AUDIO_PATH

    from validate_audio_stt import get_book_chapters, process_chapter
    from src.stt.whisper import WhisperSTTBackend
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

    def _get_book_title(ver, bk):
        import sqlite3
        bible_db = f"{VOLUME_DATA_PATH}/{ver}/bible.db"
        if not os.path.exists(bible_db):
            return None
        conn = sqlite3.connect(bible_db)
        row = conn.execute(
            "SELECT short_title, title FROM books WHERE id=?", (bk,)
        ).fetchone()
        conn.close()
        return (row[0] or row[1]) if row else None

    _v.get_book_title = _get_book_title

    if stt_backend == "elevenlabs":
        from src.stt.elevenlabs import ElevenLabsSTTBackend
        _stt = ElevenLabsSTTBackend()
    else:
        _stt = WhisperSTTBackend(model_size=model_size)

    judge_backend = None
    if llm_judge == "gemma":
        from src.llm_judge.gemma import GemmaJudgeBackend
        judge_backend = GemmaJudgeBackend()
    elif llm_judge == "gemini":
        from src.llm_judge.gemini import GeminiFlashJudgeBackend
        judge_backend = GeminiFlashJudgeBackend()
    elif llm_judge == "gpt4o":
        from src.llm_judge.gpt4o import GPT4oJudgeBackend
        judge_backend = GPT4oJudgeBackend()

    chapters = get_book_chapters(version, voice_alias, book_id)
    if not chapters:
        print(f"⏭️  {book_id}: no chapters in DB")
        return []

    if chapters_filter:
        only = {int(c) for c in chapters_filter.split(",") if c.strip()}
        chapters = [c for c in chapters if c in only]

    issues = []
    for chapter in chapters:
        result = process_chapter(
            version=version, voice_alias=voice_alias,
            book_id=book_id, chapter=chapter,
            mode="stt",
            threshold=wer_threshold, gap_threshold_ms=600,
            min_word_dur_ms=20, report_only=True, verbose=False,
            stt_backend=_stt,
            judge_backend=judge_backend,
        )
        if not result.get("skipped"):
            for issue in result.get("issues", []):
                issue["source"] = "stt"
            issues.extend(result.get("issues", []))

    print(f"{'✅' if not issues else '⚠️ '} {book_id} STT: {len(issues)} issue(s) across {len(chapters)} chapters")
    return issues


# ---------------------------------------------------------------------------
# Local entrypoints
# ---------------------------------------------------------------------------

@app.local_entrypoint()
def rerun_skips(
    version:     str = "web",
    voice_alias: str = "marcus",
    llm_judge:   str = "gemini",
    stt_backend: str = "elevenlabs",
    faults_db:   str = "faults.db",
    dry_run:     bool = False,
):
    """Re-run STT + LLM judge for all chapters that previously got LLM_SKIP."""
    sys.path.insert(0, ".")
    sys.path.insert(0, os.path.join(
        os.path.dirname(__file__), "..", "scripts"))
    import sqlite3
    import faults_db as fdb

    if not os.path.exists(faults_db):
        print(f"❌ {faults_db} not found")
        return

    conn = sqlite3.connect(faults_db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT DISTINCT book, chapter FROM faults WHERE llm_flags LIKE '%LLM_SKIP%'"
        " AND status NOT IN ('dismissed', 'remediated')"
    ).fetchall()
    conn.close()

    if not rows:
        print("✅ No LLM_SKIP faults found in faults.db")
        return

    by_book: dict = {}
    for row in rows:
        by_book.setdefault(row["book"], set()).add(row["chapter"])

    print(
        f"\n🔁 Rerunning STT+LLM for {len(rows)} chapter(s) across {len(by_book)} book(s):")
    for book_id, chaps in sorted(by_book.items()):
        print(f"   {book_id}: chapters {sorted(chaps)}")

    if dry_run:
        return

    all_issues = []
    stt_results = list(validate_book_stt.starmap([
        (book_id, version, voice_alias, 0.15, "base",
         llm_judge, stt_backend,
         ",".join(str(c) for c in sorted(chaps)))
        for book_id, chaps in sorted(by_book.items())
    ]))
    for issues in stt_results:
        for issue in issues:
            issue["source"] = "stt"
        all_issues.extend(issues)

    chapters_map = {}
    for issue in all_issues:
        ref = issue["verse_ref"]
        parts = ref.split(".")
        book_id, chapter_num = parts[0], int(parts[1])
        key = f"{book_id}.{chapter_num}"
        if key not in chapters_map:
            chapters_map[key] = {
                "book":      book_id,
                "chapter":   chapter_num,
                "file_path": issue["file_path"],
                "verses":    [],
            }
        verse_entry = {
            "ref":      issue["verse_ref"],
            "verse_num": int(parts[2]),
            "start_ms": issue["start_ms"],
            "end_ms":   issue["end_ms"],
            "severity": issue["severity"],
            "source":   issue.get("source", "stt"),
            "detail":   issue["detail"],
        }
        if "expected" in issue:
            verse_entry["expected"] = issue["expected"]
        if "actual" in issue:
            verse_entry["actual"] = issue["actual"]
        chapters_map[key]["verses"].append(verse_entry)

    from datetime import datetime, timezone
    run_id = datetime.now(timezone.utc).isoformat(timespec="seconds")
    written = fdb.upsert_faults(faults_db, run_id, list(chapters_map.values()))
    print(f"\n💾 Upserted {written} fault(s)  (run_id={run_id})")

    # Auto-dismiss LLM_SKIP rows for chapters that came back clean
    faulted = {(i["verse_ref"].split(".")[0], int(i["verse_ref"].split(".")[1]))
               for i in all_issues}
    dismissed = 0
    conn = sqlite3.connect(faults_db)
    now_iso = datetime.now(timezone.utc).isoformat()
    for book_id, chaps in by_book.items():
        for chap in chaps:
            if (book_id, chap) not in faulted:
                cur = conn.execute(
                    """UPDATE faults SET status='dismissed',
                              reviewer_note='LLM clean on rerun', reviewed_at=?
                        WHERE book=? AND chapter=? AND llm_flags LIKE '%LLM_SKIP%'
                          AND status != 'dismissed'""",
                    (now_iso, book_id, chap),
                )
                dismissed += cur.rowcount
    conn.commit()
    conn.close()

    print(f"   Chapters retried  : {len(rows)}")
    print(f"   Still faulted     : {len(all_issues)}")
    print(f"   Auto-dismissed    : {dismissed}  (LLM clean on rerun)")


@app.local_entrypoint()
def rerun_remediated(
    version:     str = "web",
    voice_alias: str = "marcus",
    llm_judge:   str = "gemini",
    stt_backend: str = "elevenlabs",
    faults_db:   str = "faults.db",
    dry_run:     bool = False,
):
    """Re-run STT + LLM judge for all chapters marked 'remediated' in faults.db."""
    sys.path.insert(0, ".")
    sys.path.insert(0, os.path.join(
        os.path.dirname(__file__), "..", "scripts"))
    import sqlite3
    import faults_db as fdb
    from datetime import datetime, timezone

    if not os.path.exists(faults_db):
        print(f"❌ {faults_db} not found")
        return

    conn = sqlite3.connect(faults_db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT DISTINCT book, chapter FROM faults"
        " WHERE status = 'remediated' AND reviewer_note LIKE 'remediated%'"
    ).fetchall()
    conn.close()

    if not rows:
        print("✅ No remediated chapters found in faults.db")
        return

    by_book: dict = {}
    for row in rows:
        by_book.setdefault(row["book"], set()).add(row["chapter"])

    print(
        f"\n🔁 Re-validating {len(rows)} remediated chapter(s) across {len(by_book)} book(s):")
    for book_id, chaps in sorted(by_book.items()):
        print(f"   {book_id}: chapters {sorted(chaps)}")

    if dry_run:
        return

    all_issues = []
    stt_results = list(validate_book_stt.starmap([
        (book_id, version, voice_alias, 0.15, "base",
         llm_judge, stt_backend,
         ",".join(str(c) for c in sorted(chaps)))
        for book_id, chaps in sorted(by_book.items())
    ]))
    for issues in stt_results:
        for issue in issues:
            issue["source"] = "stt"
        all_issues.extend(issues)

    chapters_map = {}
    for issue in all_issues:
        ref = issue["verse_ref"]
        parts = ref.split(".")
        book_id, chapter_num = parts[0], int(parts[1])
        key = f"{book_id}.{chapter_num}"
        if key not in chapters_map:
            chapters_map[key] = {
                "book":      book_id,
                "chapter":   chapter_num,
                "file_path": issue["file_path"],
                "verses":    [],
            }
        verse_entry = {
            "ref":       issue["verse_ref"],
            "verse_num": int(parts[2]),
            "start_ms":  issue["start_ms"],
            "end_ms":    issue["end_ms"],
            "severity":  issue["severity"],
            "source":    issue.get("source", "stt"),
            "detail":    issue["detail"],
        }
        if "expected" in issue:
            verse_entry["expected"] = issue["expected"]
        if "actual" in issue:
            verse_entry["actual"] = issue["actual"]
        chapters_map[key]["verses"].append(verse_entry)

    run_id = datetime.now(timezone.utc).isoformat(timespec="seconds")
    written = fdb.upsert_faults(faults_db, run_id, list(chapters_map.values()))
    print(f"\n💾 Upserted {written} fault(s)  (run_id={run_id})")

    # Auto-dismiss remediated rows for chapters that came back clean
    faulted = {(i["verse_ref"].split(".")[0], int(i["verse_ref"].split(".")[1]))
               for i in all_issues}

    # Reset still-faulted chapters back to pending so they appear in review
    conn = sqlite3.connect(faults_db)
    now_iso = datetime.now(timezone.utc).isoformat()
    for book_id, chap in faulted:
        conn.execute(
            """UPDATE faults SET status='pending', reviewed_at=?
                WHERE book=? AND chapter=? AND status='remediated'
                  AND reviewer_note LIKE 'remediated%'""",
            (now_iso, book_id, chap),
        )
    conn.commit()
    conn.close()
    cleared = 0
    conn = sqlite3.connect(faults_db)
    now_iso = datetime.now(timezone.utc).isoformat()
    for book_id, chaps in by_book.items():
        for chap in chaps:
            if (book_id, chap) not in faulted:
                cur = conn.execute(
                    """UPDATE faults SET reviewer_note='confirmed clean after remediation',
                              reviewed_at=?
                        WHERE book=? AND chapter=? AND status='remediated'""",
                    (now_iso, book_id, chap),
                )
                cleared += cur.rowcount
    conn.commit()
    conn.close()

    print(f"   Chapters re-validated : {len(rows)}")
    print(f"   Still faulted         : {len(all_issues)}")
    print(f"   Confirmed clean       : {cleared}")


@app.local_entrypoint()
def main(
    version:       str = "web",
    voice_alias:   str = "marcus",
    start_book:    Optional[str] = None,
    end_book:      Optional[str] = None,
    mode:              str = "db",
    wer_threshold:     float = 0.05,
    stt_wer_threshold: float = 0.15,
    gap_threshold:     int = 600,
    min_word_dur:      int = 20,
    model_size:        str = "base",
    llm_judge:         str = "none",
    stt_backend:       str = "whisper",
    faults_db:         str = "faults.db",
    dry_run:           bool = False,
):
    sys.path.insert(0, ".")
    sys.path.insert(0, os.path.join(
        os.path.dirname(__file__), "..", "scripts"))
    from src.books import get_books
    import faults_db as fdb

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

    print(f"\n🔍 Bible Audio Validation")
    print(f"   Version    : {version}  voice={voice_alias}")
    print(f"   Mode       : {mode}")
    print(f"   Books      : {len(books)}  ({books[0]} → {books[-1]})")
    print(f"   Faults DB  : {faults_db}\n")

    if dry_run:
        for b in books:
            print(f"  {b}")
        return

    all_issues = []

    # --- DB mode ---
    if mode in ("db", "both"):
        print("📋 Running DB validation...")
        db_results = list(validate_book.starmap([
            (b, version, voice_alias, "db", wer_threshold,
             gap_threshold, min_word_dur, model_size)
            for b in books
        ]))
        for issue in (i for book in db_results for i in book):
            issue.setdefault("source", "db")
            all_issues.append(issue)
        print(f"   DB faults: {len(all_issues)}")

    # --- STT mode ---
    if mode in ("stt", "both"):
        print("🎧 Running STT validation (GPU)...")
        stt_results = list(validate_book_stt.starmap([
            (b, version, voice_alias, stt_wer_threshold,
             model_size, llm_judge, stt_backend)
            for b in books
        ]))
        stt_issues = [i for book in stt_results for i in book]
        # Merge: if verse already flagged by DB, tag source as "both"
        db_refs = {i["verse_ref"] for i in all_issues}
        for issue in stt_issues:
            if issue["verse_ref"] in db_refs:
                for existing in all_issues:
                    if existing["verse_ref"] == issue["verse_ref"]:
                        existing["source"] = "both"
                        existing["stt_detail"] = issue["detail"]
                        existing["severity"] = max(
                            existing["severity"], issue["severity"],
                            key=lambda s: {"critical": 3,
                                           "major": 2, "minor": 1}.get(s, 0)
                        )
                        break
            else:
                all_issues.append(issue)
        print(
            f"   STT-only faults: {sum(1 for i in all_issues if i.get('source') == 'stt')}")
        print(
            f"   Both faults    : {sum(1 for i in all_issues if i.get('source') == 'both')}")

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
        verse_entry = {
            "ref":       ref,
            "verse_num": verse_num,
            "start_ms":  issue["start_ms"],
            "end_ms":    issue["end_ms"],
            "severity":  issue["severity"],
            "source":    issue.get("source", "db"),
            "detail":    issue["detail"],
        }
        if "stt_detail" in issue:
            verse_entry["stt_detail"] = issue["stt_detail"]
        if "expected" in issue:
            verse_entry["expected"] = issue["expected"]
        if "actual" in issue:
            verse_entry["actual"] = issue["actual"]
        chapters_map[key]["verses"].append(verse_entry)

    faults = list(chapters_map.values())

    # Save to faults DB (upserts — preserves review status)
    run_id = datetime.now(timezone.utc).isoformat(timespec="seconds")
    written = fdb.upsert_faults(faults_db, run_id, faults)
    print(
        f"\n💾 Upserted {written} fault(s) into {faults_db}  (run_id={run_id})")

    by_severity = {}
    by_source = {}
    for issue in all_issues:
        s = issue.get("severity", "unknown")
        src = issue.get("source", "db")
        by_severity[s] = by_severity.get(s, 0) + 1
        by_source[src] = by_source.get(src, 0) + 1

    print(f"\n{'='*50}")
    print(f"📊 {len(all_issues)} total issues across {len(faults)} chapters")
    print(f"   By severity:")
    for sev in ("critical", "major", "minor"):
        if sev in by_severity:
            print(f"     {sev:8s}: {by_severity[sev]}")
    if mode == "both":
        print(f"   By source:")
        for src in ("db", "stt", "both"):
            if src in by_source:
                print(f"     {src:8s}: {by_source[src]}")
    print(f"{'='*50}")
    print(f"💾 {faults_db} — run `python scripts/faults_db.py review` to triage")
