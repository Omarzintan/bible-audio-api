"""
Modal-based Bible audio generation pipeline.

Runs book-level parallel generation on Modal using Kokoro-ONNX (no ElevenLabs required).
Audio files and timestamps are written to Modal Volumes and can be downloaded manually.

Usage:
    modal run modal/modal_generate_kokoro.py                          # full WEB Bible
    modal run modal/modal_generate_kokoro.py --start-book mat         # New Testament
    modal run modal/modal_generate_kokoro.py --start-book mat --end-book jhn
    modal run modal/modal_generate_kokoro.py --dry-run                # preview only

Setup (first time):
    pip install modal
    modal setup
    python modal_upload_data.py                         # upload bible.db files to Volume
"""

import modal
import os
import sys
from typing import Optional

# ---------------------------------------------------------------------------
# Volumes
# ---------------------------------------------------------------------------

# Bible text databases (bible.db per version) — populated by modal_upload_data.py
data_volume = modal.Volume.from_name("bible-data", create_if_missing=True)

# Kokoro ONNX model weights — downloaded on first run, reused thereafter
model_volume = modal.Volume.from_name("kokoro-model", create_if_missing=True)

# Generated audio files + audio_timestamps.db — download manually after run
audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=True)

VOLUME_DATA_PATH = "/vol/data"
VOLUME_MODEL_PATH = "/vol/model"
VOLUME_AUDIO_PATH = "/vol/audio"

# ---------------------------------------------------------------------------
# Image
# ---------------------------------------------------------------------------

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg")
    .pip_install_from_requirements("requirements.txt")
    .add_local_dir("src", remote_path="/app/src")
    .add_local_file("apps/pipeline/tricycle_alignment.py", remote_path="/app/tricycle_alignment.py")
)

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = modal.App("bible-audio-generation", image=image)

# ---------------------------------------------------------------------------
# Helper: download Kokoro model weights into the model volume (run once)
# ---------------------------------------------------------------------------


@app.function(
    volumes={VOLUME_MODEL_PATH: model_volume},
    timeout=600,
)
def download_kokoro_model():
    """Download Kokoro ONNX model weights into the model volume. Run once."""
    import urllib.request

    BASE_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
    files = {
        "kokoro-v1.0.onnx": f"{BASE_URL}/kokoro-v1.0.onnx",
        "voices-v1.0.bin":  f"{BASE_URL}/voices-v1.0.bin",
    }

    os.makedirs(VOLUME_MODEL_PATH, exist_ok=True)
    all_cached = all(os.path.exists(os.path.join(VOLUME_MODEL_PATH, f))
                     for f in files)
    if all_cached:
        print("✅ Kokoro model already cached in volume.")
        return

    for filename, url in files.items():
        dest = os.path.join(VOLUME_MODEL_PATH, filename)
        if os.path.exists(dest):
            print(f"⏭️  Already exists: {filename}")
            continue
        print(f"⬇️  Downloading {filename} ...")
        urllib.request.urlretrieve(url, dest)
        print(f"✅ Saved: {dest}")

    model_volume.commit()
    print("✅ Kokoro model downloaded and saved to volume.")


# ---------------------------------------------------------------------------
# Core: process one book
# ---------------------------------------------------------------------------

