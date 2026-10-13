"""
Tests for ElevenLabs ultra-lean pipeline logic.
"""

import pytest
from src.pipeline_config import GenerationConfig
from src.elevenlabs_pipeline import (
    compute_wer,
    validate_chapter_alignment,
)


def test_compute_wer():
    ref = "In the beginning God created the heavens and the earth."
    hyp = "In the beginning God created the heavens and the earth."
    assert compute_wer(ref, hyp) == 0.0

    hyp_diff = "In the beginning God created heaven and earth."
    wer = compute_wer(ref, hyp_diff)
    assert 0.0 < wer < 0.5


def test_validate_chapter_alignment_pass():
    config = GenerationConfig(voice_id="test_voice")
    expected_verses = [
        "In the beginning God created the heavens and the earth.",
        "The earth was without form, and empty.",
    ]
    timestamps_data = {
        "verse_timestamps": [
            {
                "verse_ref": "gen.1.1",
                "file_path": "test.m4a",
                "start_ms": 0,
                "end_ms": 3000,
                "words": [
                    {"word": "In", "start_ms": 0, "end_ms": 200},
                    {"word": "the", "start_ms": 210, "end_ms": 400},
                    {"word": "beginning", "start_ms": 410, "end_ms": 900},
                    {"word": "God", "start_ms": 910, "end_ms": 1200},
                    {"word": "created", "start_ms": 1210, "end_ms": 1600},
                    {"word": "the", "start_ms": 1610, "end_ms": 1800},
                    {"word": "heavens", "start_ms": 1810, "end_ms": 2200},
                    {"word": "and", "start_ms": 2210, "end_ms": 2400},
                    {"word": "the", "start_ms": 2410, "end_ms": 2600},
                    {"word": "earth.", "start_ms": 2610, "end_ms": 3000},
                ],
            },
            {
                "verse_ref": "gen.1.2",
                "file_path": "test.m4a",
                "start_ms": 3200,
                "end_ms": 6000,
                "words": [
                    {"word": "The", "start_ms": 3200, "end_ms": 3400},
                    {"word": "earth", "start_ms": 3410, "end_ms": 3800},
                    {"word": "was", "start_ms": 3810, "end_ms": 4100},
                    {"word": "without", "start_ms": 4110, "end_ms": 4600},
                    {"word": "form,", "start_ms": 4610, "end_ms": 5000},
                    {"word": "and", "start_ms": 5200, "end_ms": 5400},
                    {"word": "empty.", "start_ms": 5410, "end_ms": 6000},
                ],
            },
        ],
        "word_timestamps": [
            {"word": "In", "start_ms": 0, "end_ms": 200},
            {"word": "the", "start_ms": 210, "end_ms": 400},
            {"word": "beginning", "start_ms": 410, "end_ms": 900},
            {"word": "God", "start_ms": 910, "end_ms": 1200},
            {"word": "created", "start_ms": 1210, "end_ms": 1600},
            {"word": "the", "start_ms": 1610, "end_ms": 1800},
            {"word": "heavens", "start_ms": 1810, "end_ms": 2200},
            {"word": "and", "start_ms": 2210, "end_ms": 2400},
            {"word": "the", "start_ms": 2410, "end_ms": 2600},
            {"word": "earth.", "start_ms": 2610, "end_ms": 3000},
            {"word": "The", "start_ms": 3200, "end_ms": 3400},
            {"word": "earth", "start_ms": 3410, "end_ms": 3800},
            {"word": "was", "start_ms": 3810, "end_ms": 4100},
            {"word": "without", "start_ms": 4110, "end_ms": 4600},
            {"word": "form,", "start_ms": 4610, "end_ms": 5000},
            {"word": "and", "start_ms": 5200, "end_ms": 5400},
            {"word": "empty.", "start_ms": 5410, "end_ms": 6000},
        ],
    }

    result = validate_chapter_alignment(
        expected_verses, timestamps_data, config)
    assert result["passed"] is True
    assert len(result["flags"]) == 0
    assert result["wer"] == 0.0


