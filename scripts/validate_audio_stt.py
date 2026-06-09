#!/usr/bin/env python3
"""
Audio Validation Script

Two validation modes:
  --mode db   Fast, no audio — compares words in word_timestamps DB against bible
              text. Catches skipped/substituted verses and word count mismatches.
  --mode stt  Slow, loads Whisper — transcribes audio and compares to bible text.
              Catches additive hallucinations (extra phrases) that DB mode misses.
  --mode full Runs both.

Usage:
  python scripts/validate_audio_stt.py --version web --voice-id marcus --book gen
  python scripts/validate_audio_stt.py --version web --voice-id marcus --book gen --chapters 1-3
  python scripts/validate_audio_stt.py --version web --voice-id marcus --full-bible --mode db
  python scripts/validate_audio_stt.py --version web --voice-id marcus --book gen --report-only
"""

import argparse
import json
import os
import re
import sqlite3
import sys
from typing import Dict, List, Optional, Tuple

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

Issue = Dict  # {verse_ref, expected, actual, wer, detail}

_BOUNDARY_END = re.compile(r'[.!?;]\s*[\'"\u2019\u201d]?\s*$')
_QUOTE_START = re.compile(r'^["\'\u2018\u201c]')


def _normalize(text: str) -> List[str]:
    """Lowercase, strip punctuation, split into words."""
    return re.sub(r"[^\w\s]", "", text.lower()).split()


