"""
Offline pipeline: merge multi-segment audio files and update the database.

For each chapter listed in CHAPTERS:
  1. Merge segment audio files (with 650ms pause between them) into one .m4a
  2. Recompute verse and word timestamps relative to the merged file
  3. Update verse_timestamps and word_timestamps in the database

Run from the project root:
  python scripts/merge_segments.py [--dry-run]
"""

import argparse
import glob
import os
import re
import shutil
import sqlite3
import sys
from collections import OrderedDict

from pydub import AudioSegment

PAUSE_MS = 650

# Book/chapter entries to merge — use canonical book names (e.g. "psalms", "1kings").
# Book IDs are resolved from books.BOOK_IDS based on the --version arg at runtime.
CHAPTERS = [
    {"book": "psalms", "chapter": 119},
    {"book": "1kings", "chapter": 8},
    {"book": "numbers", "chapter": 7},
    {"book": "deuteronomy", "chapter": 28},
]


def get_paths(version: str, voice_alias: str = None):
    sys.path.insert(0, ".")
    if voice_alias is None:
        from src.config import VOICE_ALIASES, Settings
        s = Settings()
        voice_alias = VOICE_ALIASES.get(
            s.elevenlabs_voice_id, s.elevenlabs_voice_id)
    parts = ["audio", "m4a", version] + ([voice_alias] if voice_alias else [])
    audio_dir = os.path.join(*parts)
    db_parts = ["data", version] + \
        ([voice_alias] if voice_alias else []) + ["audio_timestamps.db"]
    db_path = os.path.join(*db_parts)
    return audio_dir, db_path


def resolve_book_id(canonical: str, version: str) -> str:
    from src.books import BOOK_IDS
    id_map = BOOK_IDS.get(version, BOOK_IDS["kjv"])
    book_id = id_map.get(canonical)
    if not book_id:
        print(
            f"ERROR: Unknown canonical book name '{canonical}' for version '{version}'")
        sys.exit(1)
    return book_id


def resolve_audio_path(file_path, audio_dir):
    """Try file_path as-is, then with audio/ prefix, then by filename in audio_dir."""
    if os.path.exists(file_path):
        return file_path
    with_audio_prefix = os.path.join("audio", file_path)
    if os.path.exists(with_audio_prefix):
        return with_audio_prefix
    by_name = os.path.join(audio_dir, os.path.basename(file_path))
    if os.path.exists(by_name):
        return by_name
    return None


def find_segment_files(book, chapter, audio_dir):
    """Scan audio_dir/{book}/ for segment files matching {book}_{chapter}_part*_v*.m4a, sorted by part number."""
    book_dir = os.path.join(audio_dir, book)
    if not os.path.isdir(book_dir):
        return []
    prefix = f"{book}_{chapter}_part"
    files = [
        os.path.join(book_dir, f)
        for f in os.listdir(book_dir)
        if f.startswith(prefix) and f.endswith(".m4a")
    ]
    # Sort by part number extracted from filename

    def part_num(p):
        m = re.search(r"_part(\d+)", os.path.basename(p))
        return int(m.group(1)) if m else 0
    return sorted(files, key=part_num)


def process_chapter_audio_only(book, chapter, dry_run, audio_dir):
    prefix = f"{book}_{chapter}"
    print(
        f"\n{'[DRY RUN] ' if dry_run else ''}[Audio only] {prefix} ({book} {chapter})")

    segment_files = find_segment_files(book, chapter, audio_dir)
    if not segment_files:
        print(
            f"  No segment files found in {os.path.join(audio_dir, book)}/ — skipping.")
        return
    if len(segment_files) == 1:
        print(f"  Only one segment file found — nothing to merge.")
        return

    print(f"  Found {len(segment_files)} segment files:")
    for f in segment_files:
        print(f"    {f}")

    merged_audio = AudioSegment.empty()
    for i, path in enumerate(segment_files):
        audio = AudioSegment.from_file(path, format="mp4")
        if i < len(segment_files) - 1:
            audio += AudioSegment.silent(duration=PAUSE_MS)
        merged_audio += audio
        print(f"  Added segment {i + 1}: {path} ({len(audio)} ms)")

    book_dir = os.path.join(audio_dir, book)
    merged_path = os.path.join(book_dir, f"{prefix}.m4a")
    print(f"  Merged audio total duration: {len(merged_audio)} ms")
    if not dry_run:
        merged_audio.export(merged_path, format="mp4", codec="aac")
        print(f"  Written: {merged_path}")
    else:
        print(f"  [DRY RUN] Would write: {merged_path}")


