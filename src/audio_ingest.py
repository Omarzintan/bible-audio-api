"""
Generic Bible chapter audio discovery, download, and M4A transcoding helpers.

Supports OpenBible-style HTTP directory listings (e.g. openbible.com/audio/souer/,
hays/, gilbert/, kjv/, etc.) as well as custom filename regex patterns.
"""

import html
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import unquote, urljoin

import requests

from src.books import get_books, get_chapter_counts

# Matches OpenBible / standard numbered chapter filenames such as:
#   BSB_01_Gen_001.mp3
#   BSB_01_Gen_001_H.mp3
#   BSB_01_Gen_001_G.mp3
#   KJV_01_Gen_001.mp3
#   01_Gen_001.mp3
DEFAULT_FILENAME_PATTERN = (
    r"^(?:[A-Za-z0-9]+_)?(?P<book_num>\d{2})_(?P<book_code>[A-Za-z0-9]+)_(?P<chapter>\d{2,3})"
    r"(?:_[A-Za-z0-9]+)?\.(?:mp3|m4a|wav|flac|ogg)$"
)

HREF_PATTERN = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class RemoteChapterAudio:
    book_id: str
    chapter: int
    url: str
    filename: str


def _resolve_book_id(
    book_code: Optional[str],
    book_num: Optional[int],
    canonical_books: List[str],
) -> Optional[str]:
    if book_code:
        code_lower = book_code.lower()
        if code_lower in canonical_books:
            return code_lower
    if book_num is not None and 1 <= book_num <= len(canonical_books):
        return canonical_books[book_num - 1]
    return None


def parse_directory_listing(
    listing_html: str,
    base_url: str,
    version: str = "bsb",
    filename_pattern: str = DEFAULT_FILENAME_PATTERN,
) -> List[RemoteChapterAudio]:
    """
    Parse an HTTP directory index HTML page and return matched chapter audio files
    in canonical book/chapter order.
    """
    if not base_url.endswith("/"):
        base_url = base_url + "/"

    canonical_books = get_books(version)
    chapter_counts = get_chapter_counts(version)
    book_order = {b: idx for idx, b in enumerate(canonical_books)}
    regex = re.compile(filename_pattern, re.IGNORECASE)

    found: Dict[tuple, RemoteChapterAudio] = {}
    for raw_href in HREF_PATTERN.findall(listing_html):
        href = html.unescape(raw_href).strip()
        if not href or href.startswith(("?", "#")) or href.endswith("/"):
            continue

        basename = unquote(href.rsplit("/", 1)[-1])
        match = regex.match(basename)
        if not match:
            continue

        groups = match.groupdict()
        book_num = int(groups["book_num"]) if groups.get("book_num") else None
        book_code = groups.get("book_code")
        chapter = int(groups["chapter"])

        # Skip 00_... archive or intro files
        if book_num == 0 or chapter < 1:
            continue

        book_id = _resolve_book_id(book_code, book_num, canonical_books)
        if not book_id:
            continue

        max_ch = chapter_counts.get(book_id, 0)
        if max_ch and chapter > max_ch:
            continue

        key = (book_id, chapter)
        if key not in found:
            found[key] = RemoteChapterAudio(
                book_id=book_id,
                chapter=chapter,
                url=urljoin(base_url, href),
                filename=basename,
            )

    return sorted(found.values(), key=lambda item: (book_order[item.book_id], item.chapter))


def discover_remote_chapters(
    source_url: str,
    version: str = "bsb",
    filename_pattern: str = DEFAULT_FILENAME_PATTERN,
    timeout: int = 30,
) -> List[RemoteChapterAudio]:
    """Fetch an HTTP directory listing and return discovered chapter audio items."""
    res = requests.get(source_url, timeout=timeout)
    res.raise_for_status()
    return parse_directory_listing(
        listing_html=res.text,
        base_url=source_url,
        version=version,
        filename_pattern=filename_pattern,
    )


def download_and_transcode_chapter(
    url: str,
    output_m4a_path: str,
    bitrate: str = "96k",
    sample_rate: int = 44100,
    channels: int = 1,
    max_retries: int = 4,
    timeout: int = 120,
) -> int:
    """
    Download a remote audio file and transcode it to canonical mono AAC M4A
    with faststart moov atom. Writes atomically via a temp file.

    Returns the output file size in bytes.
    """
    os.makedirs(os.path.dirname(output_m4a_path), exist_ok=True)
    ext = os.path.splitext(url.split("?", 1)[0])[1] or ".mp3"

    with tempfile.TemporaryDirectory() as tmpdir:
        src_path = os.path.join(tmpdir, f"source{ext}")
        tmp_out = os.path.join(tmpdir, "output.m4a")

        last_err: Optional[Exception] = None
        for attempt in range(1, max_retries + 1):
            try:
                with requests.get(url, stream=True, timeout=timeout) as resp:
                    if resp.status_code in RETRYABLE_STATUS_CODES and attempt < max_retries:
                        time.sleep(2 ** attempt)
                        continue
                    resp.raise_for_status()
                    with open(src_path, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                last_err = None
                break
            except requests.exceptions.RequestException as e:
                last_err = e
                if attempt < max_retries:
                    time.sleep(2 ** attempt)
                    continue
                raise

        if last_err is not None:
            raise last_err

        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", src_path,
            "-vn",
            "-ac", str(channels),
            "-ar", str(sample_rate),
            "-c:a", "aac",
            "-b:a", bitrate,
            "-movflags", "+faststart",
            tmp_out,
        ]
        subprocess.run(cmd, check=True)

        size = os.path.getsize(tmp_out)
        if size == 0:
            raise RuntimeError(f"Transcoded file is empty for {url}")

        # Move into target path (cross-filesystem safe via temp sibling + os.replace)
        sibling_tmp = f"{output_m4a_path}.tmp.{os.getpid()}"
        try:
            with open(tmp_out, "rb") as src_f, open(sibling_tmp, "wb") as dst_f:
                while True:
                    buf = src_f.read(1024 * 512)
                    if not buf:
                        break
                    dst_f.write(buf)
            os.replace(sibling_tmp, output_m4a_path)
        except Exception:
            if os.path.exists(sibling_tmp):
                try:
                    os.unlink(sibling_tmp)
                except OSError:
                    pass
            raise
        return size
