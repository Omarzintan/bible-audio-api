"""
ElevenLabs TTS backend with support for audio-only and audio-with-timestamps synthesis.
"""

import base64
import io
import os
from typing import Any, Dict, List, Optional, Tuple, Union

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

    @staticmethod
    def _character_alignment_to_words(alignment) -> List[Dict[str, Any]]:
        """Group character-level timestamps into word-level timestamps."""
        if not alignment:
            return []

        chars = getattr(alignment, "characters", [])
        starts = getattr(alignment, "character_start_times_seconds", [])
        ends = getattr(alignment, "character_end_times_seconds", [])

        words: List[Dict[str, Any]] = []
        curr_word = ""
        w_start = None
        w_end = None

        for c, s, e in zip(chars, starts, ends):
            if c.isspace():
                if curr_word:
                    words.append(
                        {"text": curr_word, "start": w_start, "end": w_end})
                    curr_word = ""
                    w_start = None
                    w_end = None
            else:
                if w_start is None:
                    w_start = s
                w_end = e
                curr_word += c

        if curr_word:
            words.append({"text": curr_word, "start": w_start, "end": w_end})

        return words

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

    def _convert_text_with_timestamps(self, text: str) -> Tuple[AudioSegment, List[Dict[str, Any]]]:
        """Call ElevenLabs convert_with_timestamps API and return (AudioSegment, word_list)."""
        kwargs = {
            "text": text,
            "voice_id": self.voice_id,
            "model_id": self.model_id,
            "output_format": "mp3_44100_128",
        }
        if self.voice_settings is not None:
            kwargs["voice_settings"] = self.voice_settings

        resp = self.client.text_to_speech.convert_with_timestamps(**kwargs)
        audio_bytes = base64.b64decode(resp.audio_base_64)
        audio_seg = AudioSegment.from_mp3(io.BytesIO(audio_bytes))

        words = self._character_alignment_to_words(resp.alignment)
        return audio_seg, words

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

    def synthesize_with_timestamps(
        self, text: Union[str, List[str]], output_path: str
    ) -> Tuple[str, Dict[str, Any]]:
        """
        Generate audio via ElevenLabs convert_with_timestamps in a single pass.
        Returns (m4a_path, {"words": word_list}).
        Costs 0 extra credits for timestamps.
        """
        if isinstance(text, list):
            verses = text
            full_text = " ".join(verses)
        else:
            full_text = text
            verses = None

        print(
            f"🔊 Calling ElevenLabs convert_with_timestamps ({len(full_text)} chars)...")
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        if len(full_text) <= MAX_CHUNK_CHARS:
            audio_seg, words = self._convert_text_with_timestamps(full_text)
        else:
            print(
                f"🔄 Text exceeds {MAX_CHUNK_CHARS} chars, synthesizing with timestamps in parts...")
            if verses:
                mid_idx = len(verses) // 2
                part1_text = " ".join(verses[:mid_idx])
                part2_text = " ".join(verses[mid_idx:])
            else:
                mid = len(full_text) // 2
                split_idx = full_text.rfind(". ", 0, mid + 200)
                if split_idx == -1:
                    split_idx = full_text.rfind(" ", 0, mid + 200)
                split_idx = split_idx + 1 if split_idx != -1 else mid
                part1_text = full_text[:split_idx].strip()
                part2_text = full_text[split_idx:].strip()

            audio1, words1 = self._convert_text_with_timestamps(part1_text)
            audio2, words2 = self._convert_text_with_timestamps(part2_text)

            offset_sec = len(audio1) / 1000.0
            shifted_words2 = [
                {
                    "text": w["text"],
                    "start": round(w["start"] + offset_sec, 3),
                    "end": round(w["end"] + offset_sec, 3),
                }
                for w in words2
            ]

            audio_seg = audio1 + audio2
            words = words1 + shifted_words2

        m4a_path = output_path if output_path.endswith(
            ".m4a") else output_path.replace(".mp3", ".m4a")
        audio_seg.export(m4a_path, format="mp4", codec="aac")
        print(
            f"✅ ElevenLabs audio saved: {m4a_path} with {len(words)} word timestamps")

        return m4a_path, {"words": words}
