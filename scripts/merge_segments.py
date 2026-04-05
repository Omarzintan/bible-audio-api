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
from collections import OrderedDict

from pydub import AudioSegment

AUDIO_DIR = "audio/m4a/kjv/default"
DB_PATH = "data/kjv/default/audio_timestamps.db"
PAUSE_MS = 650

CHAPTERS = [
    {"prefix": "ps_119", "book": "ps", "chapter": 119},
    {"prefix": "1kgs_8", "book": "1kgs", "chapter": 8},
]


def resolve_audio_path(file_path):
    """Try file_path as-is, then with audio/ prefix, then by filename in AUDIO_DIR."""
    if os.path.exists(file_path):
        return file_path
    with_audio_prefix = os.path.join("audio", file_path)
    if os.path.exists(with_audio_prefix):
        return with_audio_prefix
    by_name = os.path.join(AUDIO_DIR, os.path.basename(file_path))
    if os.path.exists(by_name):
        return by_name
    return None


def process_chapter(prefix, book, chapter, dry_run):
    print(
        f"\n{'[DRY RUN] ' if dry_run else ''}Processing {prefix} ({book} {chapter})")

    conn = sqlite3.connect(DB_PATH)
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
        resolved = resolve_audio_path(file_path)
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
    first_segment_path = resolve_audio_path(list(segments.keys())[0])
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
    args = parser.parse_args()

    if not os.path.exists(DB_PATH):
        print(f"ERROR: Database not found at {DB_PATH}")
        return

    if not os.path.isdir(AUDIO_DIR):
        print(f"ERROR: Audio directory not found: {AUDIO_DIR}")
        return

    if not args.dry_run:
        backup_path = DB_PATH + ".bak"
        shutil.copy2(DB_PATH, backup_path)
        print(f"Database backed up to: {backup_path}")

    for ch in CHAPTERS:
        process_chapter(ch["prefix"], ch["book"], ch["chapter"], args.dry_run)

    print("\nDone.")


if __name__ == "__main__":
    main()
