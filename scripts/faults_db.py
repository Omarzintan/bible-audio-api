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


def review_interactive(db_path: str, min_severity: Optional[str] = None):
    """Page through pending faults and mark each as verified, dismissed, or skip.

    Commands:
        v / verify  — mark verified (will be picked up by modal_remediate.py)
        d / dismiss — mark dismissed (false positive, won't be re-queued)
        s / skip    — leave as pending, move on
        q / quit    — stop and show summary
    """
    _rank = {"critical": 3, "major": 2, "minor": 1}
    rows = query_faults(db_path, ["pending"])
    if min_severity:
        min_rank = _rank.get(min_severity, 1)
        rows = [r for r in rows if _rank.get(r["severity"], 1) >= min_rank]

    if not rows:
        print("✅ No pending faults to review.")
        return

    total = len(rows)
    verified = skipped = dismissed = 0

    print(f"\n📋 {total} pending fault(s)  "
          f"[v]erify  [d]ismiss  [s]kip  [q]uit\n")

    for i, row in enumerate(rows, 1):
        print(f"{'─' * 60}")
        print(f"[{i}/{total}]  {row['verse_ref']}"
              f"  severity={row['severity']}  source={row['source']}")
        if row["wer"] is not None:
            print(f"  WER    : {row['wer']:.3f}")
        if row["detail"]:
            print(f"  Detail : {row['detail']}")
        if row["stt_detail"]:
            print(f"  STT    : {row['stt_detail']}")
        print()

        while True:
            choice = input("  > ").strip().lower()
            if choice in ("v", "verify"):
                mark_status(db_path, row["book"], row["chapter"],
                            row["verse_ref"], row["source"], "verified")
                print("  ✅ Verified")
                verified += 1
                break
            elif choice in ("d", "dismiss"):
                mark_status(db_path, row["book"], row["chapter"],
                            row["verse_ref"], row["source"], "dismissed",
                            note="dismissed during review")
                print("  🚫 Dismissed")
                dismissed += 1
                break
            elif choice in ("s", "skip", ""):
                skipped += 1
                break
            elif choice in ("q", "quit"):
                print(f"\n⏹  Stopped at {i}/{total}.")
                _print_review_summary(verified, skipped, dismissed)
                return
            else:
                print("  Unknown command. Use v / d / s / q.")

    print(f"\n✅ Review complete.")
    _print_review_summary(verified, skipped, dismissed)


def _print_review_summary(verified: int, skipped: int, dismissed: int):
    print(f"   Verified : {verified}")
    print(f"   Skipped  : {skipped}")
    print(f"   Dismissed: {dismissed}")
    if verified:
        print(f"\n▶  Run remediation:  modal run modal/modal_remediate.py")


def report_markdown(db_path: str, status: Optional[str] = None,
                    min_severity: Optional[str] = None,
                    source: Optional[str] = None) -> str:
    """Return a Markdown report of faults, optionally filtered by status/severity/source."""
    _rank = {"critical": 3, "major": 2, "minor": 1}
    statuses = [status] if status else [
        "pending", "verified", "dismissed", "remediated"]
    rows = query_faults(db_path, statuses)

    if min_severity:
        min_rank = _rank.get(min_severity, 1)
        rows = [r for r in rows if _rank.get(r["severity"], 1) >= min_rank]

    if source:
        rows = [r for r in rows if r["source"] == source]

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# Fault Report — {now}",
        f"",
        f"**DB**: `{db_path}`  ",
        f"**Filter**: status={status or 'all'}  severity>={min_severity or 'minor'}  source={source or 'all'}  ",
        f"**Total**: {len(rows)} fault(s)",
        f"",
    ]

    if not rows:
        lines.append("_No faults matched the filter._")
        return "\n".join(lines)

    lines += [
        "| Book | Ch | Verse | Severity | Source | Status | WER | Detail |",
        "|------|----|-------|----------|--------|--------|-----|--------|",
    ]
    for r in rows:
        wer = f"{r['wer']:.3f}" if r["wer"] is not None else ""
        detail = (r["detail"] or "").replace("|", "\\|")
        if len(detail) > 80:
            detail = detail[:77] + "..."
        lines.append(
            f"| {r['book']} | {r['chapter']} | {r['verse_ref']} "
            f"| {r['severity']} | {r['source']} | {r['status']} "
            f"| {wer} | {detail} |"
        )

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse as _ap
    import sys as _sys

    _parser = _ap.ArgumentParser(description="faults.db CLI")
    _sub = _parser.add_subparsers(dest="cmd")

    _r = _sub.add_parser("review", help="Interactively review pending faults")
    _r.add_argument("db", nargs="?", default="faults.db")
    _r.add_argument("--min-severity", default=None,
                    choices=["minor", "major", "critical"])

    _s = _sub.add_parser(
        "summary", help="Print fault counts by status/severity")
    _s.add_argument("db", nargs="?", default="faults.db")

    _rp = _sub.add_parser("report", help="Dump faults to a Markdown table")
    _rp.add_argument("db", nargs="?", default="faults.db")
    _rp.add_argument("--status", default=None,
                     choices=["pending", "verified",
                              "dismissed", "remediated"],
                     help="Filter by status (default: all)")
    _rp.add_argument("--min-severity", default=None,
                     choices=["minor", "major", "critical"])
    _rp.add_argument("--source", default=None,
                     choices=["stt", "db", "both"],
                     help="Filter by fault source (default: all)")
    _rp.add_argument("--output", default=None,
                     help="Write to a file instead of stdout (auto-named when --source is set)")

    _args = _parser.parse_args()

    if _args.cmd == "review":
        review_interactive(_args.db, _args.min_severity)
    elif _args.cmd == "summary":
        _result = summary(_args.db)
        print(f"\n📊 {_args.db}")
        for _status, _sevs in sorted(_result.items()):
            _total = sum(_sevs.values())
            _detail = "  ".join(
                f"{sev}={n}" for sev, n in sorted(_sevs.items()))
            print(f"   {_status:12s}: {_total:4d}  ({_detail})")
        print()
    elif _args.cmd == "report":
        _md = report_markdown(_args.db, _args.status,
                              _args.min_severity, _args.source)
        _out = _args.output
        if _out is None and _args.source:
            _out = f"faults_report_{_args.source}.md"
        if _out:
            with open(_out, "w") as _f:
                _f.write(_md + "\n")
            print(f"📄 Report written to {_out}")
        else:
            print(_md)
    else:
        _parser.print_help()
        _sys.exit(1)
