"""
Kokoro-ONNX TTS backend — local, offline, no API costs.

Requires model files (download once):
  kokoro-v1.0.onnx   — https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0
  voices-v1.0.bin    — same release
"""

import os

import numpy as np
import soundfile as sf
from pydub import AudioSegment
from kokoro_onnx import Kokoro

from src.tts.base import TTSBackend

PROJECT_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
DEFAULT_MODEL_PATH = os.path.join(PROJECT_ROOT, "kokoro-v1.0.onnx")
DEFAULT_VOICES_PATH = os.path.join(PROJECT_ROOT, "voices-v1.0.bin")


class KokoroTTS(TTSBackend):
    def __init__(
        self,
        voice: str = "bm_george",
        speed: float = 0.85,
        lang: str = "en-us",
        trim: bool = False,
        model_path: str = DEFAULT_MODEL_PATH,
        voices_path: str = DEFAULT_VOICES_PATH,
        keep_wav: bool = False,
    ):

        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Kokoro model not found: {model_path}")
        if not os.path.exists(voices_path):
            raise FileNotFoundError(f"Kokoro voices not found: {voices_path}")

        self.kokoro = Kokoro(model_path, voices_path)
        self.voice = voice
        self.speed = speed
        self.lang = lang
        self.trim = trim
        self.keep_wav = keep_wav

    def synthesize(self, text: str, output_path: str) -> str:
        """Generate audio with Kokoro, save as WAV then convert to M4A, return M4A path."""
        print(
            f"🎙️  Kokoro TTS — voice={self.voice} speed={self.speed} ({len(text)} chars)...")

        samples, sample_rate = self.kokoro.create(
            text, voice=self.voice, speed=self.speed, lang=self.lang, trim=self.trim
        )

        wav_path = output_path.replace(".m4a", ".wav")
        os.makedirs(os.path.dirname(wav_path), exist_ok=True)
        sf.write(wav_path, samples, sample_rate)
        print(f"✅ Kokoro WAV saved: {wav_path}")

        m4a_path = output_path if output_path.endswith(
            ".m4a") else wav_path.replace(".wav", ".m4a")
        try:
            print("🔄 Converting WAV → M4A...")
            AudioSegment.from_wav(wav_path).export(
                m4a_path, format="mp4", codec="aac")
            print(f"✅ Converted to M4A: {m4a_path}")
            if not self.keep_wav:
                os.remove(wav_path)
            return m4a_path
        except Exception as e:
            print(f"⚠️ M4A conversion failed ({e}), using WAV")
            return wav_path
