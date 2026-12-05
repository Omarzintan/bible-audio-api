"""
Verify that all chapter M4A files exist in the bible-audio Modal Volume.

Usage:
    modal run modal/modal_verify_audio.py                     # full WEB Bible
    modal run modal/modal_verify_audio.py --version kjv       # KJV
    modal run modal/modal_verify_audio.py --start-book gen --end-book mal  # OT only
"""

import modal
import os
import sys
from typing import Optional

audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=False)
VOLUME_AUDIO_PATH = "/vol/audio"

app = modal.App("bible-audio-verify")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install_from_requirements("requirements.txt")
    .add_local_dir("src", remote_path="/app/src")
)


@app.function(
    image=image,
    volumes={VOLUME_AUDIO_PATH: audio_volume},
    timeout=120,
)
def verify_audio(version: str, book_ids: list[str]) -> dict:
    import os
    sys.path.insert(0, "/app")

    from src.books import get_chapter_counts
    from src.config import settings

    chapter_counts = get_chapter_counts(version)
    voice_alias = settings.get_voice_alias()

    missing = []
    present = []
    empty = []

    for book_id in book_ids:
        n_chapters = chapter_counts.get(book_id)
        if not n_chapters:
            continue
        for chapter in range(1, n_chapters + 1):
            filename = f"{book_id}_{chapter}.m4a"
            parts = [VOLUME_AUDIO_PATH, "m4a", version] + \
                ([voice_alias] if voice_alias else []) + [book_id, filename]
            path = os.path.join(*parts)
            if os.path.exists(path):
                if os.path.getsize(path) == 0:
                    empty.append(f"{book_id}/{chapter}")
                else:
                    present.append(f"{book_id}/{chapter}")
            else:
                # Check for segment files: {book}_{chapter}_part*_v*.m4a
                dir_parts = [VOLUME_AUDIO_PATH, "m4a", version] + \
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


@app.local_entrypoint()
def main(
    version:    str = "web",
    start_book: Optional[str] = None,
    end_book:   Optional[str] = None,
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

    print(
        f"\n🔍 Verifying audio — version={version}  books={books[0]}→{books[-1]}\n")

    result = verify_audio.remote(version=version, book_ids=books)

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
