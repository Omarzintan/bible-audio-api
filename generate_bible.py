#!/usr/bin/env python3
"""
📖 Full Bible Audio Generator
Generates audio for the entire Bible (or a range of books) using the batch pipeline.

Usage examples:
  python generate_bible.py --version web --tts-backend kokoro --full-bible
  python generate_bible.py --version web --tts-backend kokoro --start-book mat --end-book rev
  python generate_bible.py --version kjv --tts-backend elevenlabs --full-bible --skip-existing
"""

import argparse
import json
import os
import sys
import uuid
from datetime import datetime
from typing import Dict, List, Optional

from src.books import get_books, get_chapter_counts
from tricycle_alignment import run_with_config


LOG_FILE = "bible_generation_log.json"


# ---------------------------------------------------------------------------
# Log helpers
# ---------------------------------------------------------------------------

def load_log() -> Dict:
    try:
        with open(LOG_FILE, "r") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"runs": {}, "books": {}}


def save_log(log: Dict):
    with open(LOG_FILE, "w") as f:
        json.dump(log, f, indent=2)


def update_book_log(session_id: str, book_id: str, status: str, chapters_total: int,
                    chapters_done: int, error: str = None):
    log = load_log()
    log["books"].setdefault(session_id, {})[book_id] = {
        "status": status,
        "chapters_total": chapters_total,
        "chapters_done": chapters_done,
        "error": error,
        "updated_at": datetime.now().isoformat(),
    }
    save_log(log)


def update_session_log(session_id: str, data: Dict):
    log = load_log()
    log["runs"][session_id] = data
    save_log(log)


# ---------------------------------------------------------------------------
# Book range helpers
# ---------------------------------------------------------------------------

def resolve_book_range(all_books: List[str], start_book: Optional[str],
                       end_book: Optional[str]) -> List[str]:
    start_idx = all_books.index(start_book) if start_book else 0
    end_idx = all_books.index(end_book) + 1 if end_book else len(all_books)
    return all_books[start_idx:end_idx]


