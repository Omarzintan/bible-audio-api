"""GemmaJudgeBackend — local Gemma 4 12B-it implementation of LLMJudgeBackend."""
import json
import re
from typing import Any, Dict

from src.llm_judge.base import LLMJudgeBackend

_MODEL_ID = "google/gemma-4-12B-it"
_MAX_WORDS = 600
_cache: Dict[str, object] = {}


class GemmaJudgeBackend(LLMJudgeBackend):
    """
    Local inference via Gemma 4 12B-it (4-bit quantised, ~6 GB VRAM).

    Model is loaded once per process and cached. Requires a CUDA GPU.
    Input is truncated to _MAX_WORDS to avoid overwhelming the context window.
    """

    def _load(self):
        if "model" not in _cache:
            from transformers import (
                AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
            )
            quant = BitsAndBytesConfig(load_in_4bit=True)
            tokenizer = AutoTokenizer.from_pretrained(_MODEL_ID)
            model = AutoModelForCausalLM.from_pretrained(
                _MODEL_ID,
                quantization_config=quant,
                device_map="auto",
            )
            model.eval()
            _cache["tokenizer"] = tokenizer
            _cache["model"] = model
        return _cache["model"], _cache["tokenizer"]

    def judge(self, expected_text: str, transcript: str) -> Dict[str, Any]:
        import torch

        model, tokenizer = self._load()

        exp_trunc = " ".join(expected_text.split()[:_MAX_WORDS])
        tr_trunc = " ".join(transcript.split()[:_MAX_WORDS])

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
        prompt_len = inputs["input_ids"].shape[1]

        with torch.no_grad():
            out = model.generate(
                inputs["input_ids"],
                attention_mask=inputs["attention_mask"],
                max_new_tokens=150,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        reply = tokenizer.decode(
            out[0][prompt_len:], skip_special_tokens=True
        ).strip()

        try:
            m = re.search(r'\{.*\}', reply, re.DOTALL)
            if m:
                result = json.loads(m.group())
                result.setdefault("outcome", "ok")
                return result
        except Exception:
            pass
        return {"outcome": "parse_error", "score": None, "flags": [], "note": f"parse error: {reply[:80]}"}
