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
    expected_text   TEXT,
    actual_text     TEXT,
    status          TEXT    NOT NULL DEFAULT 'pending',
    reviewer_note   TEXT,
    detected_at     TEXT    NOT NULL,
    reviewed_at     TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS faults_key
    ON faults (book, chapter, verse_ref, source);
"""

_MIGRATIONS = [
    "ALTER TABLE faults ADD COLUMN expected_text TEXT",
    "ALTER TABLE faults ADD COLUMN actual_text TEXT",
    "ALTER TABLE faults ADD COLUMN remediation_count INTEGER NOT NULL DEFAULT 0",
]

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    for migration in _MIGRATIONS:
        try:
            conn.execute(migration)
        except sqlite3.OperationalError:
            pass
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
                     detail, stt_detail, expected_text, actual_text, detected_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT (book, chapter, verse_ref, source) DO UPDATE SET
                    run_id        = excluded.run_id,
                    severity      = excluded.severity,
                    file_path     = excluded.file_path,
                    start_ms      = excluded.start_ms,
                    end_ms        = excluded.end_ms,
                    wer           = excluded.wer,
                    llm_score     = excluded.llm_score,
                    llm_flags     = excluded.llm_flags,
                    detail        = excluded.detail,
                    stt_detail    = excluded.stt_detail,
                    expected_text = excluded.expected_text,
                    actual_text   = excluded.actual_text,
                    detected_at   = excluded.detected_at
                """,
                (
                    run_id, book, chapter_num,
                    verse["ref"], verse.get("source", "db"), verse["severity"],
                    file_path, verse.get("start_ms"), verse.get("end_ms"),
                    wer, llm_score,
                    json.dumps(llm_flags) if llm_flags else None,
                    detail, verse.get("stt_detail"),
                    verse.get("expected"), verse.get("actual"),
                    now,
                ),
            )
            written += 1

    conn.commit()
    conn.close()
    return written


def rerun_llm_skips(db_path: str, judge_backend) -> Dict[str, int]:
    """Re-run the LLM judge for all LLM_SKIP faults that have stored transcripts.

    - If the judge returns clean (score >= 0.85, no flags): auto-dismisses the fault.
    - Otherwise: updates llm_score, llm_flags, severity, detail in-place.

    Returns counts: {"retried", "resolved", "still_flagged", "no_text"}.
    """
    conn = _connect(db_path)
    rows = conn.execute(
        "SELECT * FROM faults WHERE llm_flags LIKE '%LLM_SKIP%'"
        " AND status NOT IN ('dismissed', 'remediated')"
    ).fetchall()
    conn.close()

    stats = {"retried": 0, "resolved": 0, "still_flagged": 0, "no_text": 0}
    _wer_threshold = 0.15
    update_conn = _connect(db_path)

    for row in rows:
        expected = row["expected_text"]
        actual = row["actual_text"]
        if not expected or not actual:
            stats["no_text"] += 1
            continue

        print(f"  🤖 Re-judging {row['verse_ref']}...")
        result = judge_backend.judge(expected, actual)
        stats["retried"] += 1

        outcome = result.get("outcome", "ok")
        llm_score = result.get("score")
        llm_flags = list(result.get("flags") or [])
        note = result.get("note", "")

        if outcome == "unavailable":
            print(f"    ⚠️  Still unavailable, skipping update")
            continue

        if outcome == "parse_error" and not llm_flags:
            llm_flags = ["LLM_ERR"]
        elif llm_score is not None and llm_score < 0.85 and not llm_flags:
            llm_flags = ["QUALITY_FAIL"]

        clean = (llm_score is not None and llm_score >= 0.85 and not llm_flags
                 and (row["wer"] is None or row["wer"] <= _wer_threshold))

        wer = row["wer"]
        detail = f"chapter WER={wer:.3f}" if wer is not None else "chapter WER=N/A"
        if llm_score is not None:
            detail += f"  LLM={llm_score:.2f}"
        elif outcome == "parse_error":
            detail += "  LLM=err"
        if llm_flags:
            detail += f"  flags={llm_flags}"
        if note:
            detail += f"  ({note})"

        if wer is not None and wer > 0.5 or (llm_score is not None and llm_score < 0.5):
            severity = "critical"
        elif wer is not None and wer > 0.2 or (llm_score is not None and llm_score < 0.7):
            severity = "major"
        else:
            severity = row["severity"] if clean else "minor"

        if clean:
            new_status = "dismissed"
            stats["resolved"] += 1
            print(f"    ✅ Clean — auto-dismissed")
        else:
            new_status = row["status"]
            stats["still_flagged"] += 1
            print(f"    ❌ Still flagged ({severity}): {llm_flags}")

        update_conn.execute(
            """
            UPDATE faults
               SET llm_score = ?, llm_flags = ?, detail = ?,
                   severity = ?, status = ?, detected_at = ?
             WHERE id = ?
            """,
            (
                llm_score,
                json.dumps(llm_flags) if llm_flags else None,
                detail,
                severity,
                new_status,
                datetime.now(timezone.utc).isoformat(),
                row["id"],
            ),
        )
        update_conn.commit()

    update_conn.close()
    return stats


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
               reviewed_at = datetime('now'),
               remediation_count = remediation_count + 1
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


