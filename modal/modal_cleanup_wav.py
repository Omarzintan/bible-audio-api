"""
Delete all .wav files from the bible-audio Modal Volume.

Usage:
    modal run modal_cleanup_wav.py              # dry-run (preview only)
    modal run modal_cleanup_wav.py --delete     # actually delete
"""

import modal
import os
from typing import Optional

audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=False)
VOLUME_AUDIO_PATH = "/vol/audio"

app = modal.App("bible-audio-cleanup")

image = modal.Image.debian_slim(python_version="3.10")


@app.function(
    image=image,
    volumes={VOLUME_AUDIO_PATH: audio_volume},
    timeout=300,
)
def delete_wav_files(dry_run: bool = True) -> dict:
    deleted = []
    skipped = []

    for root, dirs, files in os.walk(VOLUME_AUDIO_PATH):
        for filename in files:
            if filename.endswith(".wav"):
                path = os.path.join(root, filename)
                size_mb = os.path.getsize(path) / (1024 * 1024)
                if dry_run:
                    skipped.append((path, size_mb))
                else:
                    os.remove(path)
                    deleted.append((path, size_mb))

    if not dry_run:
        audio_volume.commit()

    return {"deleted": deleted, "skipped": skipped, "dry_run": dry_run}


@app.local_entrypoint()
def main(delete: bool = False):
    dry_run = not delete
    mode = "DRY RUN" if dry_run else "DELETE"
    print(f"\n🧹 WAV Cleanup — {mode}")

    result = delete_wav_files.remote(dry_run=dry_run)

    entries = result["skipped"] if dry_run else result["deleted"]
    total_mb = sum(mb for _, mb in entries)

    for path, mb in entries:
        action = "would delete" if dry_run else "deleted"
        print(f"  {action}: {path}  ({mb:.1f} MB)")

    verb = "Would free" if dry_run else "Freed"
    print(f"\n  {len(entries)} files  |  {verb} {total_mb:.1f} MB")
    if dry_run:
        print("\n  Re-run with --delete to actually remove them.")