def test_validate_chapter_alignment_flags():
    config = GenerationConfig(voice_id="test_voice")
    expected_verses = [
        "In the beginning God created the heavens and the earth.",
        "The earth was without form, and empty.",
    ]
    # Only 1 verse returned (missing verse) + 0ms word
    timestamps_data = {
        "verse_timestamps": [
            {
                "verse_ref": "gen.1.1",
                "file_path": "test.m4a",
                "start_ms": 0,
                "end_ms": 3000,
                "words": [
                    {"word": "In", "start_ms": 0, "end_ms": 0},  # 0ms word
                    {"word": "beginning", "start_ms": 0, "end_ms": 0},  # 0ms word
                ],
            }
        ],
        "word_timestamps": [
            {"word": "In", "start_ms": 0, "end_ms": 0},
            {"word": "beginning", "start_ms": 0, "end_ms": 0},
        ],
    }

    result = validate_chapter_alignment(
        expected_verses, timestamps_data, config)
    assert result["passed"] is False
    assert any("Verse count mismatch" in f for f in result["flags"])
    assert any("0ms duration word" in f for f in result["flags"])


def test_database_chapter_helpers(tmp_path):
    import sqlite3
    from src.database import get_chapter_verses_from_db, save_chapter_timestamps

    # 1. Test get_chapter_verses_from_db
    bible_db = str(tmp_path / "test_bible.db")
    conn = sqlite3.connect(bible_db)
    conn.execute(
        "CREATE TABLE verses (id INTEGER PRIMARY KEY, book_id TEXT, chapter_num INTEGER, verse_num INTEGER, text TEXT)"
    )
    conn.execute(
        "INSERT INTO verses (book_id, chapter_num, verse_num, text) VALUES ('jas', 1, 1, 'James, a servant of God...')"
    )
    conn.commit()
    conn.close()

    verses = get_chapter_verses_from_db(bible_db, "jas", 1)
    assert len(verses) == 1
    assert "James, a servant" in verses[0]

    # 2. Test save_chapter_timestamps
    ts_db = str(tmp_path / "test_timestamps.db")
    ts_data = {
        "verse_timestamps": [
            {
                "verse_ref": "jas.1.1",
                "file_path": "test.m4a",
                "start_ms": 0,
                "end_ms": 1500,
                "words": [
                    {"word": "James,", "start_ms": 0,
                        "end_ms": 500, "word_index": 0},
                    {"word": "a", "start_ms": 510, "end_ms": 600, "word_index": 1},
                ],
            }
        ]
    }
    save_chapter_timestamps(ts_db, ts_data)

    conn2 = sqlite3.connect(ts_db)
    v_rows = conn2.execute(
        "SELECT verse_ref, start_ms, end_ms FROM verse_timestamps").fetchall()
    w_rows = conn2.execute(
        "SELECT verse_ref, word, word_index FROM word_timestamps").fetchall()
    conn2.close()

    assert len(v_rows) == 1
    assert v_rows[0][0] == "jas.1.1"
    assert len(w_rows) == 2


def test_spoken_announcements_and_preprocessing():
    from src.books import get_spoken_book_title, format_chapter_announcement
    from src.text_utils import prepare_chapter_text, sanitize_verse_text
    from src.forced_alignment import create_verse_timestamps

    # 1. Numbered books check
    assert get_spoken_book_title("1pe") == "First Peter"
    assert get_spoken_book_title("1 Peter") == "First Peter"
    assert get_spoken_book_title("2pe") == "Second Peter"
    assert get_spoken_book_title("1jn") == "First John"
    assert get_spoken_book_title("3jn") == "Third John"
    assert get_spoken_book_title("1sa") == "First Samuel"
    assert get_spoken_book_title("2ch") == "Second Chronicles"
    assert get_spoken_book_title("psa") == "Psalm"

    # 2. Announcements check
    assert format_chapter_announcement("1pe", 1) == "First Peter, Chapter 1."
    assert format_chapter_announcement("3jn", 1) == "Third John, Chapter 1."
    assert format_chapter_announcement("psa", 23) == "Psalm 23."

    # 3. Text sanitization
    raw_verse = "Peter, an apostle (of Jesus Christ) [the Lord]."
    cleaned = sanitize_verse_text(raw_verse)
    assert "(" not in cleaned and ")" not in cleaned
    assert "[" not in cleaned and "]" not in cleaned

    # 4. prepare_chapter_text
    full_text, sanitized_verses, announcement = prepare_chapter_text(
        verses=[raw_verse],
        book_id="1pe",
        chapter_num=1,
        version="web",
        include_announcement=True,
    )
    assert announcement == "First Peter, Chapter 1."
    assert full_text.startswith("First Peter, Chapter 1. Peter, an apostle")

    # 5. Forced alignment ignores announcement prefix for verse timestamps
    simulated_words = [
        {"text": "First", "start": 0.1, "end": 0.5},
        {"text": "Peter,", "start": 0.6, "end": 1.0},
        {"text": "Chapter", "start": 1.1, "end": 1.5},
        {"text": "1.", "start": 1.6, "end": 1.9},
        {"text": "Peter,", "start": 2.3, "end": 2.7},
        {"text": "an", "start": 2.8, "end": 2.9},
        {"text": "apostle", "start": 3.0, "end": 3.4},
        {"text": "of", "start": 3.5, "end": 3.6},
        {"text": "Jesus", "start": 3.7, "end": 4.0},
        {"text": "Christ", "start": 4.1, "end": 4.4},
        {"text": "the", "start": 4.5, "end": 4.7},
        {"text": "Lord.", "start": 4.8, "end": 5.2},
    ]
    alignment_data = {"words": simulated_words}
    mapped = create_verse_timestamps(
        alignment_data, sanitized_verses, "1pe", 1, "audio.m4a")
    verse_1 = mapped["verse_timestamps"][0]
    # Verse 1 should start after announcement (~2300ms)
    assert verse_1["start_ms"] == 2300
    assert verse_1["words"][0]["word"] == "Peter,"


