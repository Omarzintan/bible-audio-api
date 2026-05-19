"""
Convert MP3 files from WEB_NT_Audio and WEB_OT_Audio to M4A format
and reorganize into the default2 directory structure.

Source format: {book_number}_{book_name}_{chapter}.mp3 (e.g., 40_Matt_01.mp3)
Target format: audio/m4a/web/default2/{book_id}/{book_id}_{chapter}.m4a (e.g., mat_1.m4a)
"""

import os
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pydub import AudioSegment

# Map book names from MP3 filenames to WEB book IDs
BOOK_NAME_TO_ID = {
    # Old Testament
    "Genesis": "gen",
    "Exodus": "exo",
    "Leviticus": "lev",
    "Numbers": "num",
    "Deuteronomy": "deu",
    "Joshua": "jos",
    "Judges": "jdg",
    "Ruth": "rut",
    "1Samuel": "1sa",
    "2Samuel": "2sa",
    "1Kings": "1ki",
    "2Kings": "2ki",
    "1Chronicles": "1ch",
    "2Chronicles": "2ch",
    "Ezra": "ezr",
    "Nehemiah": "neh",
    "Esther": "est",
    "Job": "job",
    "Psalm": "psa",
    "Prov": "pro",
    "Ecclesiastes": "ecc",
    "Song_of_Solomon": "sng",
    "Isaiah": "isa",
    "Jeremiah": "jer",
    "Lam": "lam",
    "Ezekiel": "ezk",
    "Daniel": "dan",
    "Hosea": "hos",
    "Joel": "jol",
    "Amos": "amo",
    "Obadiah": "oba",
    "Jonah": "jon",
    "Micah": "mic",
    "Nahum": "nam",
    "Habakkuk": "hab",
    "Zephaniah": "zep",
    "Haggai": "hag",
    "Zechariah": "zec",
    "Malachi": "mal",
    # New Testament
    "Matt": "mat",
    "Mark": "mrk",
    "Luke": "luk",
    "John": "jhn",
    "Acts": "act",
    "Romans": "rom",
    "1Cor": "1co",
    "2Cor": "2co",
    "Gal": "gal",
    "Ephesians": "eph",
    "Philippians": "php",
    "Colossians": "col",
    "1Thessa": "1th",
    "2Thessa": "2th",
    "1Timothy": "1ti",
    "2Timothy": "2ti",
    "Titus": "tit",
    "Philemon": "phm",
    "Hebrews": "heb",
    "James": "jas",
    "1Peter": "1pe",
    "2Peter": "2pe",
    "1John": "1jn",
    "2John": "2jn",
    "3John": "3jn",
    "Jude": "jud",
    "Revelation": "rev",
}

SOURCE_DIRS = [
    "audio/m4a/web/WEB_OT_Audio",
    "audio/m4a/web/WEB_NT_Audio",
]

TARGET_BASE = "audio/m4a/web/default2"


def parse_filename(filename):
    """
    Parse filename like '40_Matt_01.mp3' or '01_Genesis_01.mp3' or '57_Philemon.mp3'
    or '22_Song_of_Solomon_02.mp3'
    Returns (book_id, chapter) or (book_id, None) for single-chapter books
    """
    # Pattern: {number}_{book_name}_{chapter}.mp3 or {number}_{book_name}.mp3
    # Remove .mp3 extension
    name = filename.replace(".mp3", "")

    # Split by underscore
    parts = name.split("_")

    if len(parts) < 2:
        return None, None

    # Book number is always first part
    # Chapter number (if present) is always last part
    book_number = parts[0]
    chapter = None

    # Check if last part is a chapter number
    try:
        chapter = int(parts[-1].lstrip('0') or '0')
        # Remove book number and chapter from parts to get book name
        book_name_parts = parts[1:-1]
    except ValueError:
        # Last part is not a number, so it's part of the book name (single-chapter book)
        book_name_parts = parts[1:]

    # Join remaining parts to form book name
    book_name = "_".join(book_name_parts)

    # Special case: Lamentations (Lam1, Lam2, etc.)
    if book_name.startswith("Lam") and len(book_name) > 3 and book_name[3:].isdigit():
        try:
            chapter = int(book_name[3:])
            book_name = "Lam"
        except ValueError:
            pass  # Keep original book_name and chapter
    # Also handle case where book_name is exactly "Lam" from the mapping
    elif book_name == "Lam":
        pass  # Already correct, chapter already set if present

    book_id = BOOK_NAME_TO_ID.get(book_name)
    return book_id, chapter


def convert_mp3_to_m4a(source_path, target_path):
    """Convert MP3 to M4A using pydub"""
    audio = AudioSegment.from_mp3(source_path)
    audio.export(target_path, format="mp4", codec="aac")


def process_file(source_path, filename, target_base):
    """Process a single MP3 file. Returns (status, message)."""
    book_id, chapter = parse_filename(filename)

    if not book_id:
        return "error", f"Could not parse filename: {filename}"

    # Create book directory
    book_dir = os.path.join(target_base, book_id)
    os.makedirs(book_dir, exist_ok=True)

    # Determine target filename
    if chapter is not None:
        target_filename = f"{book_id}_{chapter}.m4a"
    else:
        # Single-chapter book - assume chapter 1
        target_filename = f"{book_id}_1.m4a"

    target_path = os.path.join(book_dir, target_filename)

    # Skip if already exists
    if os.path.exists(target_path):
        return "skipped", f"{filename} (already exists)"

    # Convert
    try:
        convert_mp3_to_m4a(source_path, target_path)
        return "success", f"{filename} -> {target_filename}"
    except Exception as e:
        return "error", f"Error converting {filename}: {e}"


def main():
    parser = argparse.ArgumentParser(
        description="Convert MP3 files to M4A and reorganize directory structure")
    parser.add_argument("--threads", type=int, default=4,
                        help="Number of threads for parallel conversion (default: 4)")
    args = parser.parse_args()

    # Create target base directory
    os.makedirs(TARGET_BASE, exist_ok=True)

    # Collect all files to process
    files_to_process = []

    for source_dir in SOURCE_DIRS:
        if not os.path.isdir(source_dir):
            print(f"Skipping missing directory: {source_dir}")
            continue

        print(f"Scanning: {source_dir}")

        for filename in os.listdir(source_dir):
            if not filename.endswith(".mp3"):
                continue

            source_path = os.path.join(source_dir, filename)
            files_to_process.append((source_path, filename))

    print(f"\nFound {len(files_to_process)} MP3 files to process")
    print(f"Using {args.threads} threads\n")

    # Process in parallel
    processed = 0
    skipped = 0
    errors = []

    with ThreadPoolExecutor(max_workers=args.threads) as executor:
        futures = {
            executor.submit(process_file, src, fname, TARGET_BASE): (src, fname)
            for src, fname in files_to_process
        }

        for future in as_completed(futures):
            status, message = future.result()
            src, fname = futures[future]

            if status == "success":
                print(f"  ✅ {message}")
                processed += 1
            elif status == "skipped":
                print(f"  ⊘ {message}")
                skipped += 1
            else:
                print(f"  ❌ {message}")
                errors.append(message)

    print(f"\n{'='*60}")
    print(f"Processed: {processed}")
    print(f"Skipped: {skipped}")
    print(f"Errors: {len(errors)}")

    if errors:
        print("\nErrors:")
        for err in errors:
            print(f"  - {err}")


if __name__ == "__main__":
    main()
