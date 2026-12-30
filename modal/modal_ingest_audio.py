"""
Generic Modal audio ingestion & M4A transcoding pipeline.

Downloads existing chapter audio files from any HTTP directory listing
(e.g. https://openbible.com/audio/souer/, hays/, gilbert/, kjv/, etc.),
transcodes them to canonical mono AAC M4A on Modal CPU containers, and writes
them to the shared `bible-audio` Modal Volume (and optionally R2).

Usage:
    # Config-driven (reads audio_source_url, bible_version, voice_alias, audio_bitrate)
    modal run modal/modal_ingest_audio.py --config configs/bsb_souer.json --dry-run
    modal run --detach modal/modal_ingest_audio.py --config configs/bsb_souer.json

    # Or point directly at any OpenBible / HTTP directory URL
    modal run modal/modal_ingest_audio.py \
      --source-url https://openbible.com/audio/hays/ \
      --version bsb --voice-alias hays --book gen --chapter 1
"""

import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import modal

audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=True)
VOLUME_AUDIO_PATH = "/vol/audio"

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg")
    .pip_install("requests", "boto3")
    .add_local_dir("src", remote_path="/app/src")
)

app = modal.App("bible-audio-ingest", image=image)


@app.function(
    max_containers=25,
    volumes={VOLUME_AUDIO_PATH: audio_volume},
    secrets=[modal.Secret.from_name("r2-credentials")],
    timeout=300,
)
def ingest_chapter_task(
    url: str,
    version: str,
    voice_alias: str,
    book_id: str,
    chapter_num: int,
    bitrate: str = "96k",
    skip_existing: bool = True,
    force: bool = False,
    upload_r2: bool = False,
) -> Dict[str, Any]:
    """Download, transcode to M4A, save to Modal volume, and optionally upload to R2."""
    os.chdir("/app")
    sys.path.insert(0, "/app")

    from src.audio_ingest import download_and_transcode_chapter

    book_id = book_id.lower()
    rel_path = f"m4a/{version}/{voice_alias}/{book_id}/{book_id}_{chapter_num}.m4a"
    full_path = os.path.join(VOLUME_AUDIO_PATH, rel_path)

    if skip_existing and not force and os.path.exists(full_path) and os.path.getsize(full_path) > 0:
        return {
            "book": book_id,
            "chapter": chapter_num,
            "status": "skipped",
            "bytes": os.path.getsize(full_path),
        }

    try:
        size = download_and_transcode_chapter(
            url=url,
            output_m4a_path=full_path,
            bitrate=bitrate,
        )
        audio_volume.commit()

        result: Dict[str, Any] = {
            "book": book_id,
            "chapter": chapter_num,
            "status": "completed",
            "bytes": size,
        }

        if upload_r2:
            from src.r2_utils import upload_file_to_r2
            r2_key = f"audio/{version}/{voice_alias}/{book_id}/{book_id}_{chapter_num}.m4a"
            result["r2_uploaded"] = upload_file_to_r2(full_path, r2_key)

        return result
    except Exception as e:
        return {
            "book": book_id,
            "chapter": chapter_num,
            "status": "error",
            "message": str(e),
        }


