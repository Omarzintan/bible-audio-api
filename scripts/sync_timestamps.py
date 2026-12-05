"""
Sync chapter JSON backups into a local SQLite audio_timestamps.db.

Usage:
    python scripts/sync_timestamps.py --chapters-dir /tmp/kjv_chapters/chapters --db-path /tmp/kjv_timestamps.db
    python scripts/sync_timestamps.py --chapters-dir /tmp/web_chapters/chapters --db-path /tmp/web_timestamps.db
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.database import save_chapter_timestamps


def main():
    parser = argparse.ArgumentParser(description="Sync chapter JSON backups into a local SQLite DB.")
    parser.add_argument("--chapters-dir", required=True, help="Path to the downloaded chapters/ directory")
    parser.add_argument("--db-path", required=True, help="Output SQLite DB path (e.g. /tmp/kjv_timestamps.db)")
    args = parser.parse_args()

    chapters_dir = args.chapters_dir
    db_path = args.db_path

    if not os.path.isdir(chapters_dir):
        print(f"Error: chapters-dir '{chapters_dir}' does not exist.")
        sys.exit(1)

    files = sorted(f for f in os.listdir(chapters_dir) if f.endswith(".json"))
    if not files:
        print(f"No JSON files found in {chapters_dir}")
        sys.exit(1)

    print(f"Syncing {len(files)} chapters to {db_path}...")
    for i, filename in enumerate(files, 1):
        with open(os.path.join(chapters_dir, filename)) as f:
            data = json.load(f)
        qa_status = "passed" if data.get("status") == "completed" else "flagged"
        save_chapter_timestamps(db_path, data, qa_status=qa_status)
        if i % 100 == 0:
            print(f"  {i}/{len(files)} done...")

    print(f"Complete — {len(files)} chapters synced to {db_path}")


if __name__ == "__main__":
    main()
