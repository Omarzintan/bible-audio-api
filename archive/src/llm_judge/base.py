"""LLMJudgeBackend — abstract base class for LLM transcript quality judges."""
from abc import ABC, abstractmethod
from typing import Any, Dict


class LLMJudgeBackend(ABC):
    @abstractmethod
    def judge(self, expected_text: str, transcript: str) -> Dict[str, Any]:
        """
        Evaluate transcript quality against expected text.

        Args:
            expected_text: Ground-truth Bible chapter text.
            transcript:    STT-produced text to evaluate.

        Returns:
            {
                "outcome": str,        # "ok" | "parse_error" | "unavailable"
                "score":   float,      # 0.0–1.0; 1.0=perfect, <0.7=significant issues
                "flags":   list[str],  # subset of TRUNCATED | HALLUCINATED | REPEATED
                "note":    str,        # one sentence describing the main issue
            }

        Prompt construction and model interaction are the responsibility
        of each concrete implementation.
        """
