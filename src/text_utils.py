"""
Text processing and speech-to-text evaluation utilities.
"""

import re
from typing import List, Optional, Tuple

BOUNDARY_END = re.compile(r'[.!?;:\u2014\u2013]\s*[\'"\u2019\u201d]?\s*$')
QUOTE_START = re.compile(r'^["\'\u2018\u201c]')


def normalize_text(text: str) -> List[str]:
    """Lowercase, strip punctuation, split into words."""
    return re.sub(r"[^\w\s]", "", text.lower()).split()


def compute_wer(reference: str, hypothesis: str) -> float:
    """
    Compute Word Error Rate (WER):
    WER = edit_distance(ref, hyp) / len(ref)
    """
    ref, hyp = normalize_text(reference), normalize_text(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    n, m = len(ref), len(hyp)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev, dp[0] = dp[0], i
        for j in range(1, m + 1):
            prev, dp[j] = dp[j], prev if ref[i - 1] == hyp[j -
                                                           1] else 1 + min(prev, dp[j], dp[j - 1])
    return dp[m] / n


def sanitize_verse_text(text: str) -> str:
    """Sanitize verse text for speech synthesis and forced alignment."""
    # Remove parentheses and brackets
    text = text.replace("(", "").replace(")", "")
    text = text.replace("[", "").replace("]", "")
    # Remove KJV paragraph marks and other non-spoken formatting characters
    text = text.replace("¶", "").replace("†", "")
    # Normalize excessive whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def prepare_chapter_text(
    verses: List[str],
    book_id: str,
    chapter_num: int,
    version: str = "web",
    include_announcement: bool = True,
) -> Tuple[str, List[str], Optional[str]]:
    """
    Central preprocessor deciding exact text sent to ElevenLabs and forced alignment.

    Returns:
        (full_text_to_synthesize, sanitized_verses, announcement_text)
    """
    from src.books import format_chapter_announcement

    sanitized_verses = [sanitize_verse_text(v) for v in verses]
    announcement = None
    if include_announcement:
        announcement = format_chapter_announcement(
            book_id, chapter_num, version=version)
        full_text = f"{announcement} {' '.join(sanitized_verses)}"
    else:
        full_text = " ".join(sanitized_verses)

    return full_text, sanitized_verses, announcement
