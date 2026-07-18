"""
Chatterbox Turbo TTS backend — GPU-based, supports voice cloning.

Requires:
    pip install chatterbox-tts==0.1.6 peft==0.18.0

Optional voice cloning:
    Pass audio_prompt_path to point at a reference WAV file.
    Without it, Chatterbox uses its default voice.
"""

import io
import os
import re

import torch
import torchaudio as ta
from chatterbox.tts_turbo import ChatterboxTurboTTS
from pydub import AudioSegment

from src.tts.base import TTSBackend


class ChatterboxTTS(TTSBackend):
    def __init__(
        self,
        audio_prompt_path: str = None,
        exaggeration: float = 0.5,
        cfg_weight: float = 0.5,
        device: str = "cuda",
        chunk_size: int = 120,
        use_turbo: bool = False,
    ):
        """
        Args:
            audio_prompt_path: Path to a reference WAV for voice cloning.
                               If None, uses Chatterbox default voice.
            exaggeration:      Emotion/expressiveness (0.0–1.0). Default 0.5.
            cfg_weight:        Pacing control (lower = faster). Default 0.5.
            device:            Torch device ("cuda" or "cpu").
            chunk_size:        Max chars per TTS chunk. Smaller = fewer hallucinations
                               but more seams. Default 120 (~1 sentence).
            use_turbo:         Use ChatterboxTurboTTS (faster, ignores exaggeration/cfg)
                               or ChatterboxTTS (slower, fully controllable). Default True.
        """
        self.audio_prompt_path = audio_prompt_path
        self.exaggeration = exaggeration
        self.cfg_weight = cfg_weight
        self.device = device
        self.use_turbo = use_turbo
        # smaller chunks prevent Turbo from looping/repeating sentences
        self.chunk_size = chunk_size

        if use_turbo:
            print(f"🔄 Loading ChatterboxTurbo model on {device}...")
            self.model = ChatterboxTurboTTS.from_pretrained(device=device)
            print("✅ ChatterboxTurbo model loaded.")
        else:
            from chatterbox.tts import ChatterboxTTS as ChatterboxFullTTS
            print(f"🔄 Loading Chatterbox (full) model on {device}...")
            self.model = ChatterboxFullTTS.from_pretrained(device=device)
            print("✅ Chatterbox (full) model loaded.")

    @staticmethod
    def _sanitize_text(text: str) -> str:
        """Normalize text for TTS to avoid mispronunciation.

        - All-caps words (2+ chars) are title-cased so the model pronounces
          them as words rather than spelling them out letter by letter.
          e.g. YAHWEH -> Yahweh, HOLY -> Holy
        """
        text = re.sub(r'\b([A-Z]{2,})\b', lambda m: m.group(1).title(), text)
        text = re.sub(r'  +', ' ', text)
        return text

    def _chunk_text(self, text: str) -> list:
        """Group sentences into chunks under chunk_size chars.
        Sentences within a chunk are joined with a newline so the model
        treats each period as a full stop rather than a comma-level pause.
        """
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())
        chunks, current = [], ""
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            if not current:
                current = sentence
            elif len(current) + 1 + len(sentence) <= self.chunk_size:
                current = current + "\n" + sentence  # newline = sentence-boundary cue
            else:
                chunks.append(current)
                current = sentence
        if current:
            chunks.append(current)
        return chunks or [text]

    def synthesize(self, text: str, output_path: str) -> str:
        """Generate audio with Chatterbox, save as M4A, return M4A path."""
        model_label = "ChatterboxTurbo" if self.use_turbo else "Chatterbox"
        print(
            f"🎙️  {model_label} TTS — "
            f"voice_clone={'yes' if self.audio_prompt_path else 'default'} "
            f"({len(text)} chars)..."
        )

        kwargs = {
            "exaggeration": self.exaggeration,
            "cfg_weight": self.cfg_weight,
        }
        if self.audio_prompt_path:
            if not os.path.exists(self.audio_prompt_path):
                raise FileNotFoundError(
                    f"Voice reference WAV not found: {self.audio_prompt_path}"
                )
            kwargs["audio_prompt_path"] = self.audio_prompt_path

        text = ChatterboxTTS._sanitize_text(text)
        chunks = self._chunk_text(text)
        print(f"📦 {len(chunks)} chunks")

        wav_parts = []
        for chunk in chunks:
            wav_parts.append(self.model.generate(chunk, **kwargs))

        wav = torch.cat(wav_parts, dim=-1)
        total_duration = wav.shape[-1] / self.model.sr
        print(f"🔍 duration={total_duration:.2f}s")

        # Write WAV to a temp buffer then convert to M4A
        wav_buffer = io.BytesIO()
        ta.save(wav_buffer, wav, self.model.sr, format="wav")
        wav_buffer.seek(0)

        m4a_path = output_path if output_path.endswith(".m4a") \
            else output_path.rsplit(".", 1)[0] + ".m4a"
        os.makedirs(os.path.dirname(m4a_path), exist_ok=True)

        try:
            AudioSegment.from_file(wav_buffer, format="wav").export(
                m4a_path, format="mp4", codec="aac"
            )
            print(f"✅ Saved: {m4a_path}")
            return m4a_path
        except Exception as e:
            # Fallback: save raw WAV
            wav_path = m4a_path.replace(".m4a", ".wav")
            wav_buffer.seek(0)
            with open(wav_path, "wb") as f:
                f.write(wav_buffer.read())
            print(f"⚠️  M4A conversion failed ({e}), saved WAV: {wav_path}")
            return wav_path
