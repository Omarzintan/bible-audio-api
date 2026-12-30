"""
Ultra-lean ElevenLabs Bible audio generation and alignment pipeline.

Handles chapter-level synthesis, forced alignment, inline quality checks,
and timestamp persistence.
"""

import io
import json
import logging
import os
import re
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from elevenlabs import VoiceSettings
from src.database import get_chapter_verses_from_db, get_chapter_verses_with_nums_from_db
from src.forced_alignment import _blocking_get_forced_alignment, create_verse_timestamps
from src.pipeline_config import GenerationConfig
from src.text_utils import BOUNDARY_END, QUOTE_START, compute_wer, normalize_text, prepare_chapter_text
from src.tts.elevenlabs import ElevenLabsTTS

logger = logging.getLogger(__name__)


def check_quota_preflight(
    api_key: Optional[str] = None,
    min_characters: Optional[int] = None,
) -> Tuple[bool, Optional[int], str]:
    """
    Check if remaining character quota meets min_characters threshold.
    Returns: (can_proceed: bool, remaining_chars: Optional[int], message: str)
    """
    if min_characters is None or min_characters <= 0:
        return True, None, "Quota check skipped (no threshold set)"

    key = api_key or os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        return True, None, "Quota check skipped (no API key found)"

    import requests

    try:
        res = requests.get(
            "https://api.elevenlabs.io/v1/user/subscription",
            headers={"xi-api-key": key},
            timeout=15,
        )
        if res.status_code == 200:
            data = res.json()
            used = data.get("character_count", 0)
            limit = data.get("character_limit", 0)
            remaining = max(0, limit - used)
            if remaining < min_characters:
                return (
                    False,
                    remaining,
                    f"Insufficient ElevenLabs quota: {remaining:,} characters remaining (minimum required: {min_characters:,})",
                )
            return (
                True,
                remaining,
                f"ElevenLabs quota verified: {remaining:,} characters remaining (threshold: {min_characters:,})",
            )
        elif res.status_code == 401:
            err_msg = res.json().get("detail", {}).get("message", res.text)
            return (
                True,
                None,
                f"API key missing 'user_read' permission ({err_msg}). Proceeding without pre-flight quota enforcement.",
            )
        else:
            return (
                True,
                None,
                f"Quota query returned HTTP {res.status_code}. Proceeding with generation.",
            )
    except Exception as e:
        return (
            True,
            None,
            f"Could not reach ElevenLabs subscription endpoint ({e}). Proceeding with generation.",
        )


def get_chapter_verses(config: GenerationConfig, book_id: str, chapter_num: int, base_data_path: str = None) -> List[str]:
    """Retrieve canonical verse texts from bible.db for a given chapter."""
    bible_db_path = config.get_bible_db_path(base_data_path)
    return get_chapter_verses_from_db(bible_db_path, book_id, chapter_num)


def get_chapter_verses_with_nums(
    config: GenerationConfig, book_id: str, chapter_num: int, base_data_path: str = None
) -> List[Tuple[int, str]]:
    """Retrieve canonical (verse_num, text) pairs from bible.db for a given chapter."""
    bible_db_path = config.get_bible_db_path(base_data_path)
    return get_chapter_verses_with_nums_from_db(bible_db_path, book_id, chapter_num)


