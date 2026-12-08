"""
Import audio_timestamps.db from the Modal volume into Cloudflare D1 via REST API.

Reads verse_timestamps and word_timestamps from the bible-data volume and
batch-inserts them into D1. Runs entirely in the cloud — no wrangler needed.

Usage:
    modal run modal/modal_import_d1.py
    modal run modal/modal_import_d1.py --batch-size 500   # rows per API call
    modal run modal/modal_import_d1.py --dry-run

Setup (first time):
    modal secret create d1-credentials \\
        CLOUDFLARE_API_TOKEN=<token-with-d1-edit-permissions> \\
        CLOUDFLARE_ACCOUNT_ID=<your-account-id> \\
        D1_DATABASE_ID=<your-d1-database-id>
"""

import modal
import sys

data_volume = modal.Volume.from_name("bible-data", create_if_missing=False)
VOLUME_DATA_PATH = "/vol/data"

app = modal.App("bible-audio-import-d1")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install("requests")
    .add_local_file("modal/d1_utils.py", remote_path="/app/d1_utils.py")
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS verse_timestamps (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    version   TEXT    NOT NULL,
    voice     TEXT    NOT NULL,
    verse_ref TEXT    NOT NULL,
    start_ms  INTEGER NOT NULL,
    end_ms    INTEGER NOT NULL,
    file_path TEXT,
    UNIQUE (version, voice, verse_ref)
);
CREATE TABLE IF NOT EXISTS word_timestamps (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    version    TEXT    NOT NULL,
    voice      TEXT    NOT NULL,
    verse_ref  TEXT    NOT NULL,
    word       TEXT    NOT NULL,
    start_ms   INTEGER NOT NULL,
    end_ms     INTEGER NOT NULL,
    word_index INTEGER,
    UNIQUE (version, voice, verse_ref, word_index)
);
CREATE INDEX IF NOT EXISTS idx_verse_version ON verse_timestamps (version, voice, verse_ref);
CREATE INDEX IF NOT EXISTS idx_word_version  ON word_timestamps  (version, voice, verse_ref);
"""

RESET_SQL = """
DROP TABLE IF EXISTS word_timestamps;
DROP TABLE IF EXISTS verse_timestamps;
"""


@app.function(
    image=image,
    volumes={VOLUME_DATA_PATH: data_volume},
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=3600,
)
def import_table(table: str, columns: list, batch_size: int, dry_run: bool, db_path: str, version: str, voice_alias: str) -> dict:
    import sqlite3
    import requests
    import sys as _sys

    _sys.path.insert(0, "/app")
    from d1_utils import build_insert, d1_config, execute

    url, headers = d1_config()

    conn = sqlite3.connect(db_path)
    rows = conn.execute(f"SELECT {', '.join(columns)} FROM {table}").fetchall()
    conn.close()
    total = len(rows)
    print(f"  {table}: {total:,} rows, batch_size={batch_size}")

    all_columns = ["version", "voice"] + columns
    session = requests.Session()
    batches_ok = 0
    i = 0
    while i < total:
        batch = [(version, voice_alias) +
                 row for row in rows[i:i + batch_size]]
        sql, params = build_insert(table, all_columns, batch)
        ok = execute(session, url, headers, sql, dry_run, params)
        if not ok:
            return {"table": table, "inserted": i, "total": total, "ok": False}
        i += len(batch)
        batches_ok += 1
        pct = int(i / total * 100)
        if batches_ok % 50 == 0 or i >= total:
            print(f"    {i:,}/{total:,} rows ({pct}%)")

    return {"table": table, "inserted": total, "total": total, "ok": True}


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=120,
)
def create_schema(dry_run: bool, reset: bool = False, clear: tuple[str, str] | None = None):
    import requests
    import sys as _sys

    _sys.path.insert(0, "/app")
    from d1_utils import d1_config, execute

    url, headers = d1_config()
    session = requests.Session()
    if reset:
        for stmt in [s.strip() for s in RESET_SQL.split(";") if s.strip()]:
            ok = execute(session, url, headers, stmt, dry_run)
            if not ok:
                raise RuntimeError(f"Reset failed: {stmt[:80]}")
        print("  🗑️  Tables dropped")
    for stmt in [s.strip() for s in SCHEMA_SQL.split(";") if s.strip()]:
        ok = execute(session, url, headers, stmt, dry_run)
        if not ok:
            raise RuntimeError(f"Schema creation failed: {stmt[:80]}")
    print("  ✅ Schema ready")
    if clear:
        version, voice = clear
        for table in ["word_timestamps", "verse_timestamps"]:
            if not execute(session, url, headers,
                           f"DELETE FROM {table} WHERE version = ? AND voice = ?",
                           dry_run, [version, voice]):
                raise RuntimeError(f"Clear failed for {table}")
        print(f"  🗑️  Cleared existing '{version}/{voice}' rows")


@app.local_entrypoint()
def main(batch_size: int = 500, dry_run: bool = False, reset: bool = False, version: str = "web", voice_alias: str = "marcus", clear_version: bool = False):
    db_path = f"{VOLUME_DATA_PATH}/{version}/{voice_alias}/audio_timestamps.db"
    print(f"\n📥 Importing audio_timestamps.db → D1")
    print(
        f"   batch_size={batch_size}  dry_run={dry_run}  reset={reset}  version={version}  voice={voice_alias}  clear_version={clear_version}\n")
    if reset:
        print("⚠️  --reset will DROP and recreate both tables before importing.")
    if clear_version:
        print(f"⚠️  --clear-version will DELETE all existing '{version}/{voice_alias}' timestamp rows before importing.")

    print("📐 Creating schema...")
    create_schema.remote(dry_run=dry_run, reset=reset,
                         clear=(version, voice_alias) if clear_version else None)

    tables = [
        ("verse_timestamps", ["verse_ref", "start_ms", "end_ms", "file_path"]),
        ("word_timestamps",  ["verse_ref", "word",
         "start_ms", "end_ms", "word_index"]),
    ]

    print("\n🔄 Importing tables (parallel)...")
    results = list(import_table.starmap(
        [(t, cols, batch_size, dry_run, db_path, version, voice_alias)
         for t, cols in tables]
    ))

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
