"""
Modal-based Bible audio generation pipeline — Ultra-Lean ElevenLabs.

Runs chapter-level parallel generation on Modal using ElevenLabs TTS
and forced alignment. Audio files are written to the shared bible-audio
Modal Volume, and timestamps are written to the bible-data Volume.

Usage:
    modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json
    modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --book jas
    modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --book jas --chapter 1 --force
    modal run modal/modal_generate_elevenlabs.py --config configs/web_marcus.json --dry-run
"""

import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import modal

# ---------------------------------------------------------------------------
# Volumes
# ---------------------------------------------------------------------------

data_volume = modal.Volume.from_name("bible-data", create_if_missing=True)
audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=True)

VOLUME_DATA_PATH = "/vol/data"
VOLUME_AUDIO_PATH = "/vol/audio"

# ---------------------------------------------------------------------------
# Lightweight CPU Image (No GPU, No PyTorch)
# ---------------------------------------------------------------------------

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg")
    .pip_install(
        "elevenlabs>=1.0.0",
        "pydub",
        "sqlalchemy",
        "pydantic",
        "pydantic-settings",
        "requests",
        "tqdm",
        "boto3",
    )
    .add_local_dir("src", remote_path="/app/src")
    .add_local_dir("configs", remote_path="/app/configs")
)

# ---------------------------------------------------------------------------
# App Definition
# ---------------------------------------------------------------------------

app = modal.App("bible-audio-elevenlabs", image=image)

# ---------------------------------------------------------------------------
# Chapter Task Worker
# ---------------------------------------------------------------------------


@app.function(
    max_containers=10,  # Caps max concurrent containers across calls
    volumes={
        VOLUME_DATA_PATH: data_volume,
        VOLUME_AUDIO_PATH: audio_volume,
    },
    secrets=[
        modal.Secret.from_name("elevenlabs"),
        modal.Secret.from_name("r2-credentials"),
    ],
    timeout=600,
)
def generate_chapter_task(
    config_dict: Dict[str, Any],
    book_id: str,
    chapter_num: int,
) -> Dict[str, Any]:
    """Process a single chapter on Modal CPU container."""
    os.chdir("/app")
    sys.path.insert(0, "/app")

    from src.elevenlabs_pipeline import (
        check_chapter_completed,
        get_chapter_verses,
        process_chapter,
        save_chapter_timestamps,
    )
    from src.pipeline_config import GenerationConfig

    config = GenerationConfig(**config_dict)

    verses = get_chapter_verses(
        config=config,
        book_id=book_id,
        chapter_num=chapter_num,
        base_data_path=VOLUME_DATA_PATH,
    )
    if not verses:
        return {
            "book": book_id,
            "chapter": chapter_num,
            "status": "error",
            "message": "No verses found in bible.db",
        }

    # Check if already completed
    if config.skip_existing and not config.force and not config.realign_only:
        if check_chapter_completed(
            config=config,
            book_id=book_id,
            chapter_num=chapter_num,
            expected_verse_count=len(verses),
            base_data_path=VOLUME_DATA_PATH,
            base_audio_path=VOLUME_AUDIO_PATH,
        ):
            return {
                "book": book_id,
                "chapter": chapter_num,
                "status": "skipped",
                "message": "Already generated",
            }

    # Execute chapter processing (synthesis + alignment + inline validation + DB persistence + JSON backup)
    result = process_chapter(
        config=config,
        book_id=book_id,
        chapter_num=chapter_num,
        base_data_path=VOLUME_DATA_PATH,
        base_audio_path=VOLUME_AUDIO_PATH,
    )

    # Commit volume changes
    audio_volume.commit()
    data_volume.commit()

    # Upload directly to Cloudflare R2 if enabled in config
    if config.upload_to_r2 and result.get("status") in ("completed", "flagged"):
        from src.r2_utils import upload_file_to_r2
        full_audio_path = config.get_audio_full_path(
            book_id, chapter_num, base_audio_path=VOLUME_AUDIO_PATH)
        r2_key = config.get_r2_key(book_id, chapter_num)
        uploaded = upload_file_to_r2(full_audio_path, r2_key)
        result["r2_uploaded"] = uploaded
        if uploaded:
            print(f"  ☁️  [{book_id} {chapter_num}] Uploaded to R2: {r2_key}")
        else:
            print(
                f"  ⚠️  [{book_id} {chapter_num}] Failed to upload to R2: {r2_key}")

    return result