def check_chapter_completed(
    config: GenerationConfig,
    book_id: str,
    chapter_num: int,
    expected_verse_count: int,
    base_data_path: str = None,
    base_audio_path: str = None,
    expected_verse_nums: Optional[List[int]] = None,
) -> bool:
    """Check if chapter audio file and valid JSON backup both exist."""
    book_id = book_id.lower()
    audio_full_path = config.get_audio_full_path(
        book_id, chapter_num, base_audio_path=base_audio_path)
    if not os.path.exists(audio_full_path) or os.path.getsize(audio_full_path) == 0:
        return False

    # JSON backup is the source of truth — no SQLite needed in Modal containers
    base_dir = base_data_path or os.environ.get("BASE_DATA_PATH", "./data")
    chapter_json = os.path.join(
        base_dir, config.bible_version, config.voice_alias, "chapters",
        f"{book_id}_{chapter_num}.json",
    )
    if not os.path.exists(chapter_json):
        return False

    try:
        with open(chapter_json, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return False

    verse_timestamps = data.get("verse_timestamps") if isinstance(data, dict) else None
    if not isinstance(verse_timestamps, list) or len(verse_timestamps) != expected_verse_count:
        return False

    if expected_verse_nums is not None:
        expected_refs = [f"{book_id}.{chapter_num}.{vn}" for vn in expected_verse_nums]
        actual_refs = [v.get("verse_ref") for v in verse_timestamps if isinstance(v, dict)]
        if actual_refs != expected_refs:
            return False

    return True


def build_elevenlabs_tts(config: GenerationConfig, api_key: Optional[str] = None) -> ElevenLabsTTS:
    """Instantiate ElevenLabsTTS with voice settings derived from config."""
    if not config.voice_id:
        raise ValueError("GenerationConfig.voice_id is required for TTS synthesis")
    v_kwargs: Dict[str, Any] = {}
    if config.voice_settings:
        if config.voice_settings.stability is not None:
            v_kwargs["stability"] = config.voice_settings.stability
        if config.voice_settings.similarity_boost is not None:
            v_kwargs["similarity_boost"] = config.voice_settings.similarity_boost
        if config.voice_settings.style is not None and config.voice_settings.style > 0:
            v_kwargs["style"] = config.voice_settings.style
        if config.voice_settings.use_speaker_boost is not None:
            v_kwargs["use_speaker_boost"] = config.voice_settings.use_speaker_boost
    v_settings = VoiceSettings(**v_kwargs) if v_kwargs else None

    return ElevenLabsTTS(
        voice_id=config.voice_id,
        model_id=config.model_id,
        api_key=api_key,
        voice_settings=v_settings,
    )


def synthesize_chapter_audio(
    config: GenerationConfig,
    verses: List[str],
    output_m4a_path: str,
    api_key: Optional[str] = None,
) -> str:
    """
    Synthesize chapter verses via ElevenLabsTTS backend.
    Splits cleanly on verse boundaries if total text exceeds character limits,
    then stitches into a single canonical M4A file.
    """
    tts = build_elevenlabs_tts(config, api_key=api_key)
    return tts.synthesize(text=verses, output_path=output_m4a_path)


def align_chapter(
    audio_path: str,
    full_text: str,
    verses: List[str],
    book_id: str,
    chapter_num: int,
    rel_audio_path: str,
    verse_nums: Optional[List[int]] = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Obtain forced alignment from ElevenLabs and map to verse and word timestamps."""
    alignment_data = _blocking_get_forced_alignment(audio_path, full_text, api_key=api_key)
    if not alignment_data or "words" not in alignment_data:
        raise RuntimeError(
            f"Forced alignment returned no words for {book_id} {chapter_num}")

    timestamps_data = create_verse_timestamps(
        alignment_data=alignment_data,
        verses=verses,
        book_id=book_id,
        chapter_num=chapter_num,
        relative_audio_path=rel_audio_path,
        verse_nums=verse_nums,
    )
    timestamps_data["raw_alignment"] = alignment_data
    return timestamps_data


def validate_chapter_alignment(
    expected_verses: List[str],
    timestamps_data: Dict[str, Any],
    config: GenerationConfig,
) -> Dict[str, Any]:
    """
    Self-contained inline validation:
    - Verse coverage check
    - 0ms word check
    - Large gap check outside boundaries
    - Spoken vs expected text WER check
    """
    flags: List[str] = []
    verse_timestamps = timestamps_data.get("verse_timestamps", [])
    word_timestamps = timestamps_data.get("word_timestamps", [])

    # 1. Verse count coverage
    if len(verse_timestamps) != len(expected_verses):
        flags.append(
            f"Verse count mismatch: expected {len(expected_verses)}, got {len(verse_timestamps)}")

    # 2. Check 0ms words (alignment dropouts)
    zero_dur_words = []
    for w in word_timestamps:
        word_text = w.get("word", "")
        clean_len = len(re.sub(r"[^\w]", "", word_text))
        if w.get("end_ms", 0) == w.get("start_ms", 0) and clean_len > 2:
            zero_dur_words.append(word_text)
    if zero_dur_words:
        flags.append(
            f"Found {len(zero_dur_words)} 0ms duration word(s): {zero_dur_words[:3]}")

    # 3. Check suspicious gaps between words
    suspicious_gaps = []
    for i in range(1, len(word_timestamps)):
        prev_w = word_timestamps[i - 1]
        curr_w = word_timestamps[i]
        gap = curr_w.get("start_ms", 0) - prev_w.get("end_ms", 0)
        prev_word = prev_w.get("word", "")
        curr_word = curr_w.get("word", "")

        at_boundary = BOUNDARY_END.search(
            prev_word) or QUOTE_START.match(curr_word)
        at_soft_boundary = prev_word.endswith(",") and gap < 2500
        if gap > config.max_gap_ms and not at_boundary and not at_soft_boundary:
            suspicious_gaps.append(f"'{prev_word}'->'{curr_word}' ({gap}ms)")

    if suspicious_gaps:
        flags.append(
            f"Found {len(suspicious_gaps)} suspicious gap(s): {suspicious_gaps[:2]}")

    # 4. Spoken text vs expected WER
    full_expected = " ".join(expected_verses)
    spoken_text = " ".join(w.get("word", "") for w in word_timestamps)
    wer = compute_wer(full_expected, spoken_text)
    if wer > config.wer_threshold:
        flags.append(f"WER {wer:.3f} exceeds threshold {config.wer_threshold}")

    # 5. Forced-alignment word loss check (when present from /v1/forced-alignment)
    loss_summary = None
    alignment_loss = timestamps_data.get("alignment_loss")
    if isinstance(alignment_loss, dict):
        high_loss_words = []
        if config.max_word_loss is not None:
            high_loss_words = [
                w for w in alignment_loss.get("words", [])
                if w.get("loss", 0) > config.max_word_loss
            ]
            if high_loss_words:
                worst = sorted(high_loss_words, key=lambda w: w["loss"], reverse=True)[:3]
                sample = [
                    f"{w['verse_ref']}:'{w['word']}'({w['loss']:.2f}@{w['start_ms']}ms)"
                    if w.get("verse_ref")
                    else f"'{w['word']}'({w['loss']:.2f}@{w['start_ms']}ms)"
                    for w in worst
                ]
                flags.append(
                    f"Found {len(high_loss_words)} high-loss word(s) (>{config.max_word_loss}): {sample}"
                )
        loss_summary = {
            "overall": alignment_loss.get("overall"),
            "avg": alignment_loss.get("avg"),
            "max": alignment_loss.get("max"),
            "high_loss_count": len(high_loss_words),
        }

    passed = len(flags) == 0
    report = {
        "passed": passed,
        "flags": flags,
        "wer": round(wer, 4),
        "total_verses": len(verse_timestamps),
        "total_words": len(word_timestamps),
    }
    if loss_summary is not None:
        report["alignment_loss"] = loss_summary
    return report


def save_chapter_timestamps_to_db(
    config: GenerationConfig,
    timestamps_data: Dict[str, Any],
    qa_status: str = "passed",
    base_data_path: str = None,
) -> None:
    """Save verse and word timestamps into SQLite audio_timestamps.db."""
    db_path = config.get_timestamps_db_path(base_data_path)
    save_chapter_timestamps(db_path, timestamps_data, qa_status=qa_status)


def process_chapter(
    config: GenerationConfig,
    book_id: str,
    chapter_num: int,
    base_data_path: str = None,
    base_audio_path: str = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Execute end-to-end chapter processing:
    1. Skip check (unless config.force)
    2. Synthesis (unless config.realign_only)
    3. Forced alignment
    4. Inline validation
    5. DB persistence
    """
    book_id = book_id.lower()
    verse_pairs = get_chapter_verses_with_nums(
        config, book_id, chapter_num, base_data_path=base_data_path)
    if not verse_pairs:
        return {
            "book": book_id,
            "chapter": chapter_num,
            "status": "error",
            "message": "No verses found in bible.db",
        }
    verse_nums = [vn for vn, _ in verse_pairs]
    verses = [txt for _, txt in verse_pairs]

    # 1. Skip check (resumable for both synthesis and realign_only unless --force)
    if config.skip_existing and not config.force:
        if check_chapter_completed(
            config,
            book_id,
            chapter_num,
            len(verses),
            base_data_path,
            base_audio_path,
            expected_verse_nums=verse_nums,
        ):
            return {
                "book": book_id,
                "chapter": chapter_num,
                "status": "skipped",
                "message": "Audio and timestamps already exist",
            }

    full_audio_path = config.get_audio_full_path(
        book_id, chapter_num, base_audio_path=base_audio_path)
    rel_audio_path = config.get_audio_rel_path(book_id, chapter_num)

    # Prepare exact text with optional announcement (e.g. "First Peter, Chapter 1.")
    full_text, sanitized_verses, announcement = prepare_chapter_text(
        verses=verses,
        book_id=book_id,
        chapter_num=chapter_num,
        version=config.bible_version,
        include_announcement=config.include_announcement,
    )

    # 2 & 3. Synthesis & Alignment
    try:
        if config.realign_only:
            # Re-alignment only: existing audio must exist, use standalone forced alignment
            if not os.path.exists(full_audio_path):
                return {
                    "book": book_id,
                    "chapter": chapter_num,
                    "status": "error",
                    "message": f"Cannot realign: audio file missing at {full_audio_path}",
                }
            timestamps_data = align_chapter(
                audio_path=full_audio_path,
                full_text=full_text,
                verses=sanitized_verses,
                book_id=book_id,
                chapter_num=chapter_num,
                rel_audio_path=rel_audio_path,
                verse_nums=verse_nums,
                api_key=api_key,
            )
        elif config.alignment_mode == "builtin":
            # Builtin mode: single-pass synthesis with timestamps (0 extra credits)
            tts = build_elevenlabs_tts(config, api_key=api_key)
            _, raw_alignment = tts.synthesize_with_timestamps(
                text=full_text,
                output_path=full_audio_path,
            )
            timestamps_data = create_verse_timestamps(
                alignment_data=raw_alignment,
                verses=sanitized_verses,
                book_id=book_id,
                chapter_num=chapter_num,
                relative_audio_path=rel_audio_path,
                verse_nums=verse_nums,
            )
            timestamps_data["raw_alignment"] = raw_alignment
        else:
            # Two-pass mode: standard TTS + standalone forced alignment API
            tts = build_elevenlabs_tts(config, api_key=api_key)
            tts.synthesize(text=full_text, output_path=full_audio_path)
            timestamps_data = align_chapter(
                audio_path=full_audio_path,
                full_text=full_text,
                verses=sanitized_verses,
                book_id=book_id,
                chapter_num=chapter_num,
                rel_audio_path=rel_audio_path,
                verse_nums=verse_nums,
                api_key=api_key,
            )
    except RuntimeError as e:
        return {
            "book": book_id,
            "chapter": chapter_num,
            "status": "error",
            "message": str(e),
        }

    # 4. Inline Validation
    val_report = validate_chapter_alignment(
        sanitized_verses, timestamps_data, config)
    qa_status = "passed" if val_report["passed"] else "flagged"

    # 5. Save standalone chapter JSON backup (isolated per chapter, no shared SQLite)
    # TODO: Long-term, replace the local SQLite sync step with a proper concurrent-safe
    #       store — options include writing directly to Cloudflare D1 via REST API from
    #       each container, or using a Modal-hosted Postgres/Redis instance. The current
    #       approach (JSON backup → local sync → push DB) works but requires a manual
    #       post-run step after each full generation.
    try:
        base_dir = base_data_path or os.environ.get("BASE_DATA_PATH", "./data")
        chapters_dir = os.path.join(
            base_dir, config.bible_version, config.voice_alias, "chapters")
        os.makedirs(chapters_dir, exist_ok=True)
        chapter_json_path = os.path.join(
            chapters_dir, f"{book_id}_{chapter_num}.json")
        backup_payload = {
            "book": book_id,
            "chapter": chapter_num,
            "status": "completed" if val_report["passed"] else "flagged",
            "wer": val_report["wer"],
            "flags": val_report["flags"],
            "verse_timestamps": timestamps_data.get("verse_timestamps", []),
            "word_timestamps": timestamps_data.get("word_timestamps", []),
            "total_verses": val_report["total_verses"],
            "total_words": val_report["total_words"],
        }
        if "alignment_loss" in val_report:
            backup_payload["alignment_loss"] = val_report["alignment_loss"]
        with open(chapter_json_path, "w", encoding="utf-8") as f:
            json.dump(backup_payload, f, indent=2)
    except Exception as e:
        logger.warning(
            f"Could not write chapter JSON backup for {book_id}.{chapter_num}: {e}")

    result_payload = {
        "book": book_id,
        "chapter": chapter_num,
        "status": "completed" if val_report["passed"] else "flagged",
        "wer": val_report["wer"],
        "total_verses": val_report["total_verses"],
        "total_words": val_report["total_words"],
        "flags": val_report["flags"],
    }
    if "alignment_loss" in val_report:
        result_payload["alignment_loss"] = val_report["alignment_loss"]
    return result_payload
