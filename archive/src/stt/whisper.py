"""WhisperSTTBackend — faster-whisper implementation of STTBackend."""
from typing import Dict, List, Tuple

from src.stt.base import STTBackend

_model_cache: Dict[str, object] = {}


class WhisperSTTBackend(STTBackend):
    """Local faster-whisper backend. Model is loaded once per process and cached."""

    def __init__(self, model_size: str = "base"):
        self.model_size = model_size

    def _model(self):
        if self.model_size not in _model_cache:
            from faster_whisper import WhisperModel
            try:
                import ctranslate2
                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:
                device = "cpu"
            compute = "float16" if device == "cuda" else "int8"
            _model_cache[self.model_size] = WhisperModel(
                self.model_size, device=device, compute_type=compute)
        return _model_cache[self.model_size]

    def transcribe(self, audio_path: str) -> List[Tuple[float, float, str]]:
        model = self._model()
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
