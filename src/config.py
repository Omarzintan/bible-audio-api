import os

from pydantic_settings import BaseSettings
from typing import Optional

# Voice ID to readable alias mapping
VOICE_ALIASES = {
    "AeRdCCKzvd23BpJoofzx": "default",
    "C9fbwSpEaejywLWx722Z": "marcus",
}


class Settings(BaseSettings):
    """🔧 Application settings using Pydantic"""

    # ElevenLabs Configuration
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""

    # Authentication
    firebase_project_id: str = ""
    firebase_project_id_2: str = ""
    api_secret_key: str = ""

    # Bible Configuration
    bible_version: str = "kjv"  # Bible translation version
    bible_db_path: str = "./data"  # Base path for Bible databases
    # Override via env var in remote environments
    audio_storage_path: str = "./audio"
    # Override via env var in remote environments
    base_data_path: str = "./data"
    max_concurrent_requests: int = 5
    whisper_model_size: str = "base"
    wer_threshold: float = 0.05

    def get_voice_alias(self) -> str:
        """Get readable voice alias from voice ID"""
        return VOICE_ALIASES.get(self.elevenlabs_voice_id, self.elevenlabs_voice_id)

    def get_bible_db_path(self, version: str = None) -> str:
        """Get path to Bible text database for specific version"""
        if version is None:
            version = self.bible_version
        base = os.environ.get("BASE_DATA_PATH", self.base_data_path)
        return f"{base}/{version}/bible.db"

    def get_database_path(self, version: str = None, voice_alias: str = None) -> str:
        """Generate structured database path based on version and voice alias"""
        if version is None:
            version = self.bible_version
        if voice_alias is None:
            voice_alias = self.get_voice_alias()
        base = os.environ.get("BASE_DATA_PATH", self.base_data_path)
        return f"sqlite:///{base}/{version}/{voice_alias}/audio_timestamps.db"

    def get_audio_path(self, book_id: str, chapter_num: int, format: str = "m4a", version: str = None) -> str:
        """Generate structured audio file path (relative to base_audio_path)"""
        if version is None:
            version = self.bible_version
        voice_alias = self.get_voice_alias()
        filename = f"{book_id}_{chapter_num}.{format}"
        base_audio = os.environ.get(
            "AUDIO_STORAGE_PATH", self.audio_storage_path)
        return f"{format}/{version}/{voice_alias}/{book_id}/{filename}"

    class Config:
        env_file = ".env"
        extra = "ignore"


# Create settings instance - this will work even if env vars are missing
settings = Settings()
