from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    elevenlabs_api_key: str
    elevenlabs_voice_id: str = "premade-voice-id"  # Default for pilot
    database_url: str = "sqlite:///./data/bible_audio.db"
    audio_storage_path: str = "./audio"
    max_concurrent_requests: int = 5
    whisper_model_size: str = "base"
    wer_threshold: float = 0.05
    
    class Config:
        env_file = ".env"

settings = Settings()
