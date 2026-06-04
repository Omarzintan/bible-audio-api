"""
Modal-based Bible audio generation pipeline — Chatterbox Turbo TTS.

Runs book-level parallel generation on Modal using ChatterboxTurboTTS (GPU).
Audio files are written to the shared bible-audio Modal Volume.

Usage:
    modal run modal/modal_generate_chatterbox.py                          # full WEB Bible
    modal run modal/modal_generate_chatterbox.py --start-book mat         # New Testament
    modal run modal/modal_generate_chatterbox.py --start-book mat --end-book jhn
    modal run modal/modal_generate_chatterbox.py --dry-run                # preview only

Setup (first time):
    pip install modal
    modal setup
    modal secret create hf-token HF_TOKEN=<your-huggingface-token>
    modal secret create elevenlabs ELEVENLABS_API_KEY=<your-key>
    python modal/modal_upload_data.py                # upload bible.db files (shared with Kokoro)

Voice cloning (optional, later):
    modal volume create chatterbox-voices
    modal volume put chatterbox-voices <path-to-your-reference.wav> /reference.wav
    Then pass --audio-prompt-path /vol/voices/reference.wav
"""

import modal
import os
import sys
from typing import Optional

# ---------------------------------------------------------------------------
# Volumes
# ---------------------------------------------------------------------------

# Bible text databases — shared with the Kokoro pipeline
data_volume = modal.Volume.from_name("bible-data", create_if_missing=True)

# Optional: voice reference WAV(s) for cloning — separate from Kokoro
voices_volume = modal.Volume.from_name(
    "chatterbox-voices", create_if_missing=True)

# Generated audio files — shared with Kokoro (no path clash: different voice alias)
audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=True)

VOLUME_DATA_PATH = "/vol/data"
VOLUME_VOICES_PATH = "/vol/voices"
VOLUME_AUDIO_PATH = "/vol/audio"

# ---------------------------------------------------------------------------
# Image — needs GPU + Chatterbox deps
# ---------------------------------------------------------------------------

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg")
    .pip_install_from_requirements("requirements.txt")
    .pip_install(
        "numpy>=1.24.0,<1.26.0",  # downgrade after requirements.txt — chatterbox needs <1.26
        "chatterbox-tts==0.1.6",
        "peft==0.18.0",
        "torchaudio",
    )
    .add_local_dir("src", remote_path="/app/src")
    .add_local_file("apps/pipeline/tricycle_alignment.py", remote_path="/app/tricycle_alignment.py")
)

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = modal.App("bible-audio-chatterbox", image=image)

# ---------------------------------------------------------------------------
# Debug: test Chatterbox directly (bypasses the full pipeline)
# ---------------------------------------------------------------------------


@app.function(
    gpu="a10g",
    volumes={VOLUME_VOICES_PATH: voices_volume},
    secrets=[modal.Secret.from_name("hf-token")],
    timeout=300,
)
def debug_chatterbox(audio_prompt_path: str = "/vol/voices/Marcus.wav") -> str:
    """Run a quick Chatterbox generation and return diagnostic info."""
    import numpy as np
    import io
    import torchaudio as ta
    from chatterbox.tts_turbo import ChatterboxTurboTTS

    print(f"🔬 numpy version  : {np.__version__}")
    print(f"🔬 audio_prompt   : {audio_prompt_path}")
    print(f"🔬 prompt exists  : {os.path.exists(audio_prompt_path)}")

    model = ChatterboxTurboTTS.from_pretrained(device="cuda")
    print(f"🔬 model sr       : {model.sr}")

    test_text = "The Lord is my shepherd. I shall not want."
    print(f"🔬 generating for : {test_text!r}")

    wav = model.generate(test_text, audio_prompt_path=audio_prompt_path)
    duration_s = wav.shape[-1] / model.sr
    print(f"🔬 wav shape      : {wav.shape}")
    print(f"🔬 wav dtype      : {wav.dtype}")
    print(f"🔬 wav min/max    : {wav.min():.4f} / {wav.max():.4f}")
    print(f"🔬 duration       : {duration_s:.2f}s")

    buf = io.BytesIO()
    ta.save(buf, wav, model.sr, format="wav")
    print(f"🔬 wav bytes      : {buf.tell()}")

    return f"duration={duration_s:.2f}s  shape={wav.shape}  numpy={np.__version__}"


