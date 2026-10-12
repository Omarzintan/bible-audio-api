"""
Text processing and speech-to-text evaluation utilities.
"""

import re
from typing import List

BOUNDARY_END = re.compile(r'[.!?;]\s*[\'"\u2019\u201d]?\s*$')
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
            prev, dp[j] = dp[j], prev if ref[i - 1] == hyp[j - 1] else 1 + min(prev, dp[j], dp[j - 1])
    return dp[m] / n
