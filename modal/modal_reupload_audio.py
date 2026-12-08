"""
Re-upload audio files from the bible-audio Modal volume to Cloudflare R2.

Use when R2 contains stale/wrong audio for specific chapters while the Modal
volume has the correct files (e.g., pilot chapters overwritten by an older
render).

Usage:
    modal run modal/modal_reupload_audio.py --version web --voice marcus \
        --chapters "gen/1,psa/23,pro/3,rom/8,1pe/1,2ch/23,2ch/33"

    modal run modal/modal_reupload_audio.py --version web --voice marcus \
        --chapters "gen/1" --dry-run
"""

import modal
import os
import sys

audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=False)
VOLUME_AUDIO_PATH = "/vol/audio"

app = modal.App("bible-audio-reupload")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install("boto3")
    .add_local_dir("src", remote_path="/app/src")
)


@app.function(
    image=image,
    volumes={VOLUME_AUDIO_PATH: audio_volume},
    secrets=[modal.Secret.from_name("r2-credentials")],
    timeout=600,
)
def reupload_chapters(version: str, voice: str, chapters: list, dry_run: bool) -> dict:
    import sys as _sys
    _sys.path.insert(0, "/app")
    from src.r2_utils import upload_file_to_r2

    results = {"uploaded": [], "missing": [], "failed": []}
    for spec in chapters:
        parts = spec.split("/")
        if len(parts) != 2 or not all(parts):
            print(f"  Invalid chapter spec: {spec}")
            results["failed"].append(spec)
            continue
        book, chapter = parts
        vol_path = f"{VOLUME_AUDIO_PATH}/m4a/{version}/{voice}/{book}/{book}_{chapter}.m4a"
        r2_key = f"audio/{version}/{voice}/{book}/{book}_{chapter}.m4a"
        if not os.path.exists(vol_path):
            print(f"  MISSING on volume: {vol_path}")
            results["missing"].append(spec)
            continue
        if dry_run:
            print(f"  [DRY RUN] would upload {vol_path} -> r2://bible-audio/{r2_key}")
            results["uploaded"].append(spec)
            continue
        ok = upload_file_to_r2(vol_path, r2_key)
        if ok:
            print(f"  Uploaded {spec} -> {r2_key}")
            results["uploaded"].append(spec)
        else:
            print(f"  FAILED {spec}")
            results["failed"].append(spec)
    return results


@app.local_entrypoint()
def main(version: str = "web", voice: str = "marcus", chapters: str = "", dry_run: bool = False):
    for s in (version, voice):
        if ".." in s or "/" in s:
            print(f"Invalid value: {s}")
            sys.exit(1)
    specs = [c.strip() for c in chapters.split(",") if c.strip()]
    if not specs:
        print("No chapters specified. Use --chapters \"book/ch,book/ch,...\"")
        sys.exit(1)
    print(f"\nRe-uploading {len(specs)} chapters: {version}/{voice}  dry_run={dry_run}\n")
    res = reupload_chapters.remote(version, voice, specs, dry_run)
    print(f"\nuploaded={len(res['uploaded'])}  missing={len(res['missing'])}  failed={len(res['failed'])}")
    if res["missing"]:
        print("missing:", res["missing"])
    if res["failed"]:
        print("failed:", res["failed"])
        sys.exit(1)