def compute_wer(reference: str, hypothesis: str) -> float:
    """Word Error Rate = edit_distance(ref, hyp) / len(ref)."""
    ref, hyp = _normalize(reference), _normalize(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    n, m = len(ref), len(hyp)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev, dp[0] = dp[0], i
        for j in range(1, m + 1):
            prev, dp[j] = dp[j], prev if ref[i-1] == hyp[j -
                                                         1] else 1 + min(prev, dp[j], dp[j-1])
    return dp[m] / n


def get_db_path(version: str, voice_alias: str) -> str:
    return f"data/{version}/{voice_alias}/audio_timestamps.db"


def get_verse_texts(version: str, book_id: str, chapter: int) -> Dict[str, str]:
    """Return {verse_ref: text} from bible.db."""
    bible_db = f"data/{version}/bible.db"
    if not os.path.exists(bible_db):
        return {}
    conn = sqlite3.connect(bible_db)
    rows = conn.execute(
        "SELECT book_id, chapter_num, verse_num, text FROM verses WHERE book_id=? AND chapter_num=?",
        (book_id, chapter),
    ).fetchall()
    conn.close()
    return {f"{r[0]}.{r[1]}.{r[2]}": r[3] for r in rows}


def save_verse_qa(conn: sqlite3.Connection, verse_ref: str,
                  transcript: str, wer: float, threshold: float):
    conn.execute(
        "UPDATE verse_timestamps SET wer_score=?, stt_transcript=?, qa_status=? WHERE verse_ref=?",
        (wer, transcript, "passed" if wer <= threshold else "flagged", verse_ref),
    )


def load_chapter_verse_rows(conn: sqlite3.Connection, book_id: str, chapter: int):
    return conn.execute(
        "SELECT verse_ref, file_path, start_ms, end_ms FROM verse_timestamps "
        "WHERE verse_ref LIKE ? ORDER BY start_ms",
        (f"{book_id}.{chapter}.%",),
    ).fetchall()


# ---------------------------------------------------------------------------
# DB mode — compare word_timestamps words against bible text
# ---------------------------------------------------------------------------

def check_chapter_db(conn: sqlite3.Connection, book_id: str, chapter: int,
                     verse_texts: Dict[str, str], threshold: float,
                     gap_threshold_ms: int, min_word_dur_ms: int,
                     verbose: bool, log=None) -> List[Issue]:
    """
    Fast check: compare words stored in word_timestamps against expected bible text.
    Also flags suspicious intra-verse word gaps (likely hallucinated phrases).
    """
    issues = []

    verse_rows = load_chapter_verse_rows(conn, book_id, chapter)
    for row in verse_rows:
        verse_ref = row[0]
        expected_text = verse_texts.get(verse_ref, "")
        if not expected_text:
            continue

        db_words = conn.execute(
            "SELECT word, start_ms, end_ms FROM word_timestamps WHERE verse_ref=? ORDER BY word_index",
            (verse_ref,),
        ).fetchall()
        actual_text = " ".join(r[0] for r in db_words)

        expected_count = len(_normalize(expected_text))
        actual_count = len(_normalize(actual_text))
        wer = compute_wer(expected_text, actual_text)

        # Detect suspicious gaps between consecutive words.
        # Skip gaps at natural speech boundaries (sentence end or before dialogue).
        # Commas are soft boundaries: allow gaps up to 2500ms (natural list/clause pause).
        gap_flags = []
        for i in range(1, len(db_words)):
            prev_word, prev_end = db_words[i - 1][0], db_words[i - 1][2]
            curr_word, curr_start = db_words[i][0], db_words[i][1]
            gap = curr_start - prev_end
            at_boundary = _BOUNDARY_END.search(
                prev_word) or _QUOTE_START.match(curr_word)
            at_soft_boundary = prev_word.endswith(",") and gap < 2500
            if gap > gap_threshold_ms and not at_boundary and not at_soft_boundary:
                gap_flags.append(f"'{prev_word}'→'{curr_word}' gap={gap}ms")

        # Detect alignment failures via word duration.
        # Two tiers:
        #   - 0ms: always an alignment placeholder, flag even if isolated
        #   - <min_word_dur_ms: only flag on consecutive runs of 2+ (isolated
        #     short words are normal for unstressed syllables like "are", "you")
        # 1-2 character words (e.g. "a", "I") are skipped in both tiers.
        def _word_len(word):
            return len(re.sub(r"[^\w]", "", word))

        dur_flags = []

        # Tier 1: isolated 0ms words (always invalid)
        for w, s, e in db_words:
            if (e - s) == 0 and _word_len(w) > 2:
                dur_flags.append(f"'{w}' dur=0ms")

        # Tier 2: consecutive runs of near-zero duration (< min_word_dur_ms)
        i = 0
        while i < len(db_words):
            w, s, e = db_words[i]
            if 0 < (e - s) < min_word_dur_ms and _word_len(w) > 2:
                run = []
                while i < len(db_words):
                    w, s, e = db_words[i]
                    if 0 < (e - s) < min_word_dur_ms and _word_len(w) > 2:
                        run.append(f"'{w}' dur={(e-s)}ms")
                        i += 1
                    else:
                        break
                if len(run) >= 2:
                    dur_flags.extend(run)
            else:
                i += 1

        # Detect "ghost words": unexpected gap immediately before a short-duration
        # word with no punctuation boundary — aligner placeholder for missing audio.
        ghost_flags = []
        for i in range(1, len(db_words)):
            prev_word, prev_end = db_words[i - 1][0], db_words[i - 1][2]
            curr_word, curr_start, curr_end = db_words[i]
            gap = curr_start - prev_end
            dur = curr_end - curr_start
            at_boundary = _BOUNDARY_END.search(
                prev_word) or _QUOTE_START.match(curr_word)
            if (gap > 100 and dur < min_word_dur_ms
                    and _word_len(curr_word) > 2 and not at_boundary):
                ghost_flags.append(
                    f"'{curr_word}' ghost (gap={gap}ms, dur={dur}ms)")

        flagged = wer > threshold or bool(gap_flags) or bool(
            dur_flags) or bool(ghost_flags)

        if verbose or flagged:
            icon = "❌" if flagged else "✅"
            detail = f"words={actual_count}/{expected_count}  WER={wer:.3f}"
            if gap_flags:
                detail += f"  gaps=[{', '.join(gap_flags)}]"
            if dur_flags:
                detail += f"  short=[{', '.join(dur_flags)}]"
            if ghost_flags:
                detail += f"  ghost=[{', '.join(ghost_flags)}]"
            print(f"    {icon} {verse_ref}  {detail}", file=log or sys.stdout)

        if flagged:
            # Severity: major = structural gap > 1000ms (splice corruption)
            #           minor = any duration flags (ElevenLabs alignment noise)
            #                   or ghost words or smaller gaps
            big_gap = any(
                db_words[i][1] - db_words[i-1][2] > 1000
                and not (_BOUNDARY_END.search(db_words[i-1][0]) or _QUOTE_START.match(db_words[i][0]))
                for i in range(1, len(db_words))
            )
            if big_gap:
                severity = "major"
            else:
                severity = "minor"

            issues.append({
                "verse_ref": verse_ref,
                "start_ms": row[2],
                "end_ms": row[3],
                "file_path": row[1],
                "severity": severity,
                "expected": expected_text,
                "actual": actual_text,
                "wer": wer,
                "detail": f"words={actual_count}/{expected_count}" +
                          (f"  gaps=[{', '.join(gap_flags)}]" if gap_flags else "") +
                          (f"  short=[{', '.join(dur_flags)}]" if dur_flags else "") +
                          (f"  ghost=[{', '.join(ghost_flags)}]" if ghost_flags else ""),
            })

    return issues


# ---------------------------------------------------------------------------
# STT mode — transcribe audio with Whisper, compare to bible text
# ---------------------------------------------------------------------------

_whisper_model_cache: Dict[str, object] = {}
_llm_judge_cache:    Dict[str, object] = {}

_LLM_MODEL_ID = "google/gemma-4-12B-it"


def _get_llm_judge():
    """Load Gemma 4 12B-it once per container (4-bit quantised, ~6 GB VRAM)."""
    if "model" not in _llm_judge_cache:
        from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
        quant = BitsAndBytesConfig(load_in_4bit=True)
        tokenizer = AutoTokenizer.from_pretrained(_LLM_MODEL_ID)
        model = AutoModelForCausalLM.from_pretrained(
            _LLM_MODEL_ID,
            quantization_config=quant,
            device_map="auto",
        )
        model.eval()
        _llm_judge_cache["tokenizer"] = tokenizer
        _llm_judge_cache["model"] = model
    return _llm_judge_cache["model"], _llm_judge_cache["tokenizer"]


def llm_judge_chapter(expected_text: str, transcript: str) -> dict:
    """Ask Gemma 4 12B to semantically score transcript vs expected chapter text."""
    import json
    import re
    model, tokenizer = _get_llm_judge()

    # Truncate to avoid overwhelming the model on very long chapters
    exp_words = expected_text.split()
    tr_words = transcript.split()
    exp_trunc = " ".join(exp_words[:600])
    tr_trunc = " ".join(tr_words[:600])

    user_msg = (
        "You are a Bible audio quality checker. "
        "Compare the EXPECTED chapter text to the TRANSCRIPT from speech recognition.\n\n"
        f"EXPECTED:\n{exp_trunc}\n\n"
        f"TRANSCRIPT:\n{tr_trunc}\n\n"
        "Reply with ONLY a single JSON object — no explanation, no markdown:\n"
        '{"score": <0.0-1.0>, "flags": <list of TRUNCATED|HALLUCINATED|REPEATED>, "note": <one sentence>}\n\n'
        "Score guide: 1.0=perfect, 0.85+=minor name spelling diffs ok, "
        "below 0.7=significant issues. Missing content → TRUNCATED. "
        "Extra wrong content → HALLUCINATED. Looping phrases → REPEATED."
    )

    messages = [{"role": "user", "content": user_msg}]
    formatted = tokenizer.apply_chat_template(
        messages, add_generation_prompt=True, tokenize=False
    )
    inputs = tokenizer(formatted, return_tensors="pt").to(model.device)
    input_ids = inputs["input_ids"]
    prompt_len = input_ids.shape[1]

    with __import__("torch").no_grad():
        out = model.generate(
            input_ids,
            attention_mask=inputs["attention_mask"],
            max_new_tokens=150,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
    reply = tokenizer.decode(
        out[0][prompt_len:], skip_special_tokens=True
    ).strip()

    try:
        # Greedy match — find the outermost {...} block
        m = re.search(r'\{.*\}', reply, re.DOTALL)
        if m:
            return json.loads(m.group())
    except Exception:
        pass
    return {"score": None, "flags": [], "note": f"parse error: {reply[:80]}"}


def _get_whisper_model(model_size: str):
    """Return a cached WhisperModel, loading it once per model_size."""
    if model_size not in _whisper_model_cache:
        from faster_whisper import WhisperModel
        try:
            import ctranslate2
            _device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            _device = "cpu"
        _compute = "float16" if _device == "cuda" else "int8"
        _whisper_model_cache[model_size] = WhisperModel(
            model_size, device=_device, compute_type=_compute)
    return _whisper_model_cache[model_size]


def transcribe_chapter_audio(audio_path: str, model_size: str) -> List[Tuple[float, float, str]]:
    """Run faster-whisper; return list of (start_s, end_s, word)."""
    model = _get_whisper_model(model_size)
    segments, _ = model.transcribe(
        audio_path,
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    return [
        (w.start, w.end, w.word.strip())
        for seg in segments if seg.words
        for w in seg.words
    ]


def collect_verse_words(whisper_words: List[Tuple[float, float, str]],
                        start_ms: int, end_ms: int) -> str:
    """Collect Whisper words whose start falls within the verse time window."""
    start_s, end_s = start_ms / 1000.0, end_ms / 1000.0
    return " ".join(
        w for (ws, _, w) in whisper_words
        if start_s - 0.1 <= ws < end_s
    )


def check_chapter_stt(conn: sqlite3.Connection, book_id: str, chapter: int,
                      audio_path: str, verse_texts: Dict[str, str],
                      model_size: str, threshold: float, verbose: bool,
                      report_only: bool,
                      use_llm_judge: bool = False) -> List[Issue]:
    """
    Chapter-level STT check: transcribe the full chapter audio and compare
    against concatenated verse texts. Does not depend on verse timestamps,
    so timestamp drift or bad splices won't produce false positives.
    Returns at most one issue per chapter (flagged as verse .0).
    """
    print(f"  🎧 Transcribing {book_id}.{chapter}...")
    whisper_words = transcribe_chapter_audio(audio_path, model_size)
    full_transcript = " ".join(w for (_, _, w) in whisper_words)

    # Strip chapter announcement headers Whisper picks up from the audio
    # e.g. "Matthew, chapter 5." / "Matthew Chapter 18,"
    full_transcript = re.sub(
        r'^\w+,?\s+[Cc]hapter\s+\d+[.,]?\s*', '', full_transcript
    ).strip()

    verse_rows = load_chapter_verse_rows(conn, book_id, chapter)
    if not verse_rows:
        return []

    sorted_refs = sorted(
        verse_texts.keys(), key=lambda r: int(r.split(".")[-1]))
    full_expected = " ".join(
        verse_texts[ref] for ref in sorted_refs if ref in verse_texts)

    wer = compute_wer(full_expected, full_transcript)

    llm_result = None
    if use_llm_judge:
        print(f"  🤖 LLM judging {book_id}.{chapter}...")
        llm_result = llm_judge_chapter(full_expected, full_transcript)

    llm_score = llm_result.get("score") if llm_result else None
    flagged = wer > threshold or (llm_score is not None and llm_score < 0.76)

    detail = f"chapter WER={wer:.3f}"
    if llm_result:
        detail += f"  LLM={llm_score:.2f}" if llm_score is not None else "  LLM=err"
        if llm_result.get("flags"):
            detail += f"  flags={llm_result['flags']}"
        if llm_result.get("note"):
            detail += f"  ({llm_result['note']})"

    icon = "❌" if flagged else "✅"
    print(f"    {icon} {book_id}.{chapter}  {detail}")

    if not flagged:
        return []

    if wer > 0.5 or (llm_score is not None and llm_score < 0.3):
        severity = "critical"
    elif wer > 0.2 or (llm_score is not None and llm_score < 0.5):
        severity = "major"
    else:
        severity = "minor"

    first_row = verse_rows[0]
    last_row = verse_rows[-1]
    return [{
        "verse_ref": f"{book_id}.{chapter}.0",
        "file_path": first_row["file_path"],
        "start_ms":  first_row["start_ms"],
        "end_ms":    last_row["end_ms"],
        "severity":  severity,
        "expected":  full_expected,
        "actual":    full_transcript,
        "wer":       wer,
        "detail":    detail,
    }]


# ---------------------------------------------------------------------------
# Chapter runner — orchestrates one chapter across selected modes
# ---------------------------------------------------------------------------

def process_chapter(version: str, voice_alias: str, book_id: str, chapter: int,
                    mode: str, model_size: str, threshold: float, gap_threshold_ms: int,
                    min_word_dur_ms: int, report_only: bool, verbose: bool,
                    use_llm_judge: bool = False, log=None) -> dict:
    db_path = get_db_path(version, voice_alias)
    if not os.path.exists(db_path):
        return {"skipped": True, "reason": f"DB not found: {db_path}"}

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    verse_rows = load_chapter_verse_rows(conn, book_id, chapter)
    if not verse_rows:
        conn.close()
        return {"skipped": True, "reason": "No verse timestamps in DB"}

    verse_texts = get_verse_texts(version, book_id, chapter)
    if not verse_texts:
        conn.close()
        return {"skipped": True, "reason": "No bible text found"}

    issues: List[Issue] = []

    if mode in ("db", "full"):
        issues += check_chapter_db(conn, book_id, chapter, verse_texts,
                                   threshold, gap_threshold_ms, min_word_dur_ms, verbose, log=log)

    if mode in ("stt", "full"):
        audio_base = os.environ.get("AUDIO_STORAGE_PATH", "audio")
        audio_path = os.path.join(audio_base, verse_rows[0]["file_path"])
        if not os.path.exists(audio_path):
            print(
                f"  ⚠️  Audio not found: {audio_path}", file=log or sys.stdout)
        else:
            issues += check_chapter_stt(conn, book_id, chapter, audio_path,
                                        verse_texts, model_size, threshold,
                                        verbose, report_only, use_llm_judge)

    if not report_only:
        conn.commit()
    conn.close()

    total = len(verse_texts)
    return {
        "skipped": False,
        "total": total,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# CLI helpers
# ---------------------------------------------------------------------------

def parse_chapters(s: str) -> List[int]:
    if "-" in s:
        a, b = s.split("-", 1)
        return list(range(int(a), int(b) + 1))
    return [int(c) for c in s.split(",")]


def get_all_books(version: str, voice_alias: str) -> List[str]:
    db_path = get_db_path(version, voice_alias)
    if not os.path.exists(db_path):
        sys.exit(f"Error: DB not found: {db_path}")
    conn = sqlite3.connect(db_path)
    books = [r[0] for r in conn.execute(
        "SELECT DISTINCT substr(verse_ref,1,instr(verse_ref,'.')-1) FROM verse_timestamps ORDER BY 1"
    ).fetchall()]
    conn.close()
    return books


def get_book_chapters(version: str, voice_alias: str, book_id: str) -> List[int]:
    db_path = get_db_path(version, voice_alias)
    if not os.path.exists(db_path):
        sys.exit(f"Error: DB not found: {db_path}")
    conn = sqlite3.connect(db_path)
    chapters = [r[0] for r in conn.execute(
        "SELECT DISTINCT CAST(substr(verse_ref,instr(verse_ref,'.')+1,"
        "instr(substr(verse_ref,instr(verse_ref,'.')+1),'.')-1) AS INTEGER) "
        "FROM verse_timestamps WHERE verse_ref LIKE ? ORDER BY 1",
        (f"{book_id}.%",),
    ).fetchall()]
    conn.close()
    return chapters


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Bible audio validation")
    parser.add_argument("--version", default="web")
    parser.add_argument("--voice-id", default=None)
    parser.add_argument("--book", default=None, help="e.g. gen, matt")
    parser.add_argument("--chapters", default=None, help="e.g. 1-5 or 1,3,5")
    parser.add_argument("--full-bible", action="store_true")
    parser.add_argument("--mode", choices=["db", "stt", "full"], default="db",
                        help="db=fast word check, stt=Whisper transcription, full=both (default: db)")
    parser.add_argument("--wer-threshold", type=float, default=0.05)
    parser.add_argument("--gap-threshold", type=int, default=600,
                        help="Max allowed ms gap between consecutive words in db mode (default: 600)")
    parser.add_argument("--min-word-dur", type=int, default=20,
                        help="Min word duration ms; below = alignment failure (default: 20)")
    parser.add_argument("--model-size", default="base",
                        help="Whisper model size (stt/full mode only)")
    parser.add_argument("--report-only", action="store_true",
                        help="Skip DB writes")
    parser.add_argument("--verbose", action="store_true",
                        help="Print per-verse results")
    parser.add_argument("--output", choices=["text", "json"], default="text",
                        help="Output format: text (default) or json for remediation scripts")
    args = parser.parse_args()

    voice_alias = args.voice_id or "default"

    if args.full_bible:
        books = get_all_books(args.version, voice_alias)
    elif args.book:
        books = [args.book]
    else:
        parser.error("Specify --book or --full-bible")

    all_issues: List[Issue] = []
    total_verses = 0

    for book_id in books:
        chapters = parse_chapters(args.chapters) if args.chapters and not args.full_bible \
            else get_book_chapters(args.version, voice_alias, book_id)

        print(f"\n📖 {book_id.upper()} ({len(chapters)} chapters)",
              file=sys.stderr if args.output == 'json' else sys.stdout)

        for chapter in chapters:
            result = process_chapter(
                version=args.version, voice_alias=voice_alias,
                book_id=book_id, chapter=chapter,
                mode=args.mode, model_size=args.model_size,
                threshold=args.wer_threshold, gap_threshold_ms=args.gap_threshold,
                min_word_dur_ms=args.min_word_dur,
                report_only=args.report_only, verbose=args.verbose,
                log=sys.stderr if args.output == 'json' else None,
            )

            if result["skipped"]:
                print(
                    f"  ⏭️  {book_id}.{chapter} skipped — {result['reason']}",
                    file=sys.stderr if args.output == 'json' else sys.stdout)
                continue

            total_verses += result["total"]
            n = len(result["issues"])
            all_issues.extend(result["issues"])
            icon = "✅" if n == 0 else "⚠️ "
            print(
                f"  {icon} {book_id}.{chapter}  issues={n}/{result['total']}",
                file=sys.stderr if args.output == 'json' else sys.stdout)

    if args.output == "json":
        # Group by chapter for remediation scripts
        chapters_map: Dict = {}
        for issue in all_issues:
            ref = issue["verse_ref"]  # e.g. gen.43.2
            parts = ref.split(".")
            book_id, chapter_num, verse_num = parts[0], int(
                parts[1]), int(parts[2])
            key = f"{book_id}.{chapter_num}"
            if key not in chapters_map:
                chapters_map[key] = {
                    "book": book_id,
                    "chapter": chapter_num,
                    "file_path": issue["file_path"],
                    "verses": [],
                }
            chapters_map[key]["verses"].append({
                "ref": ref,
                "verse_num": verse_num,
                "start_ms": issue["start_ms"],
                "end_ms": issue["end_ms"],
                "severity": issue["severity"],
                "detail": issue["detail"],
            })
        print(json.dumps(list(chapters_map.values()), indent=2))
        return

    # Summary (text mode)
    print("\n" + "=" * 60)
    print(f"📊 VALIDATION SUMMARY  [{args.mode.upper()} mode]")
    print(f"   Verses checked : {total_verses}")
    print(f"   Issues found   : {len(all_issues)}")
    if total_verses:
        print(
            f"   Pass rate      : {(total_verses - len(all_issues)) / total_verses * 100:.1f}%")

    if all_issues:
        print(f"\n{'─' * 60}")
        print("❌ FLAGGED VERSES:")
        for issue in all_issues:
            sev = issue.get('severity', '')
            sev_tag = f"[{sev.upper()}] " if sev else ""
            print(f"\n  [{issue['verse_ref']}]  {sev_tag}{issue['detail']}")
            print(f"  Expected : {issue['expected'][:120]}")
            print(f"  Got      : {issue['actual'][:120]}")
    print("=" * 60)


if __name__ == "__main__":
    main()