@app.local_entrypoint()
def main(
    config: Optional[str] = None,
    source_url: Optional[str] = None,
    version: Optional[str] = None,
    voice_alias: Optional[str] = None,
    book: Optional[str] = None,
    chapter: Optional[int] = None,
    start_book: Optional[str] = None,
    end_book: Optional[str] = None,
    bitrate: Optional[str] = None,
    concurrency: int = 20,
    skip_existing: Optional[bool] = None,
    force: Optional[bool] = None,
    upload_r2: bool = False,
    filename_regex: Optional[str] = None,
    dry_run: bool = False,
):
    """Discover remote chapter audio files and ingest/transcode them on Modal."""
    from src.audio_ingest import DEFAULT_FILENAME_PATTERN, discover_remote_chapters
    from src.books import get_books
    from src.pipeline_config import GenerationConfig

    gen_config = GenerationConfig.load_from_file(config) if config else None

    resolved_source_url = source_url or (gen_config.audio_source_url if gen_config else None)
    resolved_version = version or (gen_config.bible_version if gen_config else "bsb")
    resolved_voice_alias = voice_alias or (gen_config.voice_alias if gen_config else "souer")
    resolved_bitrate = bitrate or (gen_config.audio_bitrate if gen_config else "96k")
    resolved_skip_existing = skip_existing if skip_existing is not None else (
        gen_config.skip_existing if gen_config else True
    )
    resolved_force = force if force is not None else (
        gen_config.force if gen_config else False
    )
    resolved_start_book = start_book or (gen_config.start_book if gen_config else None)
    resolved_end_book = end_book or (gen_config.end_book if gen_config else None)

    if not resolved_source_url:
        print("❌ Provide --source-url or set audio_source_url in --config.")
        sys.exit(1)

    pattern = filename_regex or DEFAULT_FILENAME_PATTERN
    print(f"\n🌐 Discovering chapters from {resolved_source_url} ...")
    discovered = discover_remote_chapters(
        source_url=resolved_source_url,
        version=resolved_version,
        filename_pattern=pattern,
    )
    if not discovered:
        print("❌ No chapter audio files matched at source URL.")
        sys.exit(1)

    all_books = get_books(resolved_version)
    if book:
        target_books = {book.lower()}
    elif resolved_start_book or resolved_end_book:
        s_book = (resolved_start_book or all_books[0]).lower()
        e_book = (resolved_end_book or all_books[-1]).lower()
        if s_book not in all_books or e_book not in all_books:
            print(f"❌ Invalid book range: {s_book} -> {e_book}")
            sys.exit(1)
        target_books = set(all_books[all_books.index(s_book):all_books.index(e_book) + 1])
    else:
        target_books = set(all_books)

    selected = [
        item for item in discovered
        if item.book_id in target_books and (chapter is None or item.chapter == chapter)
    ]

    print(f"\n🎧 Generic Audio Ingestion")
    if config:
        print(f"   Config file   : {config}")
    print(f"   Source URL    : {resolved_source_url}")
    print(f"   Target        : {resolved_version} / {resolved_voice_alias}")
    print(f"   Discovered    : {len(discovered)} chapters")
    print(f"   Selected      : {len(selected)} chapters")
    print(f"   Bitrate       : {resolved_bitrate} mono AAC (.m4a)")
    print(f"   Concurrency   : {concurrency}")
    print(f"   Skip Existing : {resolved_skip_existing} (force={resolved_force})")
    print(f"   Upload to R2  : {upload_r2}\n")

    if not selected:
        print("❌ No chapters matched the requested filter.")
        sys.exit(1)

    if dry_run:
        for item in selected[:15]:
            print(f"   • {item.book_id} {item.chapter:>3} <- {item.filename}")
        if len(selected) > 15:
            print(f"   ... ({len(selected) - 15} more)")
        print(f"\nTotal selected: {len(selected)}")
        return

    if concurrency and concurrency > 0:
        ingest_chapter_task.update_autoscaler(max_containers=concurrency)

    tasks: List[Tuple[Any, ...]] = [
        (
            item.url,
            resolved_version,
            resolved_voice_alias,
            item.book_id,
            item.chapter,
            resolved_bitrate,
            resolved_skip_existing,
            resolved_force,
            upload_r2,
        )
        for item in selected
    ]

    completed = 0
    skipped = 0
    errors: List[Dict[str, Any]] = []
    total_bytes = 0

    for res in ingest_chapter_task.starmap(tasks):
        st = res.get("status")
        b = res.get("book")
        ch = res.get("chapter")
        if st == "completed":
            completed += 1
            total_bytes += res.get("bytes", 0)
            print(f"  ✅ [{b} {ch}] Transcoded ({res.get('bytes', 0) / 1024:.0f} KB)")
        elif st == "skipped":
            skipped += 1
            print(f"  ⏭️  [{b} {ch}] Skipped (already exists)")
        else:
            errors.append(res)
            print(f"  ❌ [{b} {ch}] Error: {res.get('message')}")

    print(f"\n{'='*55}")
    print(f"📊 Ingest Summary:")
    print(f"   • Completed : {completed} ({total_bytes / (1024 * 1024):.1f} MB)")
    print(f"   • Skipped   : {skipped}")
    print(f"   • Errors    : {len(errors)}")
    print(f"{'='*55}\n")
