"""
Golden tests for GeminiFlashJudgeBackend.

Each golden is a JSON file in tests/llm_judge_goldens/ with:
    expected       — ground-truth Bible text
    transcript     — STT output to evaluate
    expected_flags — flags that MUST appear in the result (subset check)
    should_pass    — true = no flags expected, false = at least one expected flag required
    description    — human-readable label

Run with pytest:
    pytest tests/test_llm_judge_goldens.py -v

Run standalone (prints a summary table):
    python tests/test_llm_judge_goldens.py

Requires GEMINI_API_KEY in environment.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

GOLDENS_DIR = Path(__file__).parent / "llm_judge_goldens"


def load_goldens():
    return [json.loads(p.read_text()) for p in sorted(GOLDENS_DIR.glob("*.json"))]


# ---------------------------------------------------------------------------
# pytest interface
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def judge():
    from src.llm_judge.gemini import GeminiFlashJudgeBackend
    return GeminiFlashJudgeBackend()


@pytest.mark.parametrize("golden", load_goldens(), ids=lambda g: g["description"])
def test_golden(golden, judge):
    result = judge.judge(golden["expected"], golden["transcript"])
    flags = set(result.get("flags") or [])
    score = result.get("score")

    if golden["should_pass"]:
        assert not flags, (
            f"Expected no flags but got {flags}.\n"
            f"  score={score}  note={result.get('note')}"
        )
        if score is not None:
            assert score >= 0.85, (
                f"Expected score >= 0.85 but got {score}.\n"
                f"  note={result.get('note')}"
            )
    else:
        expected = set(golden["expected_flags"])
        assert expected & flags, (
            f"Expected at least one of {golden['expected_flags']} in flags "
            f"but got {list(flags)}.\n"
            f"  score={score}  note={result.get('note')}"
        )


# ---------------------------------------------------------------------------
# Standalone runner
# ---------------------------------------------------------------------------

def _run():
    from src.llm_judge.gemini import GeminiFlashJudgeBackend
    judge = GeminiFlashJudgeBackend()
    goldens = load_goldens()

    passed = 0
    print(f"\nRunning {len(goldens)} LLM judge goldens...\n")

    for g in goldens:
        result = judge.judge(g["expected"], g["transcript"])
        flags = set(result.get("flags") or [])
        score = result.get("score")

        if g["should_pass"]:
            ok = (not flags) and (score is None or score >= 0.85)
        else:
            ok = bool(set(g["expected_flags"]) & flags)

        icon = "✅" if ok else "❌"
        passed += ok
        print(f"  {icon} {g['description']}")
        print(f"     score={score}  flags={sorted(flags)}")
        if not ok:
            print(f"     expected_flags={g['expected_flags']}  note={result.get('note', '')}")

    total = len(goldens)
    pct = 100 * passed // total if total else 0
    print(f"\n{'='*50}")
    print(f"Accuracy: {passed}/{total} ({pct}%)")


if __name__ == "__main__":
    _run()
