"""
Upload local M4A audio files to Cloudflare R2.

Walks a local directory of the form:
    {local_path}/{book}/{book}_{chapter}.m4a

And uploads each file to R2 as:
    audio/{version}/{voice}/{book}/{book}_{chapter}.m4a

Usage:
    python scripts/upload_r2_local.py --local-path ~/Downloads/kjv --voice default
    python scripts/upload_r2_local.py --local-path ~/Downloads/kjv --version kjv --voice default
    python scripts/upload_r2_local.py --local-path ~/Downloads/kjv --voice default --dry-run
    python scripts/upload_r2_local.py --local-path ~/Downloads/kjv --voice default --skip-existing

Requires environment variables:
    R2_ACCOUNT_ID
    R2_ACCESS_KEY_ID
    R2_SECRET_ACCESS_KEY

Optional:
    R2_BUCKET  (default: bible-audio)
"""

import argparse
import os
import sys
from pathlib import Path


def validate_env():
    missing = [v for v in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID",
                           "R2_SECRET_ACCESS_KEY") if not os.environ.get(v)]
    if missing:
        print(
            f"❌ Missing required environment variables: {', '.join(missing)}")
        print("   Set them directly or load from .env: export $(grep -v '^#' .env | xargs)")
        sys.exit(1)


def get_r2_client():
    import boto3
    account_id = os.environ["R2_ACCOUNT_ID"]
    access_key_id = os.environ["R2_ACCESS_KEY_ID"]
    secret_key = os.environ["R2_SECRET_ACCESS_KEY"]
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_key,
        region_name="auto",
    )


def collect_files(local_path: Path) -> list[tuple[Path, str]]:
    """Return list of (local_file, book) tuples for all M4A files found."""
    files = []
    for book_dir in sorted(local_path.iterdir()):
        if not book_dir.is_dir():
            continue
        for f in sorted(book_dir.glob("*.m4a")):
            files.append((f, book_dir.name))
    return files


def main():
    parser = argparse.ArgumentParser(
        description="Upload local M4A files to Cloudflare R2")
    parser.add_argument("--local-path", required=True,
                        help="Path to root audio directory (e.g. ~/Downloads/kjv)")
    parser.add_argument("--version",    default=None,
                        help="Bible version tag (default: name of local-path directory)")
    parser.add_argument("--voice",      required=True,
                        help="Voice alias (e.g. default, marcus)")
    parser.add_argument("--bucket",     default=os.environ.get("R2_BUCKET",
                        "bible-audio"), help="R2 bucket name")
    parser.add_argument("--skip-existing", action="store_true",
                        help="Skip files already in R2")
    parser.add_argument("--dry-run",    action="store_true",
                        help="Print actions without uploading")
    args = parser.parse_args()

    local_path = Path(args.local_path).expanduser().resolve()
    if not local_path.is_dir():
        print(f"❌ Directory not found: {local_path}")
        sys.exit(1)

    version = args.version or local_path.name

    files = collect_files(local_path)
    if not files:
        print(f"❌ No M4A files found under {local_path}")
        sys.exit(1)

    print(f"\n📤 Uploading to R2")
    print(f"   local path : {local_path}")
    print(f"   version    : {version}")
    print(f"   voice      : {args.voice}")
    print(f"   bucket     : {args.bucket}")
    print(f"   files found: {len(files)}")
    print(f"   dry run    : {args.dry_run}")
    print(f"   skip exist : {args.skip_existing}\n")

    if not args.dry_run:
        validate_env()
        from botocore.exceptions import ClientError
        r2 = get_r2_client()

    uploaded = skipped = failed = 0

    for local_file, book in files:
        r2_key = f"audio/{version}/{args.voice}/{book}/{local_file.name}"

        if args.skip_existing and not args.dry_run:
            try:
                r2.head_object(Bucket=args.bucket, Key=r2_key)
                skipped += 1
                continue
            except ClientError as e:
                if e.response["Error"]["Code"] not in ("404", "NoSuchKey"):
                    print(f"  ❌ Error checking {r2_key}: {e}")
                    failed += 1
                    continue

        if args.dry_run:
            print(f"  [DRY RUN] {local_file} → {r2_key}")
            uploaded += 1
            continue

        try:
            r2.upload_file(
                str(local_file),
                args.bucket,
                r2_key,
                ExtraArgs={"ContentType": "audio/mp4"},
            )
            print(f"  ✅ {r2_key}")
            uploaded += 1
        except Exception as e:
            print(f"  ❌ Failed {r2_key}: {e}")
            failed += 1

    print(f"\n{'=' * 50}")
    print(f"  uploaded : {uploaded}")
    print(f"  skipped  : {skipped}")
    print(f"  failed   : {failed}")
    print(f"{'=' * 50}\n")

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
