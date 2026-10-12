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
