"""
Import bible text (verses, segments, footnotes) from bible.db into Cloudflare D1.

Reads from a bible.db file (with segments) on the Modal bible-data volume and
batch-inserts into D1. Runs entirely in the cloud — no wrangler needed.

Expected volume path: /{version}/bible_text.db

Upload a segment DB before running:
    modal volume put bible-data /local/path/kjv.db kjv/bible_text.db
    modal volume put bible-data /local/path/web.db web/bible_text.db

Usage:
    modal run modal/modal_import_text_d1.py --version kjv
    modal run modal/modal_import_text_d1.py --version web
    modal run modal/modal_import_text_d1.py --version kjv --dry-run
    modal run modal/modal_import_text_d1.py --version kjv --reset   # drops ALL versions' text tables
    modal run modal/modal_import_text_d1.py --version kjv --db-name bible.db --clear-version
        # read /kjv/bible.db instead, and delete only existing kjv rows first

Setup (first time — same secret as modal_import_d1.py):
    modal secret create d1-credentials \\
        CLOUDFLARE_API_TOKEN=<token-with-d1-edit-permissions> \\
        CLOUDFLARE_ACCOUNT_ID=<your-account-id> \\
        D1_DATABASE_ID=<your-d1-database-id>
"""

import modal
import os
import sys

data_volume = modal.Volume.from_name("bible-data", create_if_missing=False)
VOLUME_DATA_PATH = "/vol/data"

app = modal.App("bible-text-import-d1")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install("requests")
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS books (
    version  TEXT NOT NULL,
    book_id  TEXT NOT NULL,
    num      INTEGER,
    title    TEXT,
    PRIMARY KEY (version, book_id)
);
CREATE TABLE IF NOT EXISTS verses (
    version     TEXT    NOT NULL,
    book_id     TEXT    NOT NULL,
    chapter_num INTEGER NOT NULL,
    verse_num   INTEGER NOT NULL,
    text        TEXT    NOT NULL,
    PRIMARY KEY (version, book_id, chapter_num, verse_num)
);
CREATE TABLE IF NOT EXISTS verse_segments (
    version       TEXT    NOT NULL,
    book_id       TEXT    NOT NULL,
    chapter_num   INTEGER NOT NULL,
    verse_num     INTEGER NOT NULL,
    segment_order INTEGER NOT NULL,
    text          TEXT    NOT NULL,
    attributes    TEXT,
    PRIMARY KEY (version, book_id, chapter_num, verse_num, segment_order)
);
CREATE TABLE IF NOT EXISTS verse_footnotes (
    version     TEXT NOT NULL,
    book_id     TEXT NOT NULL,
    chapter_num INTEGER NOT NULL,
    verse_num   INTEGER NOT NULL,
    footnote_id TEXT NOT NULL,
    marker      TEXT,
    content     TEXT,
    PRIMARY KEY (version, book_id, chapter_num, verse_num, footnote_id)
);
CREATE INDEX IF NOT EXISTS idx_verses_lookup
    ON verses (version, book_id, chapter_num);
CREATE INDEX IF NOT EXISTS idx_segments_lookup
    ON verse_segments (version, book_id, chapter_num, verse_num);
CREATE INDEX IF NOT EXISTS idx_footnotes_lookup
    ON verse_footnotes (version, book_id, chapter_num, verse_num);
