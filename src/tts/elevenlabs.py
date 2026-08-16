"""
ElevenLabs TTS backend.
"""

import os

from elevenlabs.client import ElevenLabs
from pydub import AudioSegment

from src.config import settings
from src.tts.base import TTSBackend


class ElevenLabsTTS(TTSBackend):
    def __init__(self, voice_id: str = None, model_id: str = "eleven_multilingual_v2"):
        self.client = ElevenLabs(api_key=settings.elevenlabs_api_key)
        self.voice_id = voice_id or settings.elevenlabs_voice_id
        self.model_id = model_id

    def synthesize(self, text: str, output_path: str) -> str:
        """Generate audio via ElevenLabs, save as M4A, return path."""
        print(f"🔊 Calling ElevenLabs TTS API ({len(text)} chars)...")

        audio_stream = self.client.text_to_speech.convert(
            text=text,
            voice_id=self.voice_id,
            model_id=self.model_id,
            output_format="mp3_44100_128",
        )

        mp3_path = output_path.replace(".m4a", ".mp3")
        os.makedirs(os.path.dirname(mp3_path), exist_ok=True)

        with open(mp3_path, "wb") as f:
            for chunk in audio_stream:
                f.write(chunk)
        print(f"✅ ElevenLabs audio saved: {mp3_path}")

        m4a_path = output_path if output_path.endswith(".m4a") else mp3_path.replace(".mp3", ".m4a")
        try:
            print("🔄 Converting MP3 → M4A...")
            AudioSegment.from_mp3(mp3_path).export(m4a_path, format="mp4", codec="aac")
            os.remove(mp3_path)
            print(f"✅ Converted to M4A: {m4a_path}")
            return m4a_path
        except Exception as e:
            print(f"⚠️ M4A conversion failed ({e}), using MP3")
            return mp3_path