@app.function(
    volumes={
        VOLUME_DATA_PATH:  data_volume,
        VOLUME_MODEL_PATH: model_volume,
        VOLUME_AUDIO_PATH: audio_volume,
    },
    cpu=4,
    timeout=7200,  # 2 hours — long books like Psalms/Isaiah
)
def process_book(book_id: str, version: str, kokoro_voice: str, kokoro_speed: float, skip_existing: bool = False) -> dict:
    """Process all chapters of a single book using Kokoro TTS (no forced alignment)."""
    import asyncio
    os.chdir("/app")

    # Point settings at the volume paths via env vars before importing
    os.environ["BASE_DATA_PATH"] = VOLUME_DATA_PATH
    os.environ["AUDIO_STORAGE_PATH"] = VOLUME_AUDIO_PATH

    sys.path.insert(0, "/app")

    from tricycle_alignment import run_with_config
    from src.books import get_chapter_counts

    chapter_counts = get_chapter_counts(version)
    n_chapters = chapter_counts.get(book_id)
    if not n_chapters:
        return {"book_id": book_id, "status": "skipped", "reason": "unknown book"}

    chapters = list(range(1, n_chapters + 1))
    print(
        f"📖 Processing {book_id} ({n_chapters} chapters) — version={version}, voice={kokoro_voice}")

    config = {
        "book":                   book_id,
        "chapters":               chapters,
        "bible_version":          version,
        "tts_backend":            "kokoro",
        "kokoro_voice":           kokoro_voice,
        "kokoro_speed":           kokoro_speed,
        "kokoro_model_path":      os.path.join(VOLUME_MODEL_PATH, "kokoro-v1.0.onnx"),
        "kokoro_voices_path":     os.path.join(VOLUME_MODEL_PATH, "voices-v1.0.bin"),
        "skip_alignment":         True,
        "skip_existing":          skip_existing,
        "regenerate_existing_audio": False,
        "parallel_processing":    True,
        "max_concurrent":         4,
    }

    try:
        run_with_config(config)
        audio_volume.commit()
        data_volume.commit()
        print(f"✅ {book_id} complete")
        return {"book_id": book_id, "status": "success", "chapters": n_chapters}
    except Exception as e:
        print(f"❌ {book_id} failed: {e}")
        return {"book_id": book_id, "status": "failed", "error": str(e)}


# ---------------------------------------------------------------------------
# Local entrypoint
# ---------------------------------------------------------------------------

@app.local_entrypoint()
def main(
    version:       str = "web",
    start_book:    Optional[str] = None,
    end_book:      Optional[str] = None,
    kokoro_voice:  str = "bm_george",
    kokoro_speed:  float = 0.80,
    skip_existing: bool = False,
    dry_run:       bool = False,
):
    from src.books import get_books, get_chapter_counts

    all_books = get_books(version)
    chapter_counts = get_chapter_counts(version)

    # Resolve book range
    if start_book:
        if start_book not in all_books:
            print(f"❌ Unknown book '{start_book}' for version '{version}'")
            sys.exit(1)
        start_idx = all_books.index(start_book)
        end_idx = all_books.index(end_book) + 1 if end_book else len(all_books)
        books = all_books[start_idx:end_idx]
    else:
        books = all_books

    total_chapters = sum(chapter_counts[b] for b in books)
    print(f"\n📖 Bible Audio Generation on Modal")
    print(f"   Version  : {version}")
    print(f"   Books    : {len(books)}  ({books[0]} → {books[-1]})")
    print(f"   Chapters : {total_chapters}")
    print(f"   Voice    : {kokoro_voice}  speed={kokoro_speed}")
    print(f"   Skip existing: {skip_existing}")
    print(f"   Volumes  : bible-data | kokoro-model | bible-audio\n")

    if dry_run:
        for b in books:
            print(f"  {b:8s}  {chapter_counts[b]} chapters")
        return

    # Fan out — one Modal container per book
    results = list(process_book.starmap(
        [(b, version, kokoro_voice, kokoro_speed, skip_existing)
         for b in books]
    ))

    succeeded = [r for r in results if r["status"] == "success"]
    failed = [r for r in results if r["status"] == "failed"]

    print(f"\n{'='*50}")
    print(f"✅ Succeeded: {len(succeeded)} books")
    if failed:
        print(f"❌ Failed   : {len(failed)} books")
        for r in failed:
            print(f"   {r['book_id']}: {r.get('error', '?')}")
    print(f"{'='*50}\n")
    print("Audio files are in the 'bible-audio' Modal Volume.")
    print("Download with:  modal volume get bible-audio / ./audio_output")

    if failed:
        sys.exit(1)