def process_chapter(book, chapter, dry_run, audio_dir, db_path):
    prefix = f"{book}_{chapter}"
    print(
        f"\n{'[DRY RUN] ' if dry_run else ''}Processing {prefix} ({book} {chapter})")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # --- 1. Load all verses for this chapter from DB ---
    cursor.execute(
        "SELECT verse_ref, start_ms, end_ms, file_path "
        "FROM verse_timestamps WHERE verse_ref LIKE ? ORDER BY start_ms",
        (f"{book}.{chapter}.%",)
    )
    all_verses = cursor.fetchall()

    if not all_verses:
        print(f"  No verses found for {book}.{chapter}.* — skipping.")
        conn.close()
        return

    # Group verses by file_path, preserving insertion order (segment order)
    segments = OrderedDict()
    for v in all_verses:
        fp = v["file_path"]
        if fp not in segments:
            segments[fp] = []
        segments[fp].append(v)

    if len(segments) == 1:
        print(f"  Only one segment found — nothing to merge.")
        conn.close()
        return

    print(f"  Found {len(segments)} segments:")
    for fp in segments:
        print(f"    {fp}  ({len(segments[fp])} verses)")

    # --- 2. Merge audio ---
    merged_audio = AudioSegment.empty()
    # verse_ref -> (seg_start_ms, cumulative_offset_at_seg_start)
    verse_offset_map = {}
    cumulative_offset = 0

    for i, (file_path, seg_verses) in enumerate(segments.items()):
        resolved = resolve_audio_path(file_path, audio_dir)
        if resolved is None:
            print(f"  ERROR: Cannot find audio file: {file_path}")
            conn.close()
            return

        audio = AudioSegment.from_file(resolved, format="mp4")
        first_v = seg_verses[0]
        last_v = seg_verses[-1]
        seg_start_ms = first_v["start_ms"]

        portion = audio[first_v["start_ms"]:last_v["end_ms"]]

        # Record offset info for every verse in this segment
        for v in seg_verses:
            verse_offset_map[v["verse_ref"]] = (
                seg_start_ms, cumulative_offset)

        if i < len(segments) - 1:
            portion += AudioSegment.silent(duration=PAUSE_MS)

        merged_audio += portion
        print(f"  Merged segment {i + 1}: {resolved} "
              f"({first_v['start_ms']}–{last_v['end_ms']} ms, "
              f"slice duration {last_v['end_ms'] - seg_start_ms} ms)")

        if i < len(segments) - 1:
            cumulative_offset += last_v["end_ms"] - seg_start_ms + PAUSE_MS

    # Put merged file in the same subdirectory as the segment files
    first_segment_path = resolve_audio_path(
        list(segments.keys())[0], audio_dir)
    segment_dir = os.path.dirname(first_segment_path)
    merged_path = os.path.join(segment_dir, f"{prefix}.m4a")
    print(f"  Merged audio total duration: {len(merged_audio)} ms")

    if not dry_run:
        merged_audio.export(merged_path, format="mp4", codec="aac")
        print(f"  Written: {merged_path}")
    else:
        print(f"  [DRY RUN] Would write: {merged_path}")

    # --- 3. Compute and apply verse timestamp updates ---
    verse_updates = []
    for v in all_verses:
        seg_start_ms, cum_off = verse_offset_map[v["verse_ref"]]
        new_start = v["start_ms"] - seg_start_ms + cum_off
        new_end = v["end_ms"] - seg_start_ms + cum_off
        verse_updates.append((new_start, new_end, merged_path, v["verse_ref"]))

    print(f"  Verse timestamp updates: {len(verse_updates)}")
    if not dry_run:
        cursor.executemany(
            "UPDATE verse_timestamps SET start_ms = ?, end_ms = ?, file_path = ? WHERE verse_ref = ?",
            verse_updates
        )

    # --- 4. Compute and apply word timestamp updates ---
    cursor.execute(
        "SELECT verse_ref, word_index, start_ms, end_ms "
        "FROM word_timestamps WHERE verse_ref LIKE ?",
        (f"{book}.{chapter}.%",)
    )
    all_words = cursor.fetchall()

    word_updates = []
    for w in all_words:
        if w["verse_ref"] in verse_offset_map:
            seg_start_ms, cum_off = verse_offset_map[w["verse_ref"]]
            new_start = w["start_ms"] - seg_start_ms + cum_off
            new_end = w["end_ms"] - seg_start_ms + cum_off
            word_updates.append(
                (new_start, new_end, w["verse_ref"], w["word_index"]))

    print(f"  Word timestamp updates: {len(word_updates)}")
    if not dry_run:
        cursor.executemany(
            "UPDATE word_timestamps SET start_ms = ?, end_ms = ? "
            "WHERE verse_ref = ? AND word_index = ?",
            word_updates
        )
        conn.commit()
        print(f"  Database updated.")

    conn.close()


def main():
    parser = argparse.ArgumentParser(
        description="Merge multi-segment audio and update DB timestamps.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview without writing files or DB changes")
    parser.add_argument("--version", default="kjv",
                        help="Bible version (default: kjv)")
    parser.add_argument("--audio-only", action="store_true",
                        help="Merge audio files only — skip DB timestamp updates")
    parser.add_argument("--voice-id", type=str, default=None,
                        help="Voice alias (e.g. marcus, default)")
    args = parser.parse_args()

    audio_dir, db_path = get_paths(args.version, voice_alias=args.voice_id)
    print(f"Version  : {args.version}")
    print(f"Audio dir: {audio_dir}")
    if not args.audio_only:
        print(f"DB path  : {db_path}")

    if not os.path.isdir(audio_dir):
        print(f"ERROR: Audio directory not found: {audio_dir}")
        return

    if args.audio_only:
        for ch in CHAPTERS:
            book_id = resolve_book_id(ch["book"], args.version)
            process_chapter_audio_only(
                book_id, ch["chapter"], args.dry_run, audio_dir)
    else:
        if not os.path.exists(db_path):
            print(f"ERROR: Database not found at {db_path}")
            return
        if not args.dry_run:
            backup_path = db_path + ".bak"
            shutil.copy2(db_path, backup_path)
            print(f"Database backed up to: {backup_path}")
        for ch in CHAPTERS:
            book_id = resolve_book_id(ch["book"], args.version)
            process_chapter(book_id, ch["chapter"],
                            args.dry_run, audio_dir, db_path)

    print("\nDone.")


if __name__ == "__main__":
    main()
