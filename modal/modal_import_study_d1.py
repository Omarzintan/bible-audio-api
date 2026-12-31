"""
Import BSB study data (section headings, cross-references, morph codes,
Strong's lexicon, and word-span interlinear tokens) from study_bsb.db into Cloudflare D1.

Expected volume path: /{version}/study_{version}.db

Upload the built SQLite DB first:
    conda run -n bible-audio-api modal volume put bible-data /tmp/study_bsb.db bsb/study_bsb.db

Usage:
    conda run -n bible-audio-api modal run modal/modal_import_study_d1.py --version bsb --clear-version
    conda run -n bible-audio-api modal run modal/modal_import_study_d1.py --version bsb --dry-run
    conda run -n bible-audio-api modal run modal/modal_import_study_d1.py --version bsb --reset
"""

import sys
import modal

data_volume = modal.Volume.from_name("bible-data", create_if_missing=False)
VOLUME_DATA_PATH = "/vol/data"

app = modal.App("bible-study-import-d1")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install("requests")
    .add_local_file("modal/d1_utils.py", remote_path="/app/d1_utils.py")
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS study_headings (
    version       TEXT    NOT NULL,
    book_id       TEXT    NOT NULL,
    chapter_num   INTEGER NOT NULL,
    verse_num     INTEGER NOT NULL,
    heading_order INTEGER NOT NULL,
    heading_type  TEXT    NOT NULL,
    text          TEXT    NOT NULL,
    PRIMARY KEY (version, book_id, chapter_num, verse_num, heading_order)
);
CREATE TABLE IF NOT EXISTS study_cross_references (
    version            TEXT    NOT NULL,
    book_id            TEXT    NOT NULL,
    chapter_num        INTEGER NOT NULL,
    verse_num          INTEGER NOT NULL,
    ref_order          INTEGER NOT NULL,
    display_ref        TEXT    NOT NULL,
    target_book_id     TEXT    NOT NULL,
    target_chapter     INTEGER NOT NULL,
    target_verse_start INTEGER,
    target_verse_end   INTEGER,
    PRIMARY KEY (version, book_id, chapter_num, verse_num, ref_order)
);
CREATE TABLE IF NOT EXISTS study_morph_codes (
    id          INTEGER PRIMARY KEY,
    code        TEXT    NOT NULL UNIQUE,
    description TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS study_strongs_lexicon (
    code          TEXT PRIMARY KEY,
    language      TEXT NOT NULL,
    lemma         TEXT NOT NULL,
    translit      TEXT NOT NULL,
    pronunciation TEXT NOT NULL,
    short_def     TEXT NOT NULL,
    derivation    TEXT NOT NULL,
    kjv_usage     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS study_interlinear_tokens (
    version        TEXT    NOT NULL,
    book_id        TEXT    NOT NULL,
    chapter_num    INTEGER NOT NULL,
    verse_num      INTEGER NOT NULL,
    token_order    INTEGER NOT NULL,
    start_word_idx INTEGER,
    end_word_idx   INTEGER,
    bsb_text       TEXT    NOT NULL,
    orig_word      TEXT    NOT NULL,
    translit       TEXT    NOT NULL,
    strongs_code   TEXT,
    morph_id       INTEGER,
    PRIMARY KEY (version, book_id, chapter_num, verse_num, token_order)
);
CREATE INDEX IF NOT EXISTS idx_study_headings_chapter
    ON study_headings (version, book_id, chapter_num);
CREATE INDEX IF NOT EXISTS idx_study_xrefs_chapter
    ON study_cross_references (version, book_id, chapter_num);
CREATE INDEX IF NOT EXISTS idx_study_interlinear_chapter
    ON study_interlinear_tokens (version, book_id, chapter_num, verse_num);
CREATE INDEX IF NOT EXISTS idx_study_interlinear_strongs
    ON study_interlinear_tokens (version, strongs_code);
"""

RESET_SQL = """
DROP TABLE IF EXISTS study_interlinear_tokens;
DROP TABLE IF EXISTS study_strongs_lexicon;
DROP TABLE IF EXISTS study_morph_codes;
DROP TABLE IF EXISTS study_cross_references;
DROP TABLE IF EXISTS study_headings;
"""


@app.function(
    image=image,
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=120,
)
def create_schema(dry_run: bool, reset: bool = False, clear_version: str | None = None):
    import requests
    import sys as _sys

    _sys.path.insert(0, "/app")
    from d1_utils import d1_config, execute

    url, headers = d1_config()
    session = requests.Session()
    if reset:
        for stmt in [s.strip() for s in RESET_SQL.split(";") if s.strip()]:
            if not execute(session, url, headers, stmt, dry_run):
                raise RuntimeError(f"Reset failed: {stmt[:80]}")
        print("  Study tables dropped")

    for stmt in [s.strip() for s in SCHEMA_SQL.split(";") if s.strip()]:
        if not execute(session, url, headers, stmt, dry_run):
            raise RuntimeError(f"Schema creation failed: {stmt[:80]}")
    print("  Study schema ready")

    if clear_version:
        for table in ["study_interlinear_tokens", "study_cross_references", "study_headings"]:
            if not execute(
                session,
                url,
                headers,
                f"DELETE FROM {table} WHERE version = ?",
                dry_run,
                [clear_version],
            ):
                raise RuntimeError(f"Clear failed for {table}")
        print(f"  Cleared existing '{clear_version}' study rows")


@app.function(
    image=image,
    volumes={VOLUME_DATA_PATH: data_volume},
    secrets=[modal.Secret.from_name("d1-credentials")],
    timeout=3600,
)
def import_study_table(
    db_path: str,
    src_table: str,
    dst_table: str,
    select_sql: str,
    columns: list[str],
    version: str | None,
    batch_size: int,
    dry_run: bool,
) -> dict:
    import sqlite3
    import requests
    import sys as _sys

    _sys.path.insert(0, "/app")
    from d1_utils import build_insert, d1_config, execute

    url, headers = d1_config()
    conn = sqlite3.connect(db_path)
    rows = conn.execute(select_sql).fetchall()
    conn.close()

    total = len(rows)
    print(f"  {dst_table}: {total:,} rows (batch_size={batch_size})")

    session = requests.Session()
    i = 0
    report_step = max(batch_size * 50, 10000)
    next_report = report_step
    while i < total:
        chunk = rows[i : i + batch_size]
        batch = [(version,) + r for r in chunk] if version is not None else chunk
        sql, params = build_insert(dst_table, columns, batch)
        if not execute(session, url, headers, sql, dry_run, params):
            return {"table": dst_table, "inserted": i, "total": total, "ok": False}
        i += len(batch)
        if i >= next_report or i >= total:
            print(f"    [{dst_table}] {i:,}/{total:,} ({int(i / max(total, 1) * 100)}%)")
            next_report = i + report_step

    return {"table": dst_table, "inserted": total, "total": total, "ok": True}


@app.local_entrypoint()
def main(
    version: str = "bsb",
    db_name: str | None = None,
    batch_size: int = 500,
    dry_run: bool = False,
    reset: bool = False,
    clear_version: bool = False,
):
    resolved_db = db_name or f"study_{version}.db"
    db_path = f"{VOLUME_DATA_PATH}/{version}/{resolved_db}"

    print(f"\n📚 Importing {db_path} -> D1 (version={version}, dry_run={dry_run}, reset={reset}, clear_version={clear_version})")

    print("📐 Creating study schema...")
    create_schema.remote(dry_run, reset, version if clear_version else None)

    jobs = [
        (
            "section_headings",
            "study_headings",
            "SELECT book_id, chapter_num, verse_num, heading_order, heading_type, text FROM section_headings ORDER BY book_id, chapter_num, verse_num, heading_order",
            ["version", "book_id", "chapter_num", "verse_num", "heading_order", "heading_type", "text"],
            version,
        ),
        (
            "cross_references",
            "study_cross_references",
            "SELECT book_id, chapter_num, verse_num, ref_order, display_ref, target_book_id, target_chapter, target_verse_start, target_verse_end FROM cross_references ORDER BY book_id, chapter_num, verse_num, ref_order",
            ["version", "book_id", "chapter_num", "verse_num", "ref_order", "display_ref", "target_book_id", "target_chapter", "target_verse_start", "target_verse_end"],
            version,
        ),
        (
            "morph_codes",
            "study_morph_codes",
            "SELECT id, code, description FROM morph_codes ORDER BY id",
            ["id", "code", "description"],
            None,
        ),
        (
            "strongs_lexicon",
            "study_strongs_lexicon",
            "SELECT code, language, lemma, translit, pronunciation, short_def, derivation, kjv_usage FROM strongs_lexicon ORDER BY code",
            ["code", "language", "lemma", "translit", "pronunciation", "short_def", "derivation", "kjv_usage"],
            None,
        ),
        (
            "interlinear_tokens",
            "study_interlinear_tokens",
            "SELECT book_id, chapter_num, verse_num, token_order, start_word_idx, end_word_idx, bsb_text, orig_word, translit, strongs_code, morph_id FROM interlinear_tokens ORDER BY book_id, chapter_num, verse_num, token_order",
            ["version", "book_id", "chapter_num", "verse_num", "token_order", "start_word_idx", "end_word_idx", "bsb_text", "orig_word", "translit", "strongs_code", "morph_id"],
            version,
        ),
    ]

    print("\n🔄 Importing 5 study tables in parallel...")
    handles = [
        import_study_table.spawn(db_path, src, dst, sql, cols, ver, batch_size, dry_run)
        for src, dst, sql, cols, ver in jobs
    ]
    results = [h.get() for h in handles]

    print("\n" + "=" * 55)
    all_ok = True
    for r in results:
        icon = "✅" if r["ok"] else "❌"
        print(f"{icon} {r['table']}: {r['inserted']:,}/{r['total']:,} rows")
        if not r["ok"]:
            all_ok = False
    print("=" * 55)

    if not all_ok:
        sys.exit(1)
    print("\n🎉 Study data import complete.")