@app.function(
    volumes={VOLUME_DATA_PATH: data_volume},
    timeout=300,
)
def sync_all_chapters_to_db(config_dict: Dict[str, Any]) -> int:
    """Sync all standalone chapter JSON files into audio_timestamps.db."""
    os.chdir("/app")
    sys.path.insert(0, "/app")

    from src.pipeline_config import GenerationConfig
    from src.elevenlabs_pipeline import save_chapter_timestamps_to_db

    config = GenerationConfig(**config_dict)
    chapters_dir = os.path.join(
        VOLUME_DATA_PATH,
        config.bible_version,
        config.voice_alias,
        "chapters",
    )
    if not os.path.exists(chapters_dir):
        return 0

    count = 0
    for filename in os.listdir(chapters_dir):
        if not filename.endswith(".json"):
            continue
        filepath = os.path.join(chapters_dir, filename)
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        qa_status = "passed" if data.get(
            "status") == "completed" else "flagged"
        save_chapter_timestamps_to_db(
            config=config,
            timestamps_data=data,
            qa_status=qa_status,
            base_data_path=VOLUME_DATA_PATH,
        )
        count += 1

    data_volume.commit()
    return count


@app.function(
    secrets=[modal.Secret.from_name("elevenlabs")],
    timeout=60,
)
def check_quota_preflight_task(min_characters: Optional[int] = None) -> Dict[str, Any]:
    """Run quota pre-flight check using Modal's elevenlabs secret."""
    import os
    from src.elevenlabs_pipeline import check_quota_preflight

    key = os.environ.get("ELEVENLABS_API_KEY")
    can_proceed, remaining, message = check_quota_preflight(
        api_key=key, min_characters=min_characters)
    return {"can_proceed": can_proceed, "remaining": remaining, "message": message}


# ---------------------------------------------------------------------------
# Local Entrypoint
# ---------------------------------------------------------------------------


