"""
Forced alignment module — works with any audio source.

Takes an audio file + transcript text and returns word-level timestamps
via the ElevenLabs forced alignment API, then maps them to verse boundaries.
"""

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional

import requests

from src.config import settings


# ---------------------------------------------------------------------------
# ElevenLabs forced alignment API
# ---------------------------------------------------------------------------

RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


def _direct_forced_alignment(
    audio_path: str,
    text: str,
    api_key: Optional[str] = None,
    max_retries: int = 4,
    timeout: int = 240,
) -> Dict:
    """Call ElevenLabs forced alignment via raw requests with retry/backoff."""
    key = api_key or settings.elevenlabs_api_key
    if audio_path.endswith(".m4a"):
        mime_type, filename = "audio/mp4", "audio.m4a"
    elif audio_path.endswith(".wav"):
        mime_type, filename = "audio/wav", "audio.wav"
    else:
        mime_type, filename = "audio/mpeg", "audio.mp3"

    url = "https://api.elevenlabs.io/v1/forced-alignment"
    headers = {"xi-api-key": key, "Accept": "application/json"}

    with open(audio_path, "rb") as f:
        audio_data = f.read()

    for attempt in range(1, max_retries + 1):
        try:
            files = {"file": (filename, audio_data, mime_type)}
            response = requests.post(
                url, headers=headers, files=files, data={"text": text}, timeout=timeout
            )

            if response.status_code == 200:
                result = response.json()
                if "words" in result:
                    print(f"📊 Found {len(result['words'])} word alignments")
                    return result
                print("⚠️ No word alignments found in response")
                return {}

            if response.status_code in RETRYABLE_STATUS_CODES and attempt < max_retries:
                retry_after = response.headers.get("Retry-After")
                delay = (
                    min(float(retry_after), 60.0)
                    if retry_after and retry_after.replace(".", "", 1).isdigit()
                    else (2 ** attempt)
                )
                print(
                    f"⚠️ Forced alignment HTTP {response.status_code} (attempt {attempt}/{max_retries}); retrying in {delay:.1f}s..."
                )
                time.sleep(delay)
                continue

            print(f"❌ Forced alignment error {response.status_code}: {response.text}")
            return {}

        except requests.exceptions.RequestException as e:
            if attempt < max_retries:
                delay = 2 ** attempt
                print(
                    f"⚠️ Forced alignment request error (attempt {attempt}/{max_retries}): {e}; retrying in {delay:.1f}s..."
                )
                time.sleep(delay)
                continue
            print(f"❌ Error during forced alignment after {max_retries} attempts: {e}")
            return {}
        except Exception as e:
            print(f"❌ Error during forced alignment: {e}")
            return {}

    return {}


def _blocking_get_forced_alignment(
    audio_path: str,
    text: str,
    api_key: Optional[str] = None,
) -> Dict:
    """Get forced alignment via ElevenLabs Python client, with retrying direct API fallback."""
    from elevenlabs.client import ElevenLabs

    key = api_key or settings.elevenlabs_api_key
    print("🎯 Getting forced alignment from ElevenLabs...")
    try:
        client = ElevenLabs(api_key=key)
        with open(audio_path, "rb") as audio_file:
            result = client.forced_alignment.create(file=audio_file, text=text)

        print("✅ Forced alignment successful!")

        if hasattr(result, "words") and result.words:
            word_list = [
                {
                    "text":  word.text  if hasattr(word, "text")  else str(word),
                    "start": word.start if hasattr(word, "start") else 0,
                    "end":   word.end   if hasattr(word, "end")   else 0,
                    "loss":  word.loss  if hasattr(word, "loss")  else 0,
                }
                for word in result.words
            ]
            print(f"📊 Found {len(word_list)} word alignments")
            payload: Dict = {"words": word_list}
            if hasattr(result, "loss") and result.loss is not None:
                payload["loss"] = result.loss
            return payload

        print("⚠️ No words found in alignment result")
        return {}

    except Exception as e:
        print(f"❌ ElevenLabs client alignment failed: {e} — falling back to direct API")
        return _direct_forced_alignment(audio_path, text, api_key=key)
    finally:
        print(f"🔚 Forced alignment completed for {audio_path}")


async def get_forced_alignment(audio_path: str, text: str, api_key: Optional[str] = None) -> Dict:
    """Async wrapper: run forced alignment in a thread pool."""
    loop = asyncio.get_event_loop()
    with ThreadPoolExecutor(max_workers=1) as executor:
        return await loop.run_in_executor(
            executor, _blocking_get_forced_alignment, audio_path, text, api_key
        )


# ---------------------------------------------------------------------------
# Timestamp mapping
# ---------------------------------------------------------------------------

def _normalize_text(text: str) -> str:
    """Normalize verse text to match TTS output (remove spaces outside parentheses)."""
    text = " ".join(text.split())
    result, in_parens = "", False
    for char in text:
        if char == "(":
            in_parens = True
            result += char
        elif char == ")":
            in_parens = False
            result += char
        elif char == " ":
            if in_parens:
                result += char
        else:
            result += char
    return result


