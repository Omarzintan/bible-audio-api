"""GeminiFlashJudgeBackend — Gemini Flash API implementation of LLMJudgeBackend."""
import json
import os
import re
import time
from typing import Any, Dict

from src.llm_judge.base import LLMJudgeBackend

_SYSTEM_PROMPT = (
    "You are a Bible audio quality checker evaluating speech-to-text transcripts. "
    "Your job is to judge whether the TRANSCRIPT could have been spoken from the EXPECTED text — "
    "not whether it is typographically identical. "
    "Output structured JSON only — no markdown, no explanation. "
    "IGNORE differences in: punctuation, capitalisation, hyphens, apostrophes, "
    "number format (e.g. '30' vs 'thirty'), and minor spelling variants of the same spoken sound. "
    "FOCUS on: missing words or sentences, genuinely wrong words, and repeated phrases."
)

_USER_TEMPLATE = """\
Compare the EXPECTED chapter text to the TRANSCRIPT from speech recognition.

EXPECTED:
{expected}

TRANSCRIPT:
{transcript}

Reply with ONLY a single JSON object:
{{"score": <0.0-1.0>, "flags": <list of TRUNCATED|HALLUCINATED|REPEATED>, "note": <one sentence>}}

Scoring rules:
- 1.0 = all words present and correct (ignore punctuation, capitalisation, hyphens, number format).
- Any missing word or sentence → TRUNCATED flag, score ≤ 0.80.
- Any genuinely wrong or inserted word (not a formatting difference) → HALLUCINATED flag, score ≤ 0.80.
- Any repeated phrase or looping → REPEATED flag, score ≤ 0.80.
- Multiple flag types → score ≤ 0.60.
- Do NOT flag punctuation, capitalisation, or hyphenation differences — those are expected STT artifacts.
- Do NOT give a passing score if real words are missing, wrong, or repeated.
- CRITICAL: if you describe a repetition, hallucination, or truncation in your note, it MUST appear in flags. Never describe an issue without flagging it.\
"""


class GeminiFlashJudgeBackend(LLMJudgeBackend):
    """
    API-based judge using Gemini Flash via the google-generativeai SDK.

    Requires GEMINI_API_KEY in environment or passed explicitly.
    No truncation needed — Gemini Flash supports a 1M token context window.
    """

    def __init__(self, api_key: str = None, model: str = "gemini-2.5-flash-lite"):
        self.api_key = api_key or os.environ["GEMINI_API_KEY"]
        self.model = model

    def judge(self, expected_text: str, transcript: str) -> Dict[str, Any]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.api_key)

        user_msg = _USER_TEMPLATE.format(
            expected=expected_text,
            transcript=transcript,
        )

        _retry_delays = [20, 45]
        last_err = None

        for attempt in range(1 + len(_retry_delays)):
            if attempt > 0:
                delay = _retry_delays[attempt - 1]
                print(f"    ⏳ Gemini unavailable — retrying in {delay}s "
                      f"(attempt {attempt + 1}/{1 + len(_retry_delays)})...")
                time.sleep(delay)
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=user_msg,
                    config=types.GenerateContentConfig(
                        system_instruction=_SYSTEM_PROMPT,
                    ),
                )
                reply = response.text.strip()
                try:
                    m = re.search(r'\{.*\}', reply, re.DOTALL)
                    if m:
                        result = json.loads(m.group())
                        result.setdefault("outcome", "ok")
                        return result
                except Exception:
                    pass
                return {"outcome": "parse_error", "score": None, "flags": [], "note": f"parse error: {reply[:80]}"}
            except Exception as e:
                status = getattr(e, 'status_code', None)
                if status in (429, 503) and attempt < len(_retry_delays):
                    last_err = e
                    continue
                last_err = e
                break

        print(f"    ⚠️  Gemini judge skipped after retries: {last_err}")
        return {"outcome": "unavailable", "score": None, "flags": [], "note": "LLM unavailable — skipped"}
