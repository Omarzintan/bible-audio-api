import requests
import time
import os
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv
import json
from datetime import datetime
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor

load_dotenv() # This loads the variables from .env into os.environ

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
BIBLE_MAP = {
    "gen": [31, 25, 24, 26, 32, 22, 24, 22, 29, 32, 32, 20, 18, 24, 21, 16, 27, 33, 38, 18, 34, 24, 20, 67, 34, 35, 46, 22, 35, 43, 55, 32, 20, 31, 29, 43, 36, 30, 23, 23, 57, 38, 34, 34, 28, 34, 31, 22, 33, 26],
    "exod": [22, 25, 22, 31, 23, 30, 25, 32, 35, 29, 10, 51, 22, 31, 27, 36, 16, 27, 25, 26, 36, 31, 33, 18, 40, 37, 21, 43, 46, 38, 18, 35, 23, 35, 35, 38, 29, 31, 43, 38],
    "lev": [17, 16, 17, 35, 19, 30, 38, 36, 24, 20, 47, 8, 59, 57, 33, 34, 16, 30, 37, 27, 24, 33, 44, 23, 55, 46, 34],
    "num": [54, 34, 51, 49, 31, 27, 89, 26, 23, 36, 35, 16, 33, 45, 41, 50, 13, 32, 22, 29, 35, 41, 30, 25, 18, 65, 23, 31, 40, 16, 54, 42, 56, 29, 34, 13],
    "deut": [46, 37, 29, 49, 33, 25, 26, 20, 29, 22, 32, 32, 18, 29, 23, 22, 20, 22, 21, 20, 23, 30, 25, 22, 19, 19, 26, 68, 29, 20, 30, 52, 29, 12],
    "josh": [18, 24, 17, 24, 15, 27, 26, 35, 27, 43, 23, 24, 33, 15, 63, 10, 18, 28, 51, 9, 45, 34, 16, 33],
    "judg": [36, 23, 31, 24, 31, 40, 25, 35, 57, 18, 40, 15, 25, 20, 20, 31, 13, 31, 30, 48, 25],
    "ruth": [22, 23, 18, 22],
    "1sam": [28, 36, 21, 22, 12, 21, 17, 22, 27, 27, 15, 25, 23, 52, 35, 23, 58, 30, 24, 42, 15, 23, 29, 22, 44, 25, 12, 25, 11, 31, 13],
    "2sam": [27, 32, 39, 12, 25, 23, 29, 18, 13, 19, 27, 31, 39, 33, 37, 23, 29, 33, 43, 26, 22, 51, 39, 25],
    "1kgs": [53, 46, 28, 34, 18, 38, 51, 66, 28, 29, 43, 33, 34, 31, 34, 34, 24, 46, 21, 42, 29, 53],
    "2kgs": [18, 25, 27, 44, 27, 33, 20, 29, 37, 36, 21, 21, 25, 22, 38, 20, 41, 37, 37, 21, 26, 20, 37, 20, 30],
    "1chr": [54, 55, 24, 43, 26, 81, 40, 40, 44, 14, 47, 40, 14, 17, 29, 43, 27, 17, 19, 8, 30, 19, 32, 31, 31, 32, 34, 21, 30],
    "2chr": [17, 18, 17, 22, 14, 42, 22, 18, 31, 19, 23, 16, 22, 15, 19, 14, 19, 34, 11, 37, 20, 12, 21, 27, 28, 23, 9, 27, 36, 27, 21, 33, 25, 33, 27, 23],
    "ezra": [11, 70, 13, 24, 17, 22, 28, 36, 15, 44],
    "neh": [11, 20, 32, 23, 19, 19, 73, 18, 38, 39, 36, 47, 31],
    "esth": [22, 23, 15, 17, 14, 14, 10, 17, 32, 3],
    "job": [22, 13, 26, 21, 27, 30, 21, 22, 35, 22, 20, 25, 28, 22, 35, 22, 16, 21, 29, 29, 34, 30, 17, 25, 6, 14, 23, 28, 25, 31, 40, 22, 33, 37, 16, 33, 24, 41, 30, 24, 34, 17],
    "ps": [6, 12, 8, 8, 12, 10, 17, 9, 20, 18, 7, 8, 6, 7, 5, 11, 15, 50, 14, 9, 13, 31, 6, 10, 22, 12, 14, 9, 11, 12, 24, 11, 22, 22, 28, 12, 40, 22, 13, 17, 13, 11, 5, 26, 17, 11, 9, 14, 20, 23, 19, 9, 6, 7, 23, 13, 11, 11, 17, 12, 8, 12, 11, 10, 13, 20, 7, 35, 36, 5, 24, 20, 28, 23, 10, 12, 20, 72, 13, 19, 16, 8, 18, 12, 13, 17, 7, 18, 52, 17, 16, 15, 5, 23, 11, 13, 12, 9, 9, 5, 8, 28, 22, 35, 45, 48, 43, 13, 31, 7, 10, 10, 9, 8, 18, 19, 2, 29, 176, 7, 8, 9, 4, 8, 5, 6, 5, 6, 8, 8, 3, 21, 13, 3, 14, 15, 18, 24, 13, 10, 7, 12, 15, 21, 10, 20, 14, 9, 6],
    "prov": [33, 22, 35, 27, 23, 35, 27, 36, 18, 32, 31, 28, 25, 35, 33, 33, 28, 24, 29, 30, 31, 29, 35, 34, 28, 28, 27, 28, 27, 33, 31],
    "eccl": [18, 26, 22, 16, 20, 12, 29, 17, 18, 20, 10, 14],
    "song": [17, 17, 11, 16, 16, 13, 13, 14],
    "isa": [31, 22, 26, 6, 30, 13, 25, 22, 21, 34, 16, 6, 22, 32, 9, 14, 14, 7, 25, 6, 17, 25, 18, 23, 12, 21, 13, 29, 24, 33, 9, 20, 24, 17, 10, 22, 38, 22, 8, 31, 29, 25, 28, 28, 25, 13, 15, 22, 26, 11, 23, 15, 12, 17, 13, 12, 21, 14, 21, 22, 11, 12, 19, 12, 25, 24],
    "jer": [19, 37, 25, 31, 31, 30, 34, 22, 26, 25, 23, 17, 27, 22, 21, 21, 27, 23, 15, 18, 14, 30, 40, 10, 38, 24, 22, 17, 32, 24, 40, 44, 26, 22, 19, 32, 21, 28, 18, 16, 18, 22, 13, 30, 5, 28, 7, 47, 39, 46, 64, 34],
    "lam": [22, 22, 66, 22, 22],
    "ezek": [28, 10, 27, 17, 17, 14, 27, 18, 11, 22, 25, 28, 23, 23, 8, 63, 24, 32, 14, 49, 32, 31, 49, 27, 17, 21, 36, 26, 21, 26, 18, 32, 33, 31, 15, 38, 28, 23, 29, 49, 26, 20, 27, 31, 25, 24, 23, 35],
    "dan": [21, 49, 30, 37, 31, 28, 28, 27, 27, 21, 45, 13],
    "hos": [11, 23, 5, 19, 15, 11, 16, 14, 17, 15, 12, 14, 16, 9],
    "joel": [20, 32, 21],
    "amos": [15, 16, 15, 13, 27, 14, 17, 14, 15],
    "obad": [21],
    "jonah": [17, 10, 10, 11],
    "mic": [16, 13, 12, 13, 15, 16, 20],
    "nah": [15, 13, 19],
    "hab": [17, 20, 19],
    "zeph": [18, 15, 20],
    "hag": [15, 23],
    "zech": [21, 13, 10, 14, 11, 15, 14, 23, 17, 12, 17, 14, 9, 21],
    "mal": [14, 17, 18, 6],
    "matt": [25, 23, 17, 25, 48, 34, 29, 34, 38, 42, 30, 50, 58, 36, 39, 28, 27, 35, 30, 34, 46, 46, 39, 51, 46, 75, 66, 20],
    "mark": [45, 28, 35, 41, 43, 56, 37, 38, 50, 52, 33, 44, 37, 72, 47, 20],
    "luke": [80, 52, 38, 44, 39, 49, 50, 56, 62, 42, 54, 59, 35, 35, 32, 31, 37, 43, 48, 47, 38, 71, 56, 53],
    "john": [51, 25, 36, 54, 47, 71, 53, 59, 41, 42, 57, 50, 38, 31, 27, 33, 26, 40, 42, 31, 25],
    "acts": [26, 47, 26, 37, 42, 15, 60, 40, 43, 48, 30, 25, 52, 28, 41, 40, 34, 28, 41, 38, 40, 30, 35, 27, 27, 32, 44, 31],
    "rom": [32, 29, 31, 25, 21, 23, 25, 39, 33, 21, 36, 21, 14, 23, 33, 27],
    "1cor": [31, 16, 23, 21, 13, 20, 40, 13, 27, 33, 34, 31, 13, 40, 58, 24],
    "2cor": [24, 17, 18, 18, 21, 18, 16, 24, 15, 18, 33, 21, 14],
    "gal": [24, 21, 29, 31, 26, 18],
    "eph": [23, 22, 21, 32, 33, 24],
    "phil": [30, 30, 21, 23],
    "col": [29, 23, 25, 18],
    "1thess": [10, 20, 13, 18, 28],
    "2thess": [12, 17, 18],
    "1tim": [20, 15, 16, 16, 25, 21],
    "2tim": [18, 26, 17, 22],
    "titus": [16, 15, 15],
    "phlm": [25],
    "heb": [14, 18, 19, 16, 14, 20, 28, 13, 28, 39, 40, 29, 25],
    "jas": [27, 26, 18, 17, 20],
    "1pet": [25, 25, 22, 19, 14],
    "2pet": [21, 22, 18],
    "1john": [10, 29, 24, 21, 21],
    "2john": [13],
    "3john": [14],
    "jude": [25],
    "rev": [20, 29, 22, 11, 14, 17, 17, 13, 21, 11, 19, 17, 18, 20, 8, 21, 18, 24, 21, 15, 27, 21]
}

# --- 2. Multi-threaded Logic ---

def chunk_dict(data, n_chunks):
    """Splits the bible map into n specific chunks."""
    items = list(data.items())
    chunk_size = len(items) // n_chunks
    for i in range(n_chunks):
        if i == n_chunks - 1: # Last chunk takes the remainder
            yield dict(items[i*chunk_size:])
        else:
            yield dict(items[i*chunk_size : (i+1)*chunk_size])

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
            url = URL_TEMPLATE.format(book=book, chapter=chapter_num, num_verses=verse_count)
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
        futures = [executor.submit(audit_worker, i, chunks[i]) for i in range(len(chunks))]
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
        os.remove(file) # Clean up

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
                f.write(f"[{item['loc']}] {item['err']}\n    Link: {item['url']}\n\n")

    print(f"✅ Audit Finished in {duration}s. Report saved to {report_name}")

if __name__ == "__main__":
    run_stress_test()
