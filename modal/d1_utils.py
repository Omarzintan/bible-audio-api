"""
Shared helpers for importing data into Cloudflare D1 via the REST API.

Used by modal_import_d1.py and modal_import_text_d1.py. Baked into the Modal
image via add_local_file at path /app/d1_utils.py — consumers insert "/app"
into sys.path before importing.
"""

import json
import os
import time

import requests


def d1_config() -> tuple[str, dict]:
    """Return (api_url, headers) built from the d1-credentials secret env vars."""
    account_id = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    db_id = os.environ["D1_DATABASE_ID"]
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{db_id}/query"
    headers = {
        "Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}",
        "Content-Type": "application/json",
    }
    return url, headers


def execute(session, url: str, headers: dict, sql: str, dry_run: bool, params: list | None = None) -> bool:
    if dry_run:
        print(f"  [DRY RUN] {sql[:120]}... (params={len(params) if params else 0})")
        return True
    body: dict = {"sql": sql}
    if params:
        body["params"] = params
    for attempt in range(5):
        try:
            resp = session.post(url, headers=headers, json=body, timeout=60)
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


def build_insert(table: str, columns: list, rows: list) -> tuple[str, list]:
    """Build a parameterized multi-row INSERT OR REPLACE.

    Rows are sent as a single JSON parameter and expanded with json_each(),
    so no manual string escaping is needed and the query stays at 1 bound
    parameter regardless of batch size (D1's limit is 100).
    """
    col_str = ", ".join(columns)
    exprs = ", ".join(f"json_extract(je.value, '$[{i}]')" for i in range(len(columns)))
    sql = (
        f"INSERT OR REPLACE INTO {table} ({col_str}) "
        f"SELECT {exprs} FROM json_each(?) AS je"
    )
    return sql, [json.dumps(rows, ensure_ascii=False)]
