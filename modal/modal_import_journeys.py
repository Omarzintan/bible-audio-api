"""
Import journeys.db from the Modal volume into Cloudflare D1 via REST API.

Download journeys.db from PythonAnywhere, upload to the Modal volume, then run:

    modal volume put bible-data journeys.db /journeys/journeys.db
    modal run modal/modal_import_journeys.py

Options:
    modal run modal/modal_import_journeys.py --dry-run
    modal run modal/modal_import_journeys.py --reset
    modal run modal/modal_import_journeys.py --batch-size 200

Requires the same d1-credentials Modal secret as modal_import_d1.py.
"""

import modal
import os
import sys

data_volume = modal.Volume.from_name("bible-data", create_if_missing=False)
VOLUME_DATA_PATH = "/vol/data"
JOURNEYS_DB_PATH = "/vol/data/journeys/journeys.db"

app = modal.App("bible-audio-import-journeys")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install("requests")
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS journeys (
    id                   TEXT    PRIMARY KEY,
    title                TEXT    NOT NULL,
    description          TEXT,
    icon                 TEXT,
    total_days           INTEGER,
    total_chapters       INTEGER,
    total_listening_time TEXT
);
CREATE TABLE IF NOT EXISTS journey_days (
    journey_id  TEXT    NOT NULL,
    day         INTEGER NOT NULL,
    session     TEXT    NOT NULL CHECK(session IN ('day', 'night')),
    book        TEXT    NOT NULL,
    chapter     INTEGER NOT NULL,
    duration_s  REAL    NOT NULL,
    sort_order  INTEGER NOT NULL,
    PRIMARY KEY (journey_id, day, session, sort_order),
    FOREIGN KEY (journey_id) REFERENCES journeys(id)
);
CREATE INDEX IF NOT EXISTS idx_journey_days ON journey_days (journey_id, day, session);
"""

RESET_SQL = """
DROP TABLE IF EXISTS journey_days;
DROP TABLE IF EXISTS journeys;
"""

CLEAR_JOURNEY_DAYS_SQL = "DELETE FROM journey_days WHERE journey_id IN (SELECT id FROM journeys);"


def _d1_url(account_id: str, db_id: str) -> str:
    return f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{db_id}/query"


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _execute(session, url: str, headers: dict, sql: str, dry_run: bool) -> bool:
    import time
    if dry_run:
        print(f"  [DRY RUN] {sql[:120]}...")
        return True
    for attempt in range(3):
        resp = session.post(url, headers=headers, json={"sql": sql})
        if resp.status_code == 429:
            wait = 10 * (attempt + 1)
            print(f"  ⏳ Rate limited — waiting {wait}s...")
            time.sleep(wait)
            continue
        if not resp.ok:
            print(f"  ❌ HTTP {resp.status_code}: {resp.text[:300]}")
            return False
        data = resp.json()
        if not data.get("success"):
            print(f"  ❌ D1 error: {data.get('errors')}")
            return False
        return True
    return False


def _build_insert(table: str, columns: list, rows: list) -> str:
    col_str = ", ".join(columns)
    values = []
    for row in rows:
        escaped = []
        for v in row:
            if v is None:
                escaped.append("NULL")
            elif isinstance(v, str):
                escaped.append("'" + v.replace("'", "''") + "'")
            else:
                escaped.append(str(v))
        values.append(f"({', '.join(escaped)})")
    return f"INSERT OR REPLACE INTO {table} ({col_str}) VALUES {', '.join(values)};"


@app.function(
    image=image,
    volumes={VOLUME_DATA_PATH: data_volume},
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=600,
)
def import_table(table: str, columns: list, batch_size: int, dry_run: bool) -> dict:
    import sqlite3
    import requests

    token = os.environ["CLOUDFLARE_API_TOKEN"]
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    db_id = os.environ["D1_DATABASE_ID"]
    url = _d1_url(account_id, db_id)
    headers = _headers(token)

    import pathlib
    if not pathlib.Path(JOURNEYS_DB_PATH).exists():
        raise FileNotFoundError(
            f"journeys.db not found at {JOURNEYS_DB_PATH}. "
            "Run: modal volume put bible-data journeys.db /journeys/journeys.db"
        )
    conn = sqlite3.connect(JOURNEYS_DB_PATH)
    rows = conn.execute(f"SELECT {', '.join(columns)} FROM {table}").fetchall()
    conn.close()
    total = len(rows)
    print(f"  {table}: {total:,} rows, batch_size={batch_size}")

    session = requests.Session()
    i = 0
    batches_ok = 0
    while i < total:
        batch = rows[i:i + batch_size]
        sql = _build_insert(table, columns, batch)
        ok = _execute(session, url, headers, sql, dry_run)
        if not ok:
            return {"table": table, "inserted": i, "total": total, "ok": False}
        i += len(batch)
        batches_ok += 1
        pct = int(i / total * 100)
        if batches_ok % 10 == 0 or i >= total:
            print(f"    {i:,}/{total:,} rows ({pct}%)")

    return {"table": table, "inserted": total, "total": total, "ok": True}


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=120,
)
def create_schema(dry_run: bool, reset: bool = False):
    import requests
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    db_id = os.environ["D1_DATABASE_ID"]
    url = _d1_url(account_id, db_id)
    headers = _headers(token)
    session = requests.Session()
    if reset:
        for stmt in [s.strip() for s in RESET_SQL.split(";") if s.strip()]:
            ok = _execute(session, url, headers, stmt, dry_run)
            if not ok:
                raise RuntimeError(f"Reset failed: {stmt[:80]}")
        print("  🗑️  Tables dropped")
    for stmt in [s.strip() for s in SCHEMA_SQL.split(";") if s.strip()]:
        ok = _execute(session, url, headers, stmt, dry_run)
        if not ok:
            raise RuntimeError(f"Schema creation failed: {stmt[:80]}")
    if not reset:
        ok = _execute(session, url, headers, CLEAR_JOURNEY_DAYS_SQL, dry_run)
        if not ok:
            raise RuntimeError("Failed to clear journey_days before re-import")
        print("  🗑️  journey_days cleared for re-import")
    print("  ✅ Schema ready")


@app.local_entrypoint()
def main(batch_size: int = 200, dry_run: bool = False, reset: bool = False):
    print(f"\n📥 Importing journeys.db → D1")
    print(f"   batch_size={batch_size}  dry_run={dry_run}  reset={reset}\n")
    if reset:
        print("⚠️  --reset will DROP and recreate journey tables before importing.")

    print("📐 Creating schema...")
    create_schema.remote(dry_run=dry_run, reset=reset)

    tables = [
        ("journeys",     ["id", "title", "description", "icon",
                          "total_days", "total_chapters", "total_listening_time"]),
        ("journey_days", ["journey_id", "day", "session", "book",
                          "chapter", "duration_s", "sort_order"]),
    ]

    print("\n🔄 Importing tables (sequential — journeys before journey_days)...")
    results = []
    for t, cols in tables:
        results.append(import_table.remote(t, cols, batch_size, dry_run))

    print(f"\n{'=' * 50}")
    all_ok = True
    for r in results:
        status = "✅" if r["ok"] else "❌"
        print(f"{status} {r['table']}: {r['inserted']:,}/{r['total']:,} rows")
        if not r["ok"]:
            all_ok = False
    print(f"{'=' * 50}\n")

    if not all_ok:
        sys.exit(1)
    print("🎉 Done.")
