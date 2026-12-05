"""
Upload generated Bible audio from the Modal volume to Cloudflare R2.

Reads M4A files from the bible-audio Modal volume and uploads them to R2
using the S3-compatible API. Segment files (part splits) are included.

Usage:
    modal run modal/modal_upload_r2.py                           # full Bible
    modal run modal/modal_upload_r2.py --start-book mat          # NT only
    modal run modal/modal_upload_r2.py --start-book mat --end-book jhn
    modal run modal/modal_upload_r2.py --book jhn --chapter 3    # single chapter
    modal run modal/modal_upload_r2.py --dry-run                 # preview only
    modal run modal/modal_upload_r2.py --skip-existing           # skip files already in R2

Setup (first time):
    modal secret create r2-credentials \\
        R2_ACCOUNT_ID=<your-account-id> \\
        R2_ACCESS_KEY_ID=<your-access-key-id> \\
        R2_SECRET_ACCESS_KEY=<your-secret-access-key> \\
        R2_BUCKET_NAME=bible-audio
"""

import modal
import os
import sys
from typing import Optional

audio_volume = modal.Volume.from_name("bible-audio", create_if_missing=False)
VOLUME_AUDIO_PATH = "/vol/audio"

app = modal.App("bible-audio-upload-r2")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install("boto3")
    .add_local_dir("src", remote_path="/app/src")
)


@app.function(
    image=image,
    volumes={VOLUME_AUDIO_PATH: audio_volume},
    secrets=[modal.Secret.from_name("r2-credentials")],
    timeout=3600,
)
def upload_book(
    version: str,
    voice_alias: str,
    book_id: str,
    chapter: Optional[int],
    dry_run: bool,
    skip_existing: bool,
) -> dict:
    import boto3
    from botocore.exceptions import ClientError

    account_id = os.environ["R2_ACCOUNT_ID"]
    access_key = os.environ["R2_ACCESS_KEY_ID"]
    secret_key = os.environ["R2_SECRET_ACCESS_KEY"]
    bucket = os.environ.get("R2_BUCKET_NAME", "bible-audio")

    r2 = boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
    )

    book_dir = os.path.join(VOLUME_AUDIO_PATH, "m4a",
                            version, voice_alias, book_id)
    if not os.path.isdir(book_dir):
        print(f"  ⚠️  Directory not found: {book_dir}")
        return {"uploaded": 0, "skipped": 0, "failed": []}

    uploaded = 0
    skipped = 0
    failed = []

    for filename in sorted(os.listdir(book_dir)):
        if not filename.endswith(".m4a"):
            continue

        if chapter is not None:
            prefix = f"{book_id}_{chapter}"
            if not (filename == f"{prefix}.m4a" or filename.startswith(f"{prefix}_part")):
                continue

        local_path = os.path.join(book_dir, filename)
        if os.path.getsize(local_path) == 0:
            print(f"  ⚠️  Skipping empty: {filename}")
            continue

        # R2 key: audio/{version}/{voice_alias}/{book}/{filename}
        # (note: no 'm4a/' subdirectory — cleaner path for the Worker to construct)
        r2_key = f"audio/{version}/{voice_alias}/{book_id}/{filename}"

        if skip_existing:
            try:
                r2.head_object(Bucket=bucket, Key=r2_key)
                skipped += 1
                continue
            except ClientError as e:
                if e.response["Error"]["Code"] not in ("404", "NoSuchKey"):
                    raise

        if dry_run:
            print(f"  [DRY RUN] {r2_key}")
            uploaded += 1
            continue

        try:
            r2.upload_file(local_path, bucket, r2_key)
            print(f"  ✅ {r2_key}")
            uploaded += 1
        except Exception as e:
            print(f"  ❌ {r2_key}: {e}")
            failed.append({"file": r2_key, "error": str(e)})

    return {"uploaded": uploaded, "skipped": skipped, "failed": failed}


@app.local_entrypoint()
def main(
    version:       str = "web",
    voice_alias:   str = "marcus",
    start_book:    Optional[str] = None,
    end_book:      Optional[str] = None,
    book:          Optional[str] = None,
    chapter:       Optional[int] = None,
    dry_run:       bool = False,
    skip_existing: bool = False,
):
    sys.path.insert(0, ".")
    from src.books import get_books

    if book:
        books = [book]
    else:
        all_books = get_books(version)
        if start_book:
            if start_book not in all_books:
                print(f"❌ Unknown book '{start_book}' for version '{version}'")
                sys.exit(1)
            start_idx = all_books.index(start_book)
            if end_book and end_book not in all_books:
                print(f"❌ Unknown book '{end_book}' for version '{version}'")
                sys.exit(1)
            end_idx = all_books.index(end_book) + \
                1 if end_book else len(all_books)
            books = all_books[start_idx:end_idx]
        else:
            books = all_books

    print(f"\n📤 Uploading audio to R2")
    print(f"   version={version}  voice={voice_alias}")
    print(f"   books: {books[0]} → {books[-1]}  ({len(books)} books)")
    if dry_run:
        print("   [DRY RUN — no files will be uploaded]")
    if skip_existing:
        print("   [SKIP EXISTING — files already in R2 will be skipped]")
    print()

    results = list(upload_book.starmap([
        (version, voice_alias, b, chapter if book else None, dry_run, skip_existing)
        for b in books
    ]))

    total_uploaded = sum(r["uploaded"] for r in results)
    total_skipped = sum(r["skipped"] for r in results)
    all_failed = [f for r in results for f in r.get("failed", [])]

    print(f"\n{'=' * 50}")
    print(f"✅ Uploaded : {total_uploaded}")
    if total_skipped:
        print(f"⏭️  Skipped  : {total_skipped}  (already in R2)")
    if all_failed:
        print(f"❌ Failed   : {len(all_failed)}")
        for f in all_failed:
            print(f"   {f['file']}: {f['error']}")
    print(f"{'=' * 50}\n")
