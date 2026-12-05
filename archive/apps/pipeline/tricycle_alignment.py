#!/usr/bin/env python3
"""
🚲 Tricycle Alignment - Core Bible Audio Processing
Core processing logic that can be imported and called from other scripts
"""

import asyncio
import logging
from typing import Dict, List

from src.tricycle_processor import TricycleProcessor
from src.tts.base import TTSBackend
from src.config import settings

# 📝 Step 5: Add logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 📋 Step 1: Batch Processing Configuration
DEFAULT_CONFIG = {
    "book": "john",
    "chapters": [6],
    "parallel_processing": True,
    "max_concurrent": 2,
    "skip_existing": False,
    "bible_version": "kjv",
    "regenerate_existing_audio": False,
    "max_retries": 3,
    "retry_delay": 1.0,
    "retry_backoff_factor": 2.0,
    "retry_jitter": True,
    "quality_threshold": 0.8,
    "quality_check": True,
    "fail_on_low_quality": False,
    "track_alignment_quality": True,
    "track_processing_time": True,
    "track_audio_quality": True,
    "save_alignment_data": True,
    "save_quality_metrics": True,
    "generate_progress_report": True,
    # Voice settings - only keep what's actually used
    "elevenlabs_voice_id": settings.elevenlabs_voice_id,
    # Audio settings - only keep what's actually used
    "audio_format": "m4a",
}


def _build_tts_backend(config: Dict) -> TTSBackend:
    """Instantiate the correct TTS backend from config."""
    backend_name = config.get("tts_backend", "elevenlabs")

    if backend_name == "kokoro":
        from src.tts.kokoro import KokoroTTS, DEFAULT_MODEL_PATH, DEFAULT_VOICES_PATH
        return KokoroTTS(
            voice=config.get("kokoro_voice", "bm_george"),
            speed=config.get("kokoro_speed", 0.85),
            lang=config.get("kokoro_lang", "en-us"),
            trim=config.get("kokoro_trim", False),
            model_path=config.get("kokoro_model_path", DEFAULT_MODEL_PATH),
            voices_path=config.get("kokoro_voices_path", DEFAULT_VOICES_PATH),
            keep_wav=config.get("kokoro_keep_wav", False),
        )

    if backend_name == "chatterbox":
        from src.tts.chatterbox import ChatterboxTTS
        return ChatterboxTTS(
            audio_prompt_path=config.get("chatterbox_audio_prompt_path", None),
            exaggeration=config.get("chatterbox_exaggeration", 0.5),
            cfg_weight=config.get("chatterbox_cfg_weight", 0.5),
            device=config.get("chatterbox_device", "cuda"),
            chunk_size=config.get("chatterbox_chunk_size", 120),
            use_turbo=config.get("chatterbox_use_turbo", False),
        )

    from src.tts.elevenlabs import ElevenLabsTTS
    return ElevenLabsTTS(
        voice_id=config.get(
            "elevenlabs_voice_id") or settings.elevenlabs_voice_id
    )


async def run_tricycle_with_config(config: Dict):
    """Run tricycle processing with custom configuration"""
    logger.info("=== TRICYCLE ALIGNMENT STARTING ===")
    logger.info(f"Configuration: {config}")

    tts_backend = _build_tts_backend(config)
    logger.info(f"TTS backend: {type(tts_backend).__name__}")

    processor = TricycleProcessor(config, tts_backend=tts_backend)
    await processor.run_batch_processing()


def run_with_config(config_overrides: Dict = None, run_id: str = None):
    """Run tricycle with custom config overrides and optional tracking"""
    import uuid

    # Generate run ID if provided
    if run_id:
        config_overrides = config_overrides or {}
        config_overrides['run_id'] = run_id

    # Merge config
    config = DEFAULT_CONFIG.copy()
    if config_overrides:
        config.update(config_overrides)

    print(f"🚀 Starting Tricycle Processing")
    print(f"📚 Book: {config['book']}")
    print(f"📖 Chapters: {config['chapters']}")
    print(f"📖 Version: {config.get('bible_version', 'kjv')}")

    try:
        asyncio.run(run_tricycle_with_config(config))
    except Exception as e:
        print(f"❌ Processing failed: {e}")
        raise


if __name__ == "__main__":
    # Direct execution - run with default config
    run_with_config()
