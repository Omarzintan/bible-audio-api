import os
import json
import requests
from dotenv import load_dotenv

load_dotenv()

# --- CONFIGURATION ---
# BASE_URL = "https://zintan.pythonanywhere.com"
BASE_URL = "http://localhost:8000"
API_KEY = os.environ.get("API_SECRET_KEY")
HEADERS = {"X-API-Key": API_KEY} if API_KEY else {}

COMMITMENT_OPTIONS = {
    "commuter":  15 * 60,
    "deep_dive": 30 * 60,
    "sprint":    60 * 60,
}

# Canonical book order using the abbreviations stored in the DB
OT_BOOKS = [
    "gen", "exod", "lev", "num", "deut", "josh", "judg", "ruth",
    "1sam", "2sam", "1kgs", "2kgs", "1chr", "2chr", "ezra", "neh",
    "esth", "job", "ps", "prov", "eccl", "song", "isa", "jer",
    "lam", "ezek", "dan", "hos", "joel", "amos", "obad", "jonah",
    "mic", "nah", "hab", "zeph", "hag", "zech", "mal",
]

NT_BOOKS = [
    "matt", "mark", "luke", "john", "acts", "rom", "1cor", "2cor",
    "gal", "eph", "phil", "col", "1thess", "2thess", "1tim", "2tim",
    "titus", "phlm", "heb", "jas", "1pet", "2pet", "1john", "2john",
    "3john", "jude", "rev",
]

OT_SET = set(OT_BOOKS)
NT_SET = set(NT_BOOKS)


def get_bible_metadata():
    """Fetch chapter durations from the API and sort into OT / NT canonical order."""
    resp = requests.get(f"{BASE_URL}/api/v1/chapters",
                        headers=HEADERS, timeout=30)
    resp.raise_for_status()
    raw = resp.json()

    by_book = {}
    for entry in raw:
        by_book.setdefault(entry["book"], []).append(entry)

    def sorted_chapters(book_list):
        result = []
        for book in book_list:
            chapters = sorted(by_book.get(book, []),
                              key=lambda x: x["chapter"])
            result.extend(chapters)
        return result

    return sorted_chapters(OT_BOOKS), sorted_chapters(NT_BOOKS)


def generate_schedule(target_seconds):
    ot_pool, nt_pool = get_bible_metadata()

    ot_target = target_seconds * 0.75
    nt_target = target_seconds * 0.25

    schedule = []
    day = 1

    while ot_pool or nt_pool:
        daily_chapters = []
        current_ot_time = 0.0
        current_nt_time = 0.0

        while ot_pool and current_ot_time < ot_target:
            chapter = ot_pool.pop(0)
            daily_chapters.append(chapter)
            current_ot_time += chapter["duration_s"]

        while nt_pool and current_nt_time < nt_target:
            chapter = nt_pool.pop(0)
            daily_chapters.append(chapter)
            current_nt_time += chapter["duration_s"]

        total = current_ot_time + current_nt_time
        schedule.append({
            "day": day,
            "chapters": daily_chapters,
            "total_duration": total,
            "formatted_time": f"{int(total // 60)}m {int(total % 60)}s",
        })
        day += 1

    return schedule


def build_output(plan, target_seconds):
    total_days = len(plan)
    total_duration_s = sum(d["total_duration"] for d in plan)
    avg_s = total_duration_s / total_days if total_days else 0
    total_chapters = sum(len(d["chapters"]) for d in plan)

    def fmt(s):
        h, rem = divmod(int(s), 3600)
        m, sec = divmod(rem, 60)
        return f"{h}h {m}m {sec}s" if h else f"{m}m {sec}s"

    return {
        "metadata": {
            "total_days": total_days,
            "total_chapters": total_chapters,
            "target_per_day": fmt(target_seconds),
            "avg_per_day": fmt(avg_s),
            "total_listening_time": fmt(total_duration_s),
        },
        "schedule": plan,
    }


if __name__ == "__main__":
    if not API_KEY:
        print("⚠️  Warning: API_SECRET_KEY not set in environment.")

    for name, seconds in COMMITMENT_OPTIONS.items():
        plan = generate_schedule(seconds)
        output = build_output(plan, seconds)
        filename = f"bible_plan_{name}.json"
        with open(filename, "w") as f:
            json.dump(output, f, indent=4)
        m = output["metadata"]
        print(
            f"✅ {filename} — {m['total_days']} days | avg {m['avg_per_day']}/day | {m['total_listening_time']} total")