"""

RESET_SQL = """
DROP TABLE IF EXISTS verse_footnotes;
DROP TABLE IF EXISTS verse_segments;
DROP TABLE IF EXISTS verses;
DROP TABLE IF EXISTS books;
"""


def _d1_url(account_id: str, db_id: str) -> str:
    return f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{db_id}/query"


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _execute(session, url: str, headers: dict, sql: str, dry_run: bool) -> bool:
    import time
    if dry_run:
        print(f"  [DRY RUN] {sql[:120]}...")
        return True
    import requests
    for attempt in range(5):
        try:
            resp = session.post(url, headers=headers, json={"sql": sql}, timeout=60)
        except requests.exceptions.RequestException as e:
            wait = 5 * (attempt + 1)
            print(f"  Connection error ({type(e).__name__}) — retrying in {wait}s...")
            time.sleep(wait)
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = 10 * (attempt + 1)
            print(f"  HTTP {resp.status_code} — waiting {wait}s...")
            time.sleep(wait)
            continue
        if not resp.ok:
            print(f"  HTTP {resp.status_code}: {resp.text[:300]}")
            return False
        data = resp.json()
        if not data.get("success"):
            print(f"  D1 error: {data.get('errors')}")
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
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=120,
)
def create_schema(dry_run: bool, reset: bool = False, clear_version: str = None):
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
        print("  Tables dropped")
    for stmt in [s.strip() for s in SCHEMA_SQL.split(";") if s.strip()]:
        ok = _execute(session, url, headers, stmt, dry_run)
        if not ok:
            raise RuntimeError(f"Schema creation failed: {stmt[:80]}")
    print("  Schema ready")
    if clear_version:
        safe = clear_version.replace("'", "''")
        for table in ["verse_footnotes", "verse_segments", "verses", "books"]:
            if not _execute(session, url, headers, f"DELETE FROM {table} WHERE version = '{safe}'", dry_run):
                raise RuntimeError(f"Clear failed for {table}")
        print(f"  Cleared existing '{clear_version}' rows")


@app.function(
    image=image,
    volumes={VOLUME_DATA_PATH: data_volume},
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=3600,
)
def import_books(db_path: str, version: str, batch_size: int, dry_run: bool) -> dict:
    import sqlite3, requests
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    db_id = os.environ["D1_DATABASE_ID"]
    url = _d1_url(account_id, db_id)
    headers = _headers(token)

    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT id, num, title FROM books ORDER BY num").fetchall()
    conn.close()

    total = len(rows)
    print(f"  books: {total:,} rows")
    session = requests.Session()
    columns = ["version", "book_id", "num", "title"]
    i = 0
    while i < total:
        batch = [(version, row[0], row[1], row[2]) for row in rows[i:i + batch_size]]
        sql = _build_insert("books", columns, batch)
        ok = _execute(session, url, headers, sql, dry_run)
        if not ok:
            return {"table": "books", "inserted": i, "total": total, "ok": False}
        i += len(batch)
    return {"table": "books", "inserted": total, "total": total, "ok": True}


@app.function(
    image=image,
    volumes={VOLUME_DATA_PATH: data_volume},
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=3600,
)
def import_verses(db_path: str, version: str, batch_size: int, dry_run: bool) -> dict:
    import sqlite3, requests
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    db_id = os.environ["D1_DATABASE_ID"]
    url = _d1_url(account_id, db_id)
    headers = _headers(token)

    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT book_id, chapter_num, verse_num, text FROM verses ORDER BY book_id, chapter_num, verse_num"
    ).fetchall()
    conn.close()

    total = len(rows)
    print(f"  verses: {total:,} rows")
    session = requests.Session()
    columns = ["version", "book_id", "chapter_num", "verse_num", "text"]
    i = 0
    while i < total:
        batch = [(version,) + row for row in rows[i:i + batch_size]]
        sql = _build_insert("verses", columns, batch)
        ok = _execute(session, url, headers, sql, dry_run)
        if not ok:
            return {"table": "verses", "inserted": i, "total": total, "ok": False}
        i += len(batch)
        if i % (batch_size * 50) == 0 or i >= total:
            print(f"    {i:,}/{total:,} rows ({int(i/total*100)}%)")
    return {"table": "verses", "inserted": total, "total": total, "ok": True}


@app.function(
    image=image,
    volumes={VOLUME_DATA_PATH: data_volume},
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=3600,
)
def import_segments(db_path: str, version: str, batch_size: int, dry_run: bool) -> dict:
    import sqlite3, requests
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    db_id = os.environ["D1_DATABASE_ID"]
    url = _d1_url(account_id, db_id)
    headers = _headers(token)

    conn = sqlite3.connect(db_path)
    # Join with verses to get natural key (book_id, chapter_num, verse_num)
    rows = conn.execute(
        """SELECT v.book_id, v.chapter_num, v.verse_num, vs.segment_order, vs.text, vs.attributes
           FROM verse_segments vs
           JOIN verses v ON v.id = vs.verse_id
           ORDER BY v.book_id, v.chapter_num, v.verse_num, vs.segment_order"""
    ).fetchall()
    conn.close()

    total = len(rows)
    print(f"  verse_segments: {total:,} rows")
    session = requests.Session()
    columns = ["version", "book_id", "chapter_num", "verse_num", "segment_order", "text", "attributes"]
    i = 0
    while i < total:
        batch = [(version,) + row for row in rows[i:i + batch_size]]
        sql = _build_insert("verse_segments", columns, batch)
        ok = _execute(session, url, headers, sql, dry_run)
        if not ok:
            return {"table": "verse_segments", "inserted": i, "total": total, "ok": False}
        i += len(batch)
        if i % (batch_size * 50) == 0 or i >= total:
            print(f"    {i:,}/{total:,} rows ({int(i/total*100)}%)")
    return {"table": "verse_segments", "inserted": total, "total": total, "ok": True}


@app.function(
    image=image,
    volumes={VOLUME_DATA_PATH: data_volume},
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=3600,
)
def import_footnotes(db_path: str, version: str, batch_size: int, dry_run: bool) -> dict:
    import sqlite3, requests
    token = os.environ["CLOUDFLARE_API_TOKEN"]
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    db_id = os.environ["D1_DATABASE_ID"]
    url = _d1_url(account_id, db_id)
    headers = _headers(token)

    conn = sqlite3.connect(db_path)
    # Check if footnotes table exists
    has_footnotes = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='verse_footnotes'"
    ).fetchone()
    if not has_footnotes:
        conn.close()
        print("  verse_footnotes: not present in this DB, skipping")
        return {"table": "verse_footnotes", "inserted": 0, "total": 0, "ok": True}

    rows = conn.execute(
        """SELECT v.book_id, v.chapter_num, v.verse_num, vf.footnote_id, vf.marker, vf.content
           FROM verse_footnotes vf
           JOIN verses v ON v.id = vf.verse_id
           ORDER BY v.book_id, v.chapter_num, v.verse_num, vf.footnote_id"""
    ).fetchall()
    conn.close()

    total = len(rows)
    print(f"  verse_footnotes: {total:,} rows")
    if total == 0:
        return {"table": "verse_footnotes", "inserted": 0, "total": 0, "ok": True}

    session = requests.Session()
    columns = ["version", "book_id", "chapter_num", "verse_num", "footnote_id", "marker", "content"]
    i = 0
    while i < total:
        batch = [(version,) + row for row in rows[i:i + batch_size]]
        sql = _build_insert("verse_footnotes", columns, batch)
        ok = _execute(session, url, headers, sql, dry_run)
        if not ok:
            return {"table": "verse_footnotes", "inserted": i, "total": total, "ok": False}
        i += len(batch)
        if i % (batch_size * 50) == 0 or i >= total:
            print(f"    {i:,}/{total:,} rows ({int(i/total*100)}%)")
    return {"table": "verse_footnotes", "inserted": total, "total": total, "ok": True}


@app.local_entrypoint()
def main(version: str = "kjv", batch_size: int = 500, dry_run: bool = False, reset: bool = False,
         db_name: str = "bible_text.db", clear_version: bool = False):
    db_path = f"{VOLUME_DATA_PATH}/{version}/{db_name}"
    print(f"\nImporting bible text -> D1")
    print(f"   version={version}  batch_size={batch_size}  dry_run={dry_run}  reset={reset}  clear_version={clear_version}")
    print(f"   source: {db_path}\n")

    if reset:
        print("--reset will DROP and recreate all text tables (all versions) before importing.")
    if clear_version:
        print(f"--clear-version will DELETE existing '{version}' text rows before importing.")

    print("Creating schema...")
    create_schema.remote(dry_run=dry_run, reset=reset, clear_version=version if clear_version else None)

    print("\nImporting tables...")
    results = [
        import_books.remote(db_path, version, batch_size, dry_run),
        import_verses.remote(db_path, version, batch_size, dry_run),
        import_segments.remote(db_path, version, batch_size, dry_run),
        import_footnotes.remote(db_path, version, batch_size, dry_run),
    ]

    print(f"\n{'=' * 50}")
    all_ok = True
    for r in results:
        status = "OK" if r["ok"] else "FAIL"
        print(f"[{status}] {r['table']}: {r['inserted']:,}/{r['total']:,} rows")
        if not r["ok"]:
            all_ok = False
    print(f"{'=' * 50}\n")

    if not all_ok:
        sys.exit(1)
    print("Done.")