def auto_review_llm(
    db_path: str,
    policy_path: str,
    min_severity: Optional[str] = None,
    dry_run: bool = False,
    max_remediations: int = 4,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Automatically review pending faults using GPT-4o and a committed policy file.

    - Faults with remediation_count >= max_remediations are flagged STUCK and
      skipped (never auto-verified — they need human attention).
    - Falls back to 'skip' on any API error so nothing is wrongly dismissed.
    - Prints a full audit log of dismissed faults before committing.
    - If dry_run=True, prints all decisions but makes no DB changes.

    Returns counts: {"verified", "dismissed", "skipped", "stuck", "errors"}.
    """
    import os as _os
    import re as _re

    if not _os.path.exists(policy_path):
        raise FileNotFoundError(f"Policy file not found: {policy_path}")
    with open(policy_path) as _f:
        policy = _f.read().strip()

    _rank = {"critical": 3, "major": 2, "minor": 1}
    rows = query_faults(db_path, ["pending"])
    if min_severity:
        min_rank = _rank.get(min_severity, 1)
        rows = [r for r in rows if _rank.get(r["severity"], 1) >= min_rank]

    if not rows:
        print("✅ No pending faults to auto-review.")
        return {"verified": 0, "dismissed": 0, "skipped": 0, "stuck": 0, "errors": 0}

    _api_key = api_key or _os.environ.get("OPENAI_API_KEY", "")
    if not _api_key:
        raise RuntimeError("OPENAI_API_KEY not set")
    from openai import OpenAI as _OpenAI
    _client = _OpenAI(api_key=_api_key)

    total = len(rows)
    stats: Dict[str, int] = {
        "verified": 0, "dismissed": 0, "skipped": 0, "stuck": 0, "errors": 0}
    dismissed_log: List[Dict] = []
    stuck_log: List[Dict] = []

    print(f"\n🤖 Auto-reviewing {total} pending fault(s)"
          f"{' [DRY RUN]' if dry_run else ''}...\n")

    for i, row in enumerate(rows, 1):
        ref = row["verse_ref"]
        row_dict = dict(row)
        remediations = row_dict.get("remediation_count", 0) or 0

        if remediations >= max_remediations:
            print(
                f"  ⚠️  STUCK  [{i}/{total}] {ref}  ({remediations}x remediated — needs human review)")
            stuck_log.append(
                {"ref": ref, "remediations": remediations, "detail": row["detail"]})
            stats["stuck"] += 1
            continue

        flags = []
        if row["llm_flags"]:
            try:
                flags = json.loads(row["llm_flags"])
            except Exception:
                flags = [row["llm_flags"]]

        fault_summary = (
            f"verse_ref: {ref}\n"
            f"severity: {row['severity']}\n"
            f"wer: {row['wer']}\n"
            f"llm_score: {row['llm_score']}\n"
            f"flags: {flags}\n"
            f"remediation_count: {remediations}\n"
            f"detail: {row['detail']}"
        )

        decision = "skip"
        reason = "API error — fell back to skip"
        try:
            response = _client.chat.completions.create(
                model="gpt-4o",
                temperature=0,
                messages=[
                    {"role": "system", "content": policy},
                    {"role": "user", "content": fault_summary},
                ],
            )
            reply = response.choices[0].message.content.strip()
            m = _re.search(r'\{.*\}', reply, _re.DOTALL)
            if m:
                parsed = json.loads(m.group())
                raw_decision = parsed.get("decision", "skip").lower()
                reason = parsed.get("reason", "")
                decision = raw_decision if raw_decision in (
                    "verify", "dismiss", "skip") else "skip"
                if raw_decision not in ("verify", "dismiss", "skip"):
                    reason = f"unexpected value '{raw_decision}' — fell back to skip"
                    stats["errors"] += 1
            else:
                reason = "parse failure — no JSON in response — fell back to skip"
                stats["errors"] += 1
        except Exception as _e:
            stats["errors"] += 1
            reason = f"API error: {_e}"

        icon = {"verify": "✅", "dismiss": "🚫",
                "skip": "⏭️ "}.get(decision, "⏭️ ")
        print(f"  {icon} [{i}/{total}] {ref}  → {decision}  ({reason})")

        if decision == "verify":
            stats["verified"] += 1
        elif decision == "dismiss":
            stats["dismissed"] += 1
            dismissed_log.append(
                {"ref": ref, "reason": reason, "detail": row["detail"] or ""})
        else:
            stats["skipped"] += 1

        if not dry_run:
            if decision == "verify":
                mark_status(db_path, row["book"], row["chapter"],
                            row["verse_ref"], row["source"], "verified",
                            note=f"auto-verified: {reason}")
            elif decision == "dismiss":
                mark_status(db_path, row["book"], row["chapter"],
                            row["verse_ref"], row["source"], "dismissed",
                            note=f"auto-dismissed: {reason}")

    print(f"\n{'═' * 60}")
    print(
        f"📊 Auto-review complete{' [DRY RUN — no changes committed]' if dry_run else ''}:")
    print(f"   ✅ Verified  : {stats['verified']}")
    print(f"   🚫 Dismissed : {stats['dismissed']}")
    print(f"   ⏭️  Skipped   : {stats['skipped']}")
    if stats["stuck"]:
        print(
            f"   ⚠️  Stuck     : {stats['stuck']}  (≥{max_remediations} remediations — needs human review)")
    if stats["errors"]:
        print(f"   ❌ Errors    : {stats['errors']}  (fell back to skip)")

    if dismissed_log:
        print(f"\n📋 Dismissed fault audit ({len(dismissed_log)}):")
        for d in dismissed_log:
            print(f"   {d['ref']}: {d['reason']}")
            if d["detail"]:
                detail_short = d["detail"][:120] + \
                    ("..." if len(d["detail"]) > 120 else "")
                print(f"      └─ {detail_short}")

    if stuck_log:
        print(
            f"\n🚨 Stuck chapters — manual review required ({len(stuck_log)}):")
        for s in stuck_log:
            print(f"   {s['ref']}  ({s['remediations']}x remediated)")
            if s["detail"]:
                detail_short = s["detail"][:120] + \
                    ("..." if len(s["detail"]) > 120 else "")
                print(f"      └─ {detail_short}")

    if stats["verified"] and not dry_run:
        print(f"\n▶  Run remediation:  modal run modal/modal_remediate.py")

    return stats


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

    _rs = _sub.add_parser("rerun-skips",
                          help="Re-run LLM judge for all LLM_SKIP faults")
    _rs.add_argument("db", nargs="?", default="faults.db")
    _rs.add_argument("--llm-judge", default="gpt4o",
                     choices=["gemini", "gpt4o"],
                     help="LLM judge backend to use (default: gpt4o)")

    _ar = _sub.add_parser("auto-review",
                          help="Automatically review pending faults using GPT-4o + policy file")
    _ar.add_argument("db", nargs="?", default="faults.db")
    _ar.add_argument("--policy", default=None,
                     help="Path to review policy file (default: scripts/review_policy.txt)")
    _ar.add_argument("--min-severity", default=None,
                     choices=["minor", "major", "critical"])
    _ar.add_argument("--dry-run", action="store_true",
                     help="Print decisions without committing to DB")
    _ar.add_argument("--max-remediations", type=int, default=4,
                     help="Flag chapters remediated this many times as STUCK (default: 4)")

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
    elif _args.cmd == "rerun-skips":
        import os as _os
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass
        _root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
        _sys.path.insert(0, _root)
        if _args.llm_judge == "gemini":
            from src.llm_judge.gemini import GeminiFlashJudgeBackend
            _judge = GeminiFlashJudgeBackend()
        else:
            from src.llm_judge.gpt4o import GPT4oJudgeBackend
            _judge = GPT4oJudgeBackend()
        _stats = rerun_llm_skips(_args.db, _judge)
        print(f"\n📊 Rerun summary:")
        print(f"   Retried      : {_stats['retried']}")
        print(f"   Resolved     : {_stats['resolved']}  (auto-dismissed)")
        print(f"   Still flagged: {_stats['still_flagged']}")
        print(
            f"   No text      : {_stats['no_text']}  (missing transcript, need re-validation)")
    elif _args.cmd == "auto-review":
        import os as _os
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass
        _root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
        _sys.path.insert(0, _root)
        _default_policy = _os.path.join(
            _os.path.dirname(_os.path.abspath(__file__)), "review_policy.txt")
        _policy = _args.policy or _default_policy
        auto_review_llm(
            _args.db,
            policy_path=_policy,
            min_severity=_args.min_severity,
            dry_run=_args.dry_run,
            max_remediations=_args.max_remediations,
        )
    else:
        _parser.print_help()
        _sys.exit(1)
