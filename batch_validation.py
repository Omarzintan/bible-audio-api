import requests
import time
import os
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from dotenv import load_dotenv
from src.books import get_verse_counts

load_dotenv()  # This loads the variables from .env into os.environ

# 1. Configuration
# We use placeholders {} to inject variables into the URL string
URL_TEMPLATE = "https://zintan.pythonanywhere.com/api/verses/kjv/{book}/{chapter}/1-{num_verses}/info?include_words=true"
# Pulling the secret key from the environment
# Make sure you've set this on your system/server as API_SECRET_KEY
API_KEY = os.environ.get("API_SECRET_KEY")

if not API_KEY:
    print("⚠️  Warning: API_SECRET_KEY not found in environment variables.")

HEADERS = {
    "X-API-KEY": API_KEY,
    "Content-Type": "application/json"
}

# 2. Bible Map (Book ID -> List of verse counts per chapter)
BIBLE_MAP = get_verse_counts("kjv")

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


def run_stress_test():
    API_KEY = os.environ.get("API_SECRET_KEY")
    if not API_KEY:
        print("❌ Error: Set API_SECRET_KEY environment variable first.")
        return

    # Use 6 chunks as requested
    chunks = list(chunk_dict(BIBLE_MAP, 6))

    print(f"🔥 Starting Stress Test: 6 Threads | ~11 Books Per Thread")
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=6) as executor:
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
    run_stress_test()