def test_r2_key_and_config():
    from src.pipeline_config import GenerationConfig
    config = GenerationConfig(
        bible_version="web",
        voice_alias="marcus",
        voice_id="test_voice",
        upload_to_r2=True,
    )
    assert config.upload_to_r2 is True
    r2_key = config.get_r2_key("jas", 1)
    assert r2_key == "audio/web/marcus/jas/jas_1.m4a"


def test_check_quota_preflight(monkeypatch):
    from unittest.mock import MagicMock
    import requests
    from src.elevenlabs_pipeline import check_quota_preflight

    # 1. No threshold set -> returns True immediately
    can_proceed, rem, msg = check_quota_preflight(
        api_key="key", min_characters=None)
    assert can_proceed is True

    # 2. Quota is sufficient (100,000 limit, 20,000 used -> 80,000 remaining >= 50,000)
    mock_res_ok = MagicMock()
    mock_res_ok.status_code = 200
    mock_res_ok.json.return_value = {
        "character_limit": 100000, "character_count": 20000}
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: mock_res_ok)

    can_proceed, rem, msg = check_quota_preflight(
        api_key="key", min_characters=50000)
    assert can_proceed is True
    assert rem == 80000

    # 3. Quota is insufficient (100,000 limit, 95,000 used -> 5,000 remaining < 50,000)
    mock_res_low = MagicMock()
    mock_res_low.status_code = 200
    mock_res_low.json.return_value = {
        "character_limit": 100000, "character_count": 95000}
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: mock_res_low)

    can_proceed, rem, msg = check_quota_preflight(
        api_key="key", min_characters=50000)
    assert can_proceed is False
    assert rem == 5000
    assert "Insufficient" in msg

    # 4. Missing user_read permission -> warning, but does not block
    mock_res_unauth = MagicMock()
    mock_res_unauth.status_code = 401
    mock_res_unauth.json.return_value = {
        "detail": {"message": "missing permission user_read"}}
    monkeypatch.setattr(requests, "get", lambda *args,
                        **kwargs: mock_res_unauth)

    can_proceed, rem, msg = check_quota_preflight(
        api_key="key", min_characters=50000)
    assert can_proceed is True
    assert "missing 'user_read' permission" in msg


def test_character_alignment_to_words():
    from unittest.mock import MagicMock
    from src.tts.elevenlabs import ElevenLabsTTS

    mock_alignment = MagicMock()
    mock_alignment.characters = ["I", "n", " ",
                                 "t", "h", "e", " ", "e", "n", "d", "."]
    mock_alignment.character_start_times_seconds = [
        0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    mock_alignment.character_end_times_seconds = [
        0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1]

    words = ElevenLabsTTS._character_alignment_to_words(mock_alignment)
    assert len(words) == 3
    assert words[0]["text"] == "In"
    assert words[0]["start"] == 0.0
    assert words[0]["end"] == 0.2

    assert words[1]["text"] == "the"
    assert words[1]["start"] == 0.3
    assert words[1]["end"] == 0.6

    assert words[2]["text"] == "end."
    assert words[2]["start"] == 0.7
    assert words[2]["end"] == 1.1
