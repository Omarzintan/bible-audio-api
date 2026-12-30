"""
Pipeline configuration schema and loader for ElevenLabs Bible audio generation.
"""

import json
import os
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ElevenLabsVoiceSettings(BaseModel):
    stability: float = 0.5
    similarity_boost: float = 0.75
    style: Optional[float] = None
    use_speaker_boost: Optional[bool] = None


class GenerationConfig(BaseModel):
    # Bible Scope
    bible_version: str = "web"
    books: Optional[List[str]] = None
    start_book: Optional[str] = "gen"
    end_book: Optional[str] = "rev"
    single_chapter: Optional[int] = None

    # Voice & Identity
    voice_alias: str = "marcus"
    voice_id: Optional[str] = None
    model_id: str = "eleven_multilingual_v2"
    voice_settings: ElevenLabsVoiceSettings = Field(
        default_factory=ElevenLabsVoiceSettings)

    # Execution Controls
    concurrency_limit: int = 5
    skip_existing: bool = True
    force: bool = False
    realign_only: bool = False
    include_announcement: bool = True
    # "builtin" (free, via convert_with_timestamps) or "forced"
    alignment_mode: str = "builtin"
    upload_to_r2: bool = False
    min_quota_characters: Optional[int] = None

    # External Audio Ingestion (for realign_only / human recordings)
    audio_source_url: Optional[str] = None
    audio_bitrate: str = "96k"

    # Validation Thresholds
    wer_threshold: float = 0.02
    max_gap_ms: int = 600
    min_word_dur_ms: int = 20
    max_word_loss: Optional[float] = 2.5

    @classmethod
    def load_from_file(cls, config_path: str, overrides: Optional[Dict[str, Any]] = None) -> "GenerationConfig":
        """Load configuration from a JSON file and apply optional overrides."""
        if not os.path.exists(config_path):
            raise FileNotFoundError(f"Config file not found: {config_path}")

        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if overrides:
            for k, v in overrides.items():
                if v is not None:
                    data[k] = v

        return cls(**data)

    def get_bible_db_path(self, base_data_path: str = None) -> str:
        base = base_data_path or os.environ.get("BASE_DATA_PATH", "./data")
        return f"{base}/{self.bible_version}/bible.db"

    def get_timestamps_db_path(self, base_data_path: str = None) -> str:
        base = base_data_path or os.environ.get("BASE_DATA_PATH", "./data")
        return f"{base}/{self.bible_version}/{self.voice_alias}/audio_timestamps.db"

    def get_audio_rel_path(self, book_id: str, chapter_num: int, ext: str = "m4a") -> str:
        return f"m4a/{self.bible_version}/{self.voice_alias}/{book_id}/{book_id}_{chapter_num}.{ext}"

    def get_audio_full_path(self, book_id: str, chapter_num: int, base_audio_path: str = None, ext: str = "m4a") -> str:
        base = base_audio_path or os.environ.get(
            "AUDIO_STORAGE_PATH", "./audio")
        rel = self.get_audio_rel_path(book_id, chapter_num, ext)
        return os.path.join(base, rel)

    def get_r2_key(self, book_id: str, chapter_num: int, ext: str = "m4a") -> str:
        """R2 object key: audio/{version}/{voice_alias}/{book}/{filename}"""
        return f"audio/{self.bible_version}/{self.voice_alias}/{book_id}/{book_id}_{chapter_num}.{ext}"