def is_book_done(book_id: str, chapter_count: int, version: str, voice_alias: str = "default") -> bool:
    """Check if all chapters of a book already have audio files on disk."""
    for ch in range(1, chapter_count + 1):
        path = f"audio/m4a/{version}/{voice_alias}/{book_id}/{book_id}_{ch}.m4a"
        if not os.path.exists(path):
            return False
    return True


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="📖 Generate audio for the full Bible or a range of books"
    )

    # Scope
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--full-bible", action="store_true",
                       help="Generate audio for every book")
    scope.add_argument("--start-book", metavar="BOOK_ID",
                       help="First book (canonical ID, e.g. gen, mat). Use with optional --end-book.")

    parser.add_argument("--end-book", metavar="BOOK_ID",
                        help="Last book (inclusive). Defaults to last book if --start-book is set.")

    # Version / TTS
    parser.add_argument("--version", type=str, default="kjv",
                        help="Bible version (default: kjv)")
    parser.add_argument("--tts-backend", type=str, default="elevenlabs",
                        choices=["elevenlabs", "kokoro"],
                        help="TTS backend (default: elevenlabs)")
    parser.add_argument("--voice-id", type=str, help="ElevenLabs voice ID")
    parser.add_argument("--kokoro-voice", type=str, default="bm_george")
    parser.add_argument("--kokoro-speed", type=float, default=0.85)
    parser.add_argument("--kokoro-keep-wav", action="store_true",
                        help="Keep WAV files after M4A conversion (default: delete)")
    parser.add_argument("--alignment-only", action="store_true",
                        help="Skip TTS generation, run alignment on existing audio files only")
    parser.add_argument("--force-realignment", action="store_true",
                        help="Re-run alignment even if timestamps already exist in the DB")

    # Behaviour
    parser.add_argument("--skip-existing", action="store_true",
                        help="Skip books where all chapter audio files already exist")
    parser.add_argument("--regenerate", action="store_true",
                        help="Force re-generation even if audio already exists")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the book list without generating anything")
    parser.add_argument("--parallel", action="store_true",
                        help="Process chapters within each book in parallel")
    parser.add_argument("--max-concurrent", type=int, default=2,
                        help="Max concurrent chapters when --parallel is set (default: 2)")

    args = parser.parse_args()

    version = args.version
    all_books = get_books(version)
    chapter_counts = get_chapter_counts(version)

    # Resolve book range
    if args.full_bible:
        books_to_process = all_books
    else:
        if args.start_book not in all_books:
            print(
                f"❌ Unknown book ID '{args.start_book}' for version '{version}'")
            print(f"   Valid IDs: {all_books}")
            sys.exit(1)
        if args.end_book and args.end_book not in all_books:
            print(
                f"❌ Unknown book ID '{args.end_book}' for version '{version}'")
            sys.exit(1)
        books_to_process = resolve_book_range(
            all_books, args.start_book, args.end_book)

    # Build base config
    base_config: Dict = {
        "bible_version": version,
        "tts_backend": args.tts_backend,
        "skip_existing": False,
        "regenerate_existing_audio": args.regenerate,
        "parallel_processing": args.parallel or args.max_concurrent > 1,
        "max_concurrent": args.max_concurrent,
    }
    if args.tts_backend == "kokoro":
        base_config["kokoro_voice"] = args.kokoro_voice
        base_config["kokoro_speed"] = args.kokoro_speed
        base_config["kokoro_keep_wav"] = args.kokoro_keep_wav
    base_config["alignment_only"] = args.alignment_only
    base_config["force_realignment"] = args.force_realignment
    if args.voice_id:
        base_config["elevenlabs_voice_id"] = args.voice_id
        base_config["voice_alias"] = args.voice_id

    # Session tracking
    session_id = str(uuid.uuid4())[:8]
    started_at = datetime.now().isoformat()

    total_books = len(books_to_process)
    total_chapters = sum(chapter_counts[b] for b in books_to_process)

    print("=" * 60)
    print(f"📖 BIBLE AUDIO GENERATION  •  session {session_id}")
    print(f"📚 Version : {version}")
    print(f"🎙️  Backend : {args.tts_backend}")
    print(
        f"📕 Books   : {total_books}  ({books_to_process[0]} → {books_to_process[-1]})")
    print(f"📄 Chapters: {total_chapters}")
    print(f"⏭️  Skip existing : {args.skip_existing}")
    print(
        f"⚡ Parallel       : {args.parallel} (max {args.max_concurrent} concurrent chapters)")
    print("=" * 60)

    if args.dry_run:
        for b in books_to_process:
            print(f"  {b:8s}  {chapter_counts[b]} chapters")
        sys.exit(0)

    update_session_log(session_id, {
        "started_at": started_at,
        "version": version,
        "tts_backend": args.tts_backend,
        "books": books_to_process,
        "total_chapters": total_chapters,
        "status": "running",
        "failed_books": [],
    })

    succeeded: List[str] = []
    failed: List[Dict] = []

    for idx, book_id in enumerate(books_to_process, 1):
        n_chapters = chapter_counts[book_id]
        chapters = list(range(1, n_chapters + 1))

        # Skip check
        voice_alias = args.voice_id or "default"
        if args.skip_existing and is_book_done(book_id, n_chapters, version, voice_alias):
            print(
                f"⏭️  [{idx}/{total_books}] {book_id} — skipping (all {n_chapters} chapters exist)")
            update_book_log(session_id, book_id, "skipped",
                            n_chapters, n_chapters)
            succeeded.append(book_id)
            continue

        print(
            f"\n📕 [{idx}/{total_books}] Generating {book_id}  ({n_chapters} chapters)...")
        update_book_log(session_id, book_id, "running", n_chapters, 0)

        config = {**base_config, "book": book_id, "chapters": chapters}
        run_id = str(uuid.uuid4())[:8]

        try:
            run_with_config(config, run_id)
            succeeded.append(book_id)
            update_book_log(session_id, book_id, "done",
                            n_chapters, n_chapters)
            print(f"✅ {book_id} done")
        except Exception as e:
            err = str(e)
            failed.append({"book": book_id, "error": err})
            update_book_log(session_id, book_id, "failed",
                            n_chapters, 0, error=err)
            print(f"❌ {book_id} FAILED: {err}")

    # Final report
    finished_at = datetime.now().isoformat()
    print("\n" + "=" * 60)
    print(f"🎊 GENERATION COMPLETE  •  session {session_id}")
    print(f"✅ Succeeded : {len(succeeded)}/{total_books} books")
    print(f"❌ Failed    : {len(failed)}/{total_books} books")
    if failed:
        print("\nFailed books:")
        for f in failed:
            print(f"  ❌ {f['book']:8s} — {f['error']}")
    print(f"\n📋 Full log : {LOG_FILE}")
    print("=" * 60)

    update_session_log(session_id, {
        "started_at": started_at,
        "finished_at": finished_at,
        "version": version,
        "tts_backend": args.tts_backend,
        "books": books_to_process,
        "total_chapters": total_chapters,
        "status": "completed" if not failed else "partial",
        "succeeded_books": succeeded,
        "failed_books": failed,
    })

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
