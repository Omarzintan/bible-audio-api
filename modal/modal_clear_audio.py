"""
Delete all audio files (.m4a, .wav) from the bible-audio Modal Volume.
Database files (.db) are preserved.

Usage:
    modal run modal/modal_clear_audio.py              # dry-run (preview only)
    modal run modal/modal_clear_audio.py --delete     # actually delete
    modal run modal/modal_clear_audio.py --delete --path m4a/web/default  # specific subpath
"""

import modal
import os

audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=False)
VOLUME_AUDIO_PATH = "/vol/audio"

AUDIO_EXTENSIONS = {".m4a", ".wav"}

app = modal.App("bible-audio-clear")

image = modal.Image.debian_slim(python_version="3.10")


@app.function(
    image=image,
    volumes={VOLUME_AUDIO_PATH: audio_volume},
    timeout=300,
)
def clear_audio_files(dry_run: bool = True, subpath: str = "") -> dict:
    root_path = os.path.join(VOLUME_AUDIO_PATH, subpath) if subpath else VOLUME_AUDIO_PATH
    deleted = []
    skipped = []

    for root, dirs, files in os.walk(root_path):
        for filename in files:
            if os.path.splitext(filename)[1].lower() in AUDIO_EXTENSIONS:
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
def main(delete: bool = False, path: str = ""):
    dry_run = not delete
    mode = "DRY RUN" if dry_run else "DELETE"
    scope = f"/{path}" if path else "/ (everything)"
    print(f"\n🗑️  Audio Clear — {mode}  scope={scope}")

    result = clear_audio_files.remote(dry_run=dry_run, subpath=path)

    entries = result["skipped"] if dry_run else result["deleted"]
    total_mb = sum(mb for _, mb in entries)

    for file_path, mb in entries:
        action = "would delete" if dry_run else "deleted"
        print(f"  {action}: {file_path}  ({mb:.1f} MB)")

    verb = "Would free" if dry_run else "Freed"
    print(f"\n  {len(entries)} files  |  {verb} {total_mb:.1f} MB")
    if dry_run:
        print("\n  Re-run with --delete to actually remove them.")
