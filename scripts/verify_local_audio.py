"""
Verify that all chapter M4A files exist in the local audio directory.

Usage:
    python scripts/verify_local_audio.py                     # full WEB Bible
    python scripts/verify_local_audio.py --version kjv       # KJV
    python scripts/verify_local_audio.py --start-book gen --end-book mal  # OT only
"""

import os
import sys
import argparse
from typing import Optional

# Default audio directory for local files
LOCAL_AUDIO_BASE = "audio"


def verify_audio(version: str, book_ids: list[str], voice_alias: str = "") -> dict:
    """Verify audio files exist locally for given books."""
    sys.path.insert(0, ".")
    from src.books import get_chapter_counts

    chapter_counts = get_chapter_counts(version)

    missing = []
    present = []
    empty = []

    for book_id in book_ids:
        n_chapters = chapter_counts.get(book_id)
        if not n_chapters:
            continue
        for chapter in range(1, n_chapters + 1):
            filename = f"{book_id}_{chapter}.m4a"
            parts = [LOCAL_AUDIO_BASE, "m4a", version] + \
                ([voice_alias] if voice_alias else []) + [book_id, filename]
            path = os.path.join(*parts)
            if os.path.exists(path):
                if os.path.getsize(path) == 0:
                    empty.append(f"{book_id}/{chapter}")
                else:
                    present.append(f"{book_id}/{chapter}")
            else:
                # Check for segment files: {book}_{chapter}_part*_v*.m4a
                dir_parts = [LOCAL_AUDIO_BASE, "m4a", version] + \
                    ([voice_alias] if voice_alias else []) + [book_id]
                chapter_dir = os.path.join(*dir_parts)
                prefix = f"{book_id}_{chapter}_part"
                if os.path.isdir(chapter_dir):
                    segment_files = [
                        f for f in os.listdir(chapter_dir)
                        if f.startswith(prefix) and f.endswith(".m4a")
                    ]
                    non_empty_segments = [f for f in segment_files if os.path.getsize(
                        os.path.join(chapter_dir, f)) > 0]
                    if non_empty_segments:
                        present.append(f"{book_id}/{chapter}")
                    elif segment_files:
                        empty.append(f"{book_id}/{chapter}")
                    else:
                        missing.append(f"{book_id}/{chapter}")
                else:
                    missing.append(f"{book_id}/{chapter}")

    return {"present": len(present), "missing": missing, "empty": empty}


def main():
    parser = argparse.ArgumentParser(description="Verify local audio files")
    parser.add_argument("--version", default="web", help="Bible version (default: web)")
    parser.add_argument("--start-book", help="Start book (book ID)")
    parser.add_argument("--end-book", help="End book (book ID)")
    parser.add_argument("--voice-alias", default="default", help="Voice alias subdirectory (default: default)")
    args = parser.parse_args()

    sys.path.insert(0, ".")
    from src.books import get_books

    all_books = get_books(args.version)

    if args.start_book:
        if args.start_book not in all_books:
            print(f"❌ Unknown book '{args.start_book}' for version '{args.version}'")
            sys.exit(1)
        start_idx = all_books.index(args.start_book)
        end_idx = all_books.index(args.end_book) + 1 if args.end_book else len(all_books)
        books = all_books[start_idx:end_idx]
    else:
        books = all_books

    audio_dir = os.path.join(LOCAL_AUDIO_BASE, "m4a", args.version)
    if args.voice_alias:
        audio_dir = os.path.join(audio_dir, args.voice_alias)
    
    if not os.path.isdir(audio_dir):
        print(f"❌ Audio directory not found: {audio_dir}")
        sys.exit(1)

    print(
        f"\n🔍 Verifying audio — version={args.version}  voice_alias={args.voice_alias}  books={books[0]}→{books[-1]}")
    print(f"   Audio dir: {audio_dir}\n")

    result = verify_audio(version=args.version, book_ids=books, voice_alias=args.voice_alias)

    missing = result["missing"]
    empty = result["empty"]
    present = result["present"]
    total = present + len(missing) + len(empty)

    if missing:
        print("Missing chapters:")
        for entry in missing:
            print(f"  - {entry}")
        print()

    if empty:
        print("Empty (0 B) chapters:")
        for entry in empty:
            print(f"  - {entry}")
        print()

    print(f"✅ Present : {present}/{total} chapters")
    print(f"⚠️  Empty   : {len(empty)}/{total} chapters")
    print(f"❌ Missing : {len(missing)}/{total} chapters")
    if not missing and not empty:
        print("🎉 All chapters accounted for!")


if __name__ == "__main__":
    main()
