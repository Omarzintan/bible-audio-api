"""
Generates and populates journeys.db from the audio_timestamps.db.

Run locally after audio data changes, then upload journeys.db to PythonAnywhere.

Usage:
    python pythonanywhere/generate_journeys.py
"""

import os
import sqlite3
from enum import Enum

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
JOURNEYS_DB = os.path.join(SCRIPT_DIR, "journeys.db")


class SplitMode(str, Enum):
    INDEPENDENT = "independent"  # day_books → day session, night_books → night session
    SEQUENTIAL = "sequential"   # single books pool, day draws first then night continues
    INTERLEAVED = "interleaved"  # both sessions draw from group_a + group_b each


def get_audio_db_path(version="kjv"):
    return os.path.join(PROJECT_ROOT, "data", version, "default", "audio_timestamps.db")


OT_BOOKS = [
    "gen", "exod", "lev", "num", "deut", "josh", "judg", "ruth",
    "1sam", "2sam", "1kgs", "2kgs", "1chr", "2chr", "ezra", "neh",
    "esth", "job", "ps", "prov", "eccl", "song", "isa", "jer",
    "lam", "ezek", "dan", "hos", "joel", "amos", "obad", "jonah",
    "mic", "nah", "hab", "zeph", "hag", "zech", "mal",
]

NT_BOOKS = [
    "matt", "mark", "luke", "john", "acts", "rom", "1cor", "2cor",
    "gal", "eph", "phil", "col", "1thess", "2thess", "1tim", "2tim",
    "titus", "phlm", "heb", "jas", "1pet", "2pet", "1john", "2john",
    "3john", "jude", "rev",
]

# Add new journey configs here — each one will be picked up automatically.
# day_books  → chapters assigned to the morning session
# night_books → chapters assigned to the evening session
JOURNEY_CONFIGS = [
    # {
    # "id": "whole_bible",
    # "title": "The Whole Bible",
    # "description": "Genesis to Revelation",
    # "icon": "menu_book",
    # "day_books": OT_BOOKS,
    # "night_books": NT_BOOKS,
    # "day_target_s": 20 * 60,    # OT morning session: ~20 min
    # "night_target_s": 10 * 60,  # NT evening session: ~10 min
    # "version": "kjv",
    # },
    # Example — sequential: single pool split between day and night sessions
    {
        "id": "psalms",
        "title": "The Psalms",
        "description": "A journey through the Psalms, morning and evening",
        "icon": "auto_stories",
        "split_mode": "sequential",
        "books": ["ps"],
        "day_target_s": 10 * 60,
        "night_target_s": 10 * 60,
        "version": "kjv",
    },
    {
        "id": "proverbs",
        "title": "Proverbs",
        "description": "A journey through the book of Proverbs, morning and evening",
        "icon": "auto_stories",
        "split_mode": "sequential",
        "books": ["prov"],
        "day_target_s": 10 * 60,
        "night_target_s": 10 * 60,
        "version": "kjv",
    },
    {
        "id": "wisdom_books",
        "title": "Wisdom Books",
        "description": "A journey through the wisdom books: Proverbs, Ecclesiastes, and Song of Songs",
        "icon": "auto_stories",
        "split_mode": "sequential",
        "books": ["prov", "eccl", "song"],
        "day_target_s": 10 * 60,
        "night_target_s": 10 * 60,
        "version": "kjv",
    },
    {
        "id": "major_prophets",
        "title": "Major Prophets",
        "description": "A journey through the major prophets: Isaiah, Jeremiah, Lamentations, Ezekiel, and Daniel",
        "icon": "auto_stories",
        "split_mode": "sequential",
        "books": ["isa", "jer", "lam", "ezek", "dan"],
        "day_target_s": 10 * 60,
        "night_target_s": 10 * 60,
        "version": "kjv",
    },
    {
        "id": "minor_prophets",
        "title": "Minor Prophets",
        "description": "A journey through the minor prophets",
        "icon": "auto_stories",
        "split_mode": "sequential",
        "books": ["hos", "joel", "amos", "obad", "jonah", "mic", "nah", "hab", "zeph", "hag", "zech", "mal"],
        "day_target_s": 10 * 60,
        "night_target_s": 10 * 60,
        "version": "kjv",
    },
    {
        "id": "paul_letters",
        "title": "Paul's Letters",
        "description": "A journey through Paul's letters",
        "icon": "auto_stories",
        "split_mode": "sequential",
        "books": ["rom", "1cor", "2cor", "gal", "eph", "phil", "col", "1thess", "2thess", "1tim", "2tim", "titus", "phlm"],
        "day_target_s": 10 * 60,
        "night_target_s": 10 * 60,
        "version": "kjv",
    },
    {
        "id": "gospels_and_acts",
        "title": "Gospels and Acts",
        "description": "A journey through the Gospels and Acts",
        "icon": "auto_stories",
        "split_mode": "sequential",
        "books": ["matt", "mark", "luke", "john", "acts"],
        "day_target_s": 10 * 60,
        "night_target_s": 10 * 60,
        "version": "kjv",
    },
    # Example — interleaved: both sessions draw from two independent groups
    {
        "id": "whole_bible_balanced",
        "title": "The Whole Bible",
        "description": "A balanced journey through the entire Bible",
        "icon": "menu_book",
        "split_mode": "interleaved",
        # first pool (e.g. OT, or ["ps", "prov"])
        "group_a": OT_BOOKS,
        # second pool (e.g. NT, or ["matt", "john"])
        "group_b": NT_BOOKS,
        "a_per_session_s": 10 * 60,    # how much of group A per session
        "b_per_session_s": 10 * 60,     # how much of group B per session
        "version": "kjv",
    },
]