def create_verse_timestamps(
    alignment_data: Dict,
    verses: List[str],
    book_id: str,
    chapter_num: int,
    relative_audio_path: str,
    start_verse: Optional[int] = None,
    verse_nums: Optional[List[int]] = None,
    strict: bool = True,
) -> Dict:
    """
    Map word-level alignment data onto verse boundaries.

    Args:
        alignment_data:      Output of get_forced_alignment (dict with "words" list).
        verses:              Ordered list of verse text strings.
        book_id:             e.g. "john"
        chapter_num:         e.g. 1
        relative_audio_path: Stored file path for DB (e.g. "m4a/kjv/default/john/john_1.m4a").
        start_verse:         First verse number in this batch (1-indexed). None = starts at 1.
        verse_nums:          Explicit verse numbers parallel to `verses` (handles omitted verses).
        strict:              If True, raise RuntimeError if any verse cannot be matched in alignment.

    Returns:
        {"verse_timestamps": [...], "word_timestamps": [...], "total_verses": int, "total_words": int, "missing_verses": [...]}
    """
    if not alignment_data or "words" not in alignment_data:
        if strict and verses:
            raise RuntimeError(f"No alignment data returned for {book_id} {chapter_num}")
        print("⚠️ No alignment data — returning empty timestamps")
        return {"verse_timestamps": [], "word_timestamps": [], "total_verses": 0, "total_words": 0, "missing_verses": []}
    if verse_nums is not None and len(verse_nums) != len(verses):
        raise ValueError(f"verse_nums length ({len(verse_nums)}) != verses length ({len(verses)})")

    # Build word timeline
    word_timeline = []
    for word in alignment_data["words"]:
        text = word.get("text", "")
        if text.strip():
            entry = {
                "text":     text,
                "start_ms": int(word.get("start", 0) * 1000),
                "end_ms":   int(word.get("end",   0) * 1000),
            }
            if "loss" in word and word["loss"] is not None:
                entry["loss"] = float(word["loss"])
            word_timeline.append(entry)

    spoken_text = "".join(w["text"] for w in word_timeline)
    normalized_verses = [_normalize_text(v) for v in verses]

    verse_timestamps, word_timestamps, missing_verses, word_losses = [], [], [], []
    search_from = 0

    for i, verse in enumerate(verses):
        actual_verse_num = verse_nums[i] if verse_nums is not None else ((start_verse + i) if start_verse else (i + 1))
        verse_ref = f"{book_id}.{chapter_num}.{actual_verse_num}"
        normalized_verse = normalized_verses[i]

        verse_start_pos = spoken_text.find(normalized_verse, search_from)
        if verse_start_pos == -1:
            print(f"⚠️ Could not find {verse_ref} in spoken text")
            missing_verses.append(verse_ref)
            continue

        verse_end_pos = verse_start_pos + len(normalized_verse)
        search_from = verse_end_pos

        verse_start_ms = verse_end_ms = None
        char_count = 0
        verse_words = []

        for j, word in enumerate(word_timeline):
            word_end_pos = char_count + len(word["text"])

            if char_count >= verse_start_pos and char_count < verse_end_pos:
                verse_words.append({"word": word["text"], "start_ms": word["start_ms"], "end_ms": word["end_ms"], "word_index": j})
                if "loss" in word:
                    word_losses.append((verse_ref, word["text"], word["loss"], word["start_ms"]))

            if verse_start_ms is None and verse_start_pos < word_end_pos:
                verse_start_ms = word["start_ms"]

            if verse_end_pos <= word_end_pos:
                verse_end_ms = word["end_ms"]
                break

            char_count = word_end_pos

        if verse_start_ms is None:
            verse_start_ms = word_timeline[0]["start_ms"] if word_timeline else 0
        if verse_end_ms is None:
            verse_end_ms = verse_start_ms + 3000

        verse_timestamps.append({
            "verse_ref":  verse_ref,
            "file_path":  relative_audio_path,
            "start_ms":   verse_start_ms,
            "end_ms":     verse_end_ms,
            "word_count": len(verse_words),
            "words":      verse_words,
        })

        for wd in verse_words:
            word_timestamps.append({
                "verse_ref": verse_ref,
                "word":      wd["word"],
                "start_ms":  wd["start_ms"],
                "end_ms":    wd["end_ms"],
                "word_index": wd["word_index"],
            })

        print(f"📌 {verse_ref}: {verse_start_ms}ms – {verse_end_ms}ms ({len(verse_words)} words)")

    if strict and missing_verses:
        raise RuntimeError(
            f"Alignment missing {len(missing_verses)} verse(s) for {book_id} {chapter_num}: {', '.join(missing_verses)}"
        )

    result = {
        "verse_timestamps": verse_timestamps,
        "word_timestamps":  word_timestamps,
        "total_verses":     len(verse_timestamps),
        "total_words":      len(word_timestamps),
        "missing_verses":   missing_verses,
    }
    if word_losses:
        loss_vals = [lv for _, _, lv, _ in word_losses]
        result["alignment_loss"] = {
            "overall": float(alignment_data["loss"]) if alignment_data.get("loss") is not None else None,
            "avg": round(sum(loss_vals) / len(loss_vals), 4),
            "max": round(max(loss_vals), 4),
            "words": [
                {"verse_ref": vr, "word": w, "loss": round(lv, 4), "start_ms": sm}
                for vr, w, lv, sm in word_losses
            ],
        }
    return result