@app.local_entrypoint()
def main(
    config: str = "configs/web_marcus.json",
    book: Optional[str] = None,
    chapter: Optional[int] = None,
    start_book: Optional[str] = None,
    end_book: Optional[str] = None,
    skip_existing: bool = True,
    force: bool = False,
    realign_only: bool = False,
    alignment_mode: Optional[str] = None,
    upload_r2: bool = False,
    min_quota_chars: Optional[int] = None,
    concurrency_limit: Optional[int] = None,
    dry_run: bool = False,
):
    """
    Main orchestration entrypoint for ElevenLabs audio generation.
    """
    from src.books import get_books, get_chapter_counts
    from src.pipeline_config import GenerationConfig

    # 1. Load config
    overrides = {
        "skip_existing": skip_existing,
        "force": force,
        "realign_only": realign_only,
    }
    if alignment_mode:
        overrides["alignment_mode"] = alignment_mode
    if upload_r2:
        overrides["upload_to_r2"] = True
    if min_quota_chars is not None:
        overrides["min_quota_characters"] = min_quota_chars
    if concurrency_limit:
        overrides["concurrency_limit"] = concurrency_limit
    if start_book:
        overrides["start_book"] = start_book
    if end_book:
        overrides["end_book"] = end_book

    gen_config = GenerationConfig.load_from_file(config, overrides=overrides)

    all_books = get_books(gen_config.bible_version)
    chapter_counts = get_chapter_counts(gen_config.bible_version)

    # 2. Resolve target books
    if book:
        book_clean = book.lower()
        if book_clean not in all_books:
            print(
                f"❌ Unknown book '{book}' for version '{gen_config.bible_version}'")
            print(f"Available books: {', '.join(all_books[:10])}...")
            sys.exit(1)
        target_books = [book_clean]
    elif gen_config.books:
        target_books = [b.lower() for b in gen_config.books]
    else:
        s_book = gen_config.start_book or all_books[0]
        e_book = gen_config.end_book or all_books[-1]
        if s_book not in all_books or e_book not in all_books:
            print(f"❌ Invalid book range: {s_book} to {e_book}")
            sys.exit(1)
        s_idx = all_books.index(s_book)
        e_idx = all_books.index(e_book) + 1
        target_books = all_books[s_idx:e_idx]

    # 3. Build chapter tasks
    tasks: List[Tuple[Dict[str, Any], str, int]] = []
    config_dict = gen_config.model_dump()

    for b in target_books:
        n_ch = chapter_counts.get(b, 0)
        if chapter:
            if 1 <= chapter <= n_ch:
                tasks.append((config_dict, b, chapter))
            else:
                print(f"❌ Chapter {chapter} out of range for {b} (1-{n_ch})")
                sys.exit(1)
        else:
            for ch in range(1, n_ch + 1):
                tasks.append((config_dict, b, ch))

    print(f"\n🎙️  ElevenLabs Bible Audio Generation")
    print(f"   Config file       : {config}")
    print(f"   Translation       : {gen_config.bible_version}")
    print(
        f"   Voice Alias       : {gen_config.voice_alias} ({gen_config.voice_id})")
    print(f"   Model ID          : {gen_config.model_id}")
    print(
        f"   Books             : {len(target_books)} ({target_books[0]} -> {target_books[-1]})")
    print(f"   Total Chapters    : {len(tasks)}")
    print(f"   Concurrency Limit : {gen_config.concurrency_limit}")
    print(f"   Skip Existing     : {gen_config.skip_existing}")
    print(f"   Force Rerun       : {gen_config.force}")
    print(f"   Realign Only      : {gen_config.realign_only}")
    print(f"   Alignment Mode    : {gen_config.alignment_mode}")
    if gen_config.min_quota_characters is not None:
        print(
            f"   Min Quota Barrier : {gen_config.min_quota_characters:,} characters")
    print(f"   Upload to R2      : {gen_config.upload_to_r2}")
    print(f"   Container Type    : CPU (Debian Slim)\n")

    if dry_run:
        print("🔍 Dry Run — Chapter list:")
        for _, b, ch in tasks:
            print(f"   • {b} chapter {ch}")
        print(f"\nTotal tasks: {len(tasks)}")
        return

    # Pre-flight quota safeguard (unless realign-only, which uses 0 TTS credits)
    if not realign_only and gen_config.min_quota_characters:
        print(
            f"🔍 Running pre-flight ElevenLabs quota check (minimum threshold: {gen_config.min_quota_characters:,})...")
        quota_res = check_quota_preflight_task.remote(
            min_characters=gen_config.min_quota_characters)
        print(f"  {quota_res['message']}")
        if not quota_res["can_proceed"]:
            print("❌ Aborting generation run due to insufficient ElevenLabs quota.")
            sys.exit(1)

    # 4. Fan out tasks
    print(f"🚀 Fanning out {len(tasks)} chapters on Modal...")
    completed = []
    skipped = []
    flagged = []
    errors = []

    for res in generate_chapter_task.starmap(tasks):
        b = res.get("book")
        ch = res.get("chapter")
        st = res.get("status")

        if st == "completed":
            completed.append(res)
            print(
                f"  ✅ [{b} {ch}] Completed (WER: {res.get('wer', 0.0):.3f}, Words: {res.get('total_words', 0)})")
        elif st == "skipped":
            skipped.append(res)
            print(f"  ⏭️  [{b} {ch}] Skipped ({res.get('message', '')})")
        elif st == "flagged":
            flagged.append(res)
            print(f"  ⚠️  [{b} {ch}] Flagged: {res.get('flags')}")
        else:
            errors.append(res)
            print(
                f"  ❌ [{b} {ch}] Error: {res.get('message', 'Unknown error')}")

    # 5. Summary
    print(f"\n{'='*55}")
    print(f"📊 Run Summary:")
    print(f"   • Completed : {len(completed)}")
    print(f"   • Skipped   : {len(skipped)}")
    print(f"   • Flagged   : {len(flagged)}")
    print(f"   • Errors    : {len(errors)}")
    print(f"{'='*55}\n")
