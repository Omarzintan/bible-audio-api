"""Persistent fault store backed by a dedicated SQLite database.

Faults are keyed on (book, chapter, verse_ref, source). Re-running
validation refreshes detection data (WER, LLM score, severity, detail)
while preserving any review work (status, reviewer_note, reviewed_at).
"""

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS faults (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT    NOT NULL,
    book            TEXT    NOT NULL,
    chapter         INTEGER NOT NULL,
    verse_ref       TEXT    NOT NULL,
    source          TEXT    NOT NULL,
    severity        TEXT    NOT NULL,
    file_path       TEXT,
    start_ms        INTEGER,
    end_ms          INTEGER,
    wer             REAL,
    llm_score       REAL,
    llm_flags       TEXT,
    detail          TEXT,
    stt_detail      TEXT,
    status          TEXT    NOT NULL DEFAULT 'pending',
    reviewer_note   TEXT,
    detected_at     TEXT    NOT NULL,
    reviewed_at     TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS faults_key
    ON faults (book, chapter, verse_ref, source);
"""

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    conn.commit()
    return conn


def _parse_wer(detail: str) -> Optional[float]:
    m = re.search(r"WER=([\d.]+)", detail)
    return float(m.group(1)) if m else None


def _parse_llm_score(detail: str) -> Optional[float]:
    m = re.search(r"LLM=([\d.]+)", detail)
    return float(m.group(1)) if m else None


def _parse_llm_flags(detail: str) -> Optional[List[str]]:
    m = re.search(r"flags=(\[.*?\])", detail)
    if m:
        try:
            return json.loads(m.group(1).replace("'", '"'))
        except Exception:
            pass
    return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def upsert_faults(db_path: str, run_id: str,
                  chapters: List[Dict[str, Any]]) -> int:
    """Upsert faults from a validation run.

    Detection fields (wer, llm_score, severity, detail, …) are always
    refreshed. ``status`` and ``reviewer_note`` are preserved so review
    work is never overwritten.

    Returns the number of fault rows written.
    """
    conn = _connect(db_path)
    now = datetime.now(timezone.utc).isoformat()
    written = 0

    for chapter in chapters:
        book = chapter["book"]
        chapter_num = chapter["chapter"]
        file_path = chapter.get("file_path")

        for verse in chapter.get("verses", []):
            detail = verse.get("detail", "")
            wer = _parse_wer(detail)
            llm_score = _parse_llm_score(detail)
            llm_flags = _parse_llm_flags(detail)

            conn.execute(
                """
                INSERT INTO faults
                    (run_id, book, chapter, verse_ref, source, severity,
                     file_path, start_ms, end_ms, wer, llm_score, llm_flags,
                     detail, stt_detail, detected_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT (book, chapter, verse_ref, source) DO UPDATE SET
                    run_id      = excluded.run_id,
                    severity    = excluded.severity,
                    file_path   = excluded.file_path,
                    start_ms    = excluded.start_ms,
                    end_ms      = excluded.end_ms,
                    wer         = excluded.wer,
                    llm_score   = excluded.llm_score,
                    llm_flags   = excluded.llm_flags,
                    detail      = excluded.detail,
                    stt_detail  = excluded.stt_detail,
                    detected_at = excluded.detected_at
                """,
                (
                    run_id, book, chapter_num,
                    verse["ref"], verse.get("source", "db"), verse["severity"],
                    file_path, verse.get("start_ms"), verse.get("end_ms"),
                    wer, llm_score,
                    json.dumps(llm_flags) if llm_flags else None,
                    detail, verse.get("stt_detail"),
                    now,
                ),
            )
            written += 1

    conn.commit()
    conn.close()
    return written


def mark_status(db_path: str, book: str, chapter: int, verse_ref: str,
                source: str, status: str, note: Optional[str] = None):
    """Update review status for a single fault row."""
    conn = _connect(db_path)
    reviewed_at = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE faults
           SET status = ?, reviewer_note = ?, reviewed_at = ?
         WHERE book = ? AND chapter = ? AND verse_ref = ? AND source = ?
        """,
        (status, note, reviewed_at, book, chapter, verse_ref, source),
    )
    conn.commit()
    conn.close()


def query_pending(db_path: str) -> List[sqlite3.Row]:
    """Return all pending faults ordered by severity then book/chapter."""
    return query_faults(db_path, ["pending"])


def query_faults(db_path: str, statuses: List[str]) -> List[sqlite3.Row]:
    """Return faults matching the given statuses, ordered by severity then book/chapter."""
    conn = _connect(db_path)
    placeholders = ",".join("?" * len(statuses))
    rows = conn.execute(
        f"""
        SELECT * FROM faults
         WHERE status IN ({placeholders})
         ORDER BY
            CASE severity
                WHEN 'critical' THEN 1
                WHEN 'major'    THEN 2
                ELSE                 3
            END,
            book, chapter
        """,
        statuses,
    ).fetchall()
    conn.close()
    return rows


def mark_chapter_remediated(db_path: str, book: str, chapter: int,
                            note: str, target_statuses: List[str]):
    """Mark faults for a chapter as remediated, restricted to target_statuses."""
    conn = _connect(db_path)
    placeholders = ",".join("?" * len(target_statuses))
    conn.execute(
        f"""
        UPDATE faults SET status = 'remediated', reviewer_note = ?,
               reviewed_at = datetime('now')
         WHERE book = ? AND chapter = ? AND status IN ({placeholders})
        """,
        (note, book, chapter, *target_statuses),
    )
    conn.commit()
    conn.close()


def export_json(db_path: str, output_path: str,
                status: Optional[str] = None):
    """Export faults grouped by chapter to JSON, optionally filtered by status."""
    conn = _connect(db_path)
    sql = "SELECT * FROM faults"
    params: tuple = ()
    if status:
        sql += " WHERE status = ?"
        params = (status,)
    sql += " ORDER BY book, chapter, verse_ref"
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    chapters_map: Dict[str, Any] = {}
    for row in rows:
        key = f"{row['book']}.{row['chapter']}"
        if key not in chapters_map:
            chapters_map[key] = {
                "book":      row["book"],
                "chapter":   row["chapter"],
                "file_path": row["file_path"],
                "verses":    [],
            }
        entry = dict(row)
        if entry.get("llm_flags"):
            try:
                entry["llm_flags"] = json.loads(entry["llm_flags"])
            except Exception:
                pass
        chapters_map[key]["verses"].append(entry)

    with open(output_path, "w") as f:
        json.dump(list(chapters_map.values()), f, indent=2)


def summary(db_path: str) -> Dict[str, Any]:
    """Return counts grouped by status and severity for a quick overview."""
    conn = _connect(db_path)
    rows = conn.execute(
        "SELECT status, severity, COUNT(*) as n FROM faults GROUP BY status, severity"
    ).fetchall()
    conn.close()
    result: Dict[str, Any] = {}
    for row in rows:
        result.setdefault(row["status"], {})[row["severity"]] = row["n"]
    return result