def get_chapter_durations(version):
    conn = sqlite3.connect(get_audio_db_path(version))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        SELECT book, chapter,
               ROUND((MAX(end_ms) - MIN(start_ms)) / 1000.0, 2) AS duration_s
        FROM (
            SELECT
                substr(verse_ref, 1, instr(verse_ref, '.') - 1) AS book,
                CAST(substr(verse_ref, instr(verse_ref, '.') + 1,
                    instr(substr(verse_ref, instr(verse_ref, '.') + 1), '.') - 1)
                AS INTEGER) AS chapter,
                start_ms, end_ms
            FROM verse_timestamps
        ) t
        GROUP BY book, chapter
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def build_ordered_pool(chapters, book_list):
    by_book = {}
    for ch in chapters:
        by_book.setdefault(ch["book"], []).append(ch)
    pool = []
    for book in book_list:
        pool.extend(sorted(by_book.get(book, []), key=lambda x: x["chapter"]))
    return pool


def _drain_pool(pool: list, target_s: float) -> list:
    """Pop chapters from pool until target duration is reached."""
    chapters, elapsed = [], 0.0
    while pool and elapsed < target_s:
        ch = pool.pop(0)
        chapters.append(ch)
        elapsed += ch["duration_s"]
    return chapters


def _make_entry(day: int, day_chapters: list, night_chapters: list) -> dict:
    return {"day": day, "day_chapters": day_chapters, "night_chapters": night_chapters}


def _schedule_independent(chapters: list, config: dict) -> list:
    """Day and night draw from separate book pools."""
    day_pool = build_ordered_pool(chapters, config["day_books"])
    night_pool = build_ordered_pool(chapters, config["night_books"])
    day_target = config["day_target_s"]
    night_target = config["night_target_s"]

    schedule, day = [], 1
    while day_pool or night_pool:
        schedule.append(_make_entry(
            day,
            _drain_pool(day_pool, day_target),
            _drain_pool(night_pool, night_target),
        ))
        day += 1
    return schedule


def _schedule_sequential(chapters: list, config: dict) -> list:
    """Single pool consumed continuously — day draws first, night continues."""
    pool = build_ordered_pool(chapters, config["books"])
    day_target = config["day_target_s"]
    night_target = config["night_target_s"]

    schedule, day = [], 1
    while pool:
        schedule.append(_make_entry(
            day,
            _drain_pool(pool, day_target),
            _drain_pool(pool, night_target),
        ))
        day += 1
    return schedule


