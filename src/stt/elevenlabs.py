"""ElevenLabsSTTBackend — ElevenLabs Scribe API implementation of STTBackend."""
import os
from typing import List, Tuple

from src.stt.base import STTBackend


class ElevenLabsSTTBackend(STTBackend):
    """
    Cloud STT backend using ElevenLabs Scribe (scribe_v1).

    Requires ELEVENLABS_API_KEY in environment or passed explicitly.
    Returns native word-level timestamps from the API response.
    """

    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.environ["ELEVENLABS_API_KEY"]

    def transcribe(self, audio_path: str) -> List[Tuple[float, float, str]]:
        import requests

        file_size = os.path.getsize(audio_path)
        if file_size == 0:
            raise ValueError(f"Audio file is empty (0 bytes): {audio_path}")

        with open(audio_path, "rb") as f:
            resp = requests.post(
                "https://api.elevenlabs.io/v1/speech-to-text",
                headers={"xi-api-key": self.api_key},
                files={"file": (os.path.basename(audio_path), f, "audio/mp4")},
                data={"model_id": "scribe_v1",
                      "timestamps_granularity": "word"},
                timeout=120,
            )
        resp.raise_for_status()
        data = resp.json()
        return [
            (w["start"], w["end"], w["text"].strip())
            for w in data.get("words", [])
            if w.get("type") == "word"
        ]