# ---------------------------------------------------------------------------
# Core: process one book
# ---------------------------------------------------------------------------


@app.function(
    gpu="a10g",
    volumes={
        VOLUME_DATA_PATH:   data_volume,
        VOLUME_VOICES_PATH: voices_volume,
        VOLUME_AUDIO_PATH:  audio_volume,
    },
    secrets=[
        modal.Secret.from_name("hf-token"),
        modal.Secret.from_name("elevenlabs"),
    ],
    timeout=21600,  # 6 hours — long books like Psalms (150 chapters)
)
def process_book(
    book_id: str,
    version: str,
    audio_prompt_path: Optional[str],
    exaggeration: float,
    cfg_weight: float,
    skip_existing: bool = False,
    use_turbo: bool = True,
    force_realignment: bool = False,
    chunk_size: int = 120,
) -> dict:
    """Process all chapters of a single book using Chatterbox Turbo TTS."""
    import asyncio
    os.chdir("/app")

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
        f"📖 Processing {book_id} ({n_chapters} chapters) — "
        f"version={version} voice_clone={'yes' if audio_prompt_path else 'default'}"
    )

    # Fall back to the Marcus voice if no custom prompt is supplied
    resolved_prompt = audio_prompt_path or os.path.join(
        VOLUME_VOICES_PATH, "Marcus.wav")

    config = {
        "book":                          book_id,
        "chapters":                      chapters,
        "bible_version":                 version,
        "tts_backend":                   "chatterbox",
        "voice_alias":                   "marcus",
        "chatterbox_audio_prompt_path":  resolved_prompt,
        "chatterbox_exaggeration":       exaggeration,
        "chatterbox_cfg_weight":         cfg_weight,
        "chatterbox_device":             "cuda",
        "skip_alignment":                False,
        "force_realignment":              force_realignment,
        "chatterbox_use_turbo":           use_turbo,
        "chatterbox_chunk_size":          chunk_size,
        "skip_existing":                 skip_existing,
        "regenerate_existing_audio":     False,
        "parallel_processing":           False,  # GPU already saturated per book
        "max_concurrent":                1,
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
    version:           str = "web",
    start_book:        Optional[str] = None,
    end_book:          Optional[str] = None,
    audio_prompt_path: Optional[str] = None,
    exaggeration:      float = 0.5,
    cfg_weight:        float = 0.5,
    skip_existing:       bool = False,
    use_turbo:           bool = True,
    force_realignment:   bool = False,
    chunk_size:          int = 120,
    dry_run:             bool = False,
):
    from src.books import get_books, get_chapter_counts

    all_books = get_books(version)
    chapter_counts = get_chapter_counts(version)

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
    print(f"\n📖 Bible Audio Generation on Modal — Chatterbox Turbo")
    print(f"   Version      : {version}")
    print(f"   Books        : {len(books)}  ({books[0]} → {books[-1]})")
    print(f"   Chapters     : {total_chapters}")
    print(f"   Voice clone  : {audio_prompt_path or 'default'}")
    print(
        f"   Exaggeration : {exaggeration}  cfg_weight={cfg_weight}  chunk_size={chunk_size}")
    print(f"   Skip existing: {skip_existing}")
    print(f"   Turbo model  : {use_turbo}")
    print(f"   Force realign: {force_realignment}")
    print(f"   GPU          : A10G")
    print(f"   Volumes      : bible-data | chatterbox-voices | bible-audio\n")

    if dry_run:
        for b in books:
            print(f"  {b:8s}  {chapter_counts[b]} chapters")
        return

    # Fan out — one Modal container per book
    results = list(process_book.starmap(
        [
            (b, version, audio_prompt_path, exaggeration,
             cfg_weight, skip_existing, use_turbo, force_realignment, chunk_size)
            for b in books
        ]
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