def _schedule_interleaved(chapters: list, config: dict) -> list:
    """Both sessions draw from group_a then group_b, advancing each pool independently."""
    a_pool = build_ordered_pool(chapters, config["group_a"])
    b_pool = build_ordered_pool(chapters, config["group_b"])
    a_target = config["a_per_session_s"]
    b_target = config["b_per_session_s"]

    schedule, day = [], 1
    while a_pool or b_pool:
        schedule.append(_make_entry(
            day,
            _drain_pool(a_pool, a_target) + _drain_pool(b_pool, b_target),
            _drain_pool(a_pool, a_target) + _drain_pool(b_pool, b_target),
        ))
        day += 1
    return schedule


_SCHEDULE_BUILDERS = {
    SplitMode.INDEPENDENT: _schedule_independent,
    SplitMode.SEQUENTIAL:  _schedule_sequential,
    SplitMode.INTERLEAVED: _schedule_interleaved,
}


def generate_schedule(config: dict) -> list:
    chapters = get_chapter_durations(config["version"])
    split_mode = SplitMode(config.get("split_mode", SplitMode.INDEPENDENT))
    return _SCHEDULE_BUILDERS[split_mode](chapters, config)


def fmt(s):
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    return f"{h}h {m}m {sec}s" if h else f"{m}m {sec}s"


def init_db(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS journeys (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT,
            icon TEXT,
            total_days INTEGER,
            total_chapters INTEGER,
            total_listening_time TEXT
        );

        CREATE TABLE IF NOT EXISTS journey_days (
            journey_id TEXT NOT NULL,
            day INTEGER NOT NULL,
            session TEXT NOT NULL CHECK(session IN ('day', 'night')),
            book TEXT NOT NULL,
            chapter INTEGER NOT NULL,
            duration_s REAL NOT NULL,
            sort_order INTEGER NOT NULL,
            FOREIGN KEY (journey_id) REFERENCES journeys(id)
        );

        CREATE INDEX IF NOT EXISTS idx_journey_days
            ON journey_days(journey_id, day, session);
    """)


def populate_journey(conn, config):
    journey_id = config["id"]

    conn.execute(
        "DELETE FROM journey_days WHERE journey_id = ?", (journey_id,))
    conn.execute("DELETE FROM journeys WHERE id = ?", (journey_id,))

    schedule = generate_schedule(config)

    total_chapters = 0
    total_s = 0.0

    for entry in schedule:
        day = entry["day"]
        for i, ch in enumerate(entry["day_chapters"]):
            conn.execute(
                "INSERT INTO journey_days VALUES (?, ?, ?, ?, ?, ?, ?)",
                (journey_id, day, "day", ch["book"],
                 ch["chapter"], ch["duration_s"], i),
            )
            total_chapters += 1
            total_s += ch["duration_s"]
        for i, ch in enumerate(entry["night_chapters"]):
            conn.execute(
                "INSERT INTO journey_days VALUES (?, ?, ?, ?, ?, ?, ?)",
                (journey_id, day, "night", ch["book"],
                 ch["chapter"], ch["duration_s"], i),
            )
            total_chapters += 1
            total_s += ch["duration_s"]

    conn.execute(
        "INSERT INTO journeys VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            journey_id,
            config["title"],
            config["description"],
            config["icon"],
            len(schedule),
            total_chapters,
            fmt(total_s),
        ),
    )

    return len(schedule), total_chapters, total_s


if __name__ == "__main__":
    conn = sqlite3.connect(JOURNEYS_DB)
    try:
        init_db(conn)
        for config in JOURNEY_CONFIGS:
            days, chapters, total_s = populate_journey(conn, config)
            conn.commit()
            print(
                f"✅ '{config['id']}' — {days} days | {chapters} chapters | {fmt(total_s)} total"
            )
    finally:
        conn.close()
