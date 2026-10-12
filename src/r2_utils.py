"""
Cloudflare R2 storage utilities using S3-compatible API.
"""

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)


def get_r2_client():
    """Create and return a boto3 S3 client for Cloudflare R2."""
    import boto3

    account_id = os.environ.get("R2_ACCOUNT_ID")
    access_key = os.environ.get("R2_ACCESS_KEY_ID")
    secret_key = os.environ.get("R2_SECRET_ACCESS_KEY")

    if not all([account_id, access_key, secret_key]):
        raise ValueError(
            "Missing R2 credentials. Expected R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, and R2_SECRET_ACCESS_KEY."
        )

    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
    )


def upload_file_to_r2(
    local_file_path: str,
    r2_key: str,
    bucket_name: Optional[str] = None,
) -> bool:
    """
    Upload a single local file to Cloudflare R2.
    Returns True if successful, False otherwise.
    """
    bucket = bucket_name or os.environ.get("R2_BUCKET_NAME") or os.environ.get("R2_BUCKET") or "bible-audio"
    try:
        r2 = get_r2_client()
        r2.upload_file(
            Filename=local_file_path,
            Bucket=bucket,
            Key=r2_key,
            ExtraArgs={"ContentType": "audio/mp4"},
        )
        logger.info(f"Uploaded {local_file_path} to R2 ({bucket}/{r2_key})")
        return True
    except Exception as e:
        logger.error(f"Failed to upload {local_file_path} to R2 ({r2_key}): {e}")
        return False
