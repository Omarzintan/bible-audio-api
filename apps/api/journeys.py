"""
Journeys module — business logic for the Day & Night audio feature.

Provides read-only access to journeys.db which is pre-populated by
generate_journeys.py and uploaded to PythonAnywhere.
"""

import os
import sqlite3
from typing import Optional

JOURNEYS_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journeys.db")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(JOURNEYS_DB)
    conn.row_factory = sqlite3.Row
    return conn


def get_all_journeys() -> list:
    """Return the catalog of all available journeys."""
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT id, title, description, icon FROM journeys ORDER BY rowid"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_journey_metadata(journey_id: str) -> Optional[dict]:
    """Return metadata for a single journey, or None if not found."""
    conn = _get_conn()
    try:
        row = conn.execute(
            """SELECT id, title, description, icon,
                      total_days, total_chapters, total_listening_time
               FROM journeys WHERE id = ?""",
            (journey_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_journey_day(journey_id: str, day: int) -> Optional[dict]:
    """
    Return the day and night sessions for a specific day of a journey.
    Returns None if the journey doesn't exist or the day is out of range.
    """
    conn = _get_conn()
    try:
        journey = conn.execute(
            "SELECT total_days FROM journeys WHERE id = ?", (journey_id,)
        ).fetchone()
        if not journey:
            return None

        total_days = journey["total_days"]
        if day < 1 or day > total_days:
            return None

        rows = conn.execute(
            """SELECT session, book, chapter, duration_s
               FROM journey_days
               WHERE journey_id = ? AND day = ?
               ORDER BY session, sort_order""",
            (journey_id, day),
        ).fetchall()

        day_chapters = [
            {"book": r["book"], "chapter": r["chapter"], "duration_s": r["duration_s"]}
            for r in rows if r["session"] == "day"
        ]
        night_chapters = [
            {"book": r["book"], "chapter": r["chapter"], "duration_s": r["duration_s"]}
            for r in rows if r["session"] == "night"
        ]

        def session_obj(chapters):
            total = round(sum(c["duration_s"] for c in chapters), 2)
            m, s = divmod(int(total), 60)
            return {
                "chapters": chapters,
                "total_duration": total,
                "formatted_time": f"{m}m {s}s",
            }

        return {
            "day": day,
            "day_session": session_obj(day_chapters),
            "night_session": session_obj(night_chapters),
        }
    finally:
        conn.close()
