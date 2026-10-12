"""
ElevenLabs TTS backend.
"""

import io
import os
from typing import List, Optional, Union

from elevenlabs import VoiceSettings
from elevenlabs.client import ElevenLabs
from pydub import AudioSegment

from src.config import settings
from src.tts.base import TTSBackend

MAX_CHUNK_CHARS = 9500


class ElevenLabsTTS(TTSBackend):
    def __init__(
        self,
        voice_id: Optional[str] = None,
        model_id: str = "eleven_multilingual_v2",
        api_key: Optional[str] = None,
        voice_settings: Optional[VoiceSettings] = None,
    ):
        resolved_api_key = api_key or os.environ.get(
            "ELEVENLABS_API_KEY") or settings.elevenlabs_api_key
        self.client = ElevenLabs(api_key=resolved_api_key)
        self.voice_id = voice_id or settings.elevenlabs_voice_id
        self.model_id = model_id
        self.voice_settings = voice_settings

    def _convert_text_to_audio_segment(self, text: str) -> AudioSegment:
        """Call ElevenLabs API for a single chunk and return an in-memory AudioSegment."""
        kwargs = {
            "text": text,
            "voice_id": self.voice_id,
            "model_id": self.model_id,
            "output_format": "mp3_44100_128",
        }
        if self.voice_settings is not None:
            kwargs["voice_settings"] = self.voice_settings

        audio_stream = self.client.text_to_speech.convert(**kwargs)
        buf = io.BytesIO()
        for chunk in audio_stream:
            buf.write(chunk)
        buf.seek(0)
        return AudioSegment.from_mp3(buf)

    def synthesize(self, text: Union[str, List[str]], output_path: str) -> str:
        """
        Generate audio via ElevenLabs, save as M4A (or MP3 fallback), and return path.
        Accepts either a single string or a list of verses.
        If content exceeds MAX_CHUNK_CHARS, splits cleanly and stitches into a single audio file.
        """
        if isinstance(text, list):
            verses = text
            full_text = " ".join(verses)
        else:
            full_text = text
            verses = None

        print(f"🔊 Calling ElevenLabs TTS API ({len(full_text)} chars)...")
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        if len(full_text) <= MAX_CHUNK_CHARS:
            audio_seg = self._convert_text_to_audio_segment(full_text)
        else:
            print(
                f"🔄 Text exceeds {MAX_CHUNK_CHARS} chars, synthesizing in parts and stitching...")
            if verses:
                mid_idx = len(verses) // 2
                part1_text = " ".join(verses[:mid_idx])
                part2_text = " ".join(verses[mid_idx:])
            else:
                # Fallback: split near middle on nearest period or whitespace
                mid = len(full_text) // 2
                split_idx = full_text.rfind(". ", 0, mid + 200)
                if split_idx == -1:
                    split_idx = full_text.rfind(" ", 0, mid + 200)
                split_idx = split_idx + 1 if split_idx != -1 else mid
                part1_text = full_text[:split_idx].strip()
                part2_text = full_text[split_idx:].strip()

            audio1 = self._convert_text_to_audio_segment(part1_text)
            audio2 = self._convert_text_to_audio_segment(part2_text)
            audio_seg = audio1 + audio2

        m4a_path = output_path if output_path.endswith(
            ".m4a") else output_path.replace(".mp3", ".m4a")
        try:
            audio_seg.export(m4a_path, format="mp4", codec="aac")
            print(f"✅ ElevenLabs audio saved as M4A: {m4a_path}")
            return m4a_path
        except Exception as e:
            print(f"⚠️ M4A export failed ({e}), saving as MP3")
            mp3_path = m4a_path.replace(".m4a", ".mp3")
            audio_seg.export(mp3_path, format="mp3")
            return mp3_path
