import argparse
import requests
import time
import os
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from dotenv import load_dotenv
from src.books import get_verse_counts

load_dotenv()  # This loads the variables from .env into os.environ

# --- 2. Multi-threaded Logic ---


def chunk_dict(data, n_chunks):
    """Splits the bible map into n specific chunks."""
    items = list(data.items())
    chunk_size = len(items) // n_chunks
    for i in range(n_chunks):
        if i == n_chunks - 1:  # Last chunk takes the remainder
            yield dict(items[i*chunk_size:])
        else:
            yield dict(items[i*chunk_size: (i+1)*chunk_size])


def audit_worker(worker_id, book_chunk):
    """Worker task: Audits a chunk and writes a temp JSON file."""
    results = {
        "worker_id": worker_id,
        "timestamp": datetime.now().isoformat(),
        "errors": [],
        "stats": {"checked": 0, "failed": 0}
    }

    temp_filename = f"worker_{worker_id}_results.json"

    for book, chapters in book_chunk.items():
        for ch_idx, verse_count in enumerate(chapters):
            chapter_num = ch_idx + 1
            url = URL_TEMPLATE.format(
                book=book, chapter=chapter_num, num_verses=verse_count)
            results["stats"]["checked"] += 1

            try:
                # 30s timeout to allow for server lag during stress test
                resp = requests.get(url, headers=HEADERS, timeout=30)

                if resp.status_code != 200:
                    results["errors"].append({
                        "loc": f"{book.upper()} {chapter_num}",
                        "err": f"HTTP {resp.status_code}",
                        "url": url
                    })
                else:
                    # Data Integrity Check
                    data = resp.json()
                    for v in data.get("verses", []):
                        if v.get("word_count") == 0:
                            results["errors"].append({
                                "loc": f"{book.upper()} {chapter_num}",
                                "err": f"Zero words in {v.get('verse_ref')}",
                                "url": url
                            })
                            break
            except Exception as e:
                results["errors"].append({
                    "loc": f"{book.upper()} {chapter_num}",
                    "err": f"Exception: {str(e)}",
                    "url": url
                })

    results["stats"]["failed"] = len(results["errors"])

    with open(temp_filename, "w") as f:
        json.dump(results, f)

    return temp_filename

# --- 3. Orchestration ---


def run_stress_test(version: str, host: str, threads: int, voice_id: str = None):
    API_KEY = os.environ.get("API_SECRET_KEY")
    if not API_KEY:
        print("❌ Error: Set API_SECRET_KEY environment variable first.")
        return

    global URL_TEMPLATE, BIBLE_MAP, HEADERS
    voice_param = f"&voice_id={voice_id}" if voice_id else ""
    URL_TEMPLATE = f"{host}/api/verses/{version}/{{book}}/{{chapter}}/1-{{num_verses}}/info?include_words=true{voice_param}"
    BIBLE_MAP = get_verse_counts(version)
    HEADERS = {"X-API-KEY": API_KEY, "Content-Type": "application/json"}

    chunks = list(chunk_dict(BIBLE_MAP, threads))

    print(
        f"🔥 Starting Stress Test: {threads} Threads | ~{len(BIBLE_MAP) // threads} Books Per Thread")
    print(f"   Version : {version}")
    print(f"   Voice   : {voice_id or 'default'}")
    print(f"   Host    : {host}")
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=threads) as executor:
        futures = [executor.submit(audit_worker, i, chunks[i])
                   for i in range(len(chunks))]
        temp_files = [f.result() for f in futures]

    # --- 4. Final Merge ---
    total_checked = 0
    total_failed = 0
    all_errors = []

    for file in temp_files:
        with open(file, "r") as f:
            data = json.load(f)
            total_checked += data["stats"]["checked"]
            total_failed += data["stats"]["failed"]
            all_errors.extend(data["errors"])
        os.remove(file)  # Clean up

    duration = round(time.time() - start_time, 2)

    # Write Final Report
    report_name = "final_bible_audit_report.txt"
    with open(report_name, "w") as f:
        f.write(f"BIBLE API CONCURRENCY AUDIT REPORT\n")
        f.write(f"Run Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Total Duration: {duration} seconds\n")
        f.write(f"Total Chapters Checked: {total_checked}\n")
        f.write(f"Total Issues Found: {total_failed}\n")
        f.write("-" * 40 + "\n\n")

        if not all_errors:
            f.write("PASS: No issues detected.\n")
        else:
            for item in all_errors:
                f.write(
                    f"[{item['loc']}] {item['err']}\n    Link: {item['url']}\n\n")

    print(f"✅ Audit Finished in {duration}s. Report saved to {report_name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bible API audit tool")
    parser.add_argument("--version", default="kjv",
                        help="Bible version (default: kjv)")
    parser.add_argument("--host", default="http://localhost:8000",
                        help="API host (default: http://localhost:8000)")
    parser.add_argument("--threads", type=int, default=6,
                        help="Number of worker threads (default: 6)")
    parser.add_argument("--voice-id", type=str, default=None,
                        help="Voice alias to test (e.g. marcus, default)")
    args = parser.parse_args()
    run_stress_test(version=args.version, host=args.host,
                    threads=args.threads, voice_id=args.voice_id)
