#!/usr/bin/env python3
"""
🚲 Tricycle Alignment - Batch Bible Audio Processing
Processes Bible chapters with ElevenLabs TTS and forced alignment
"""

import asyncio
import logging
from typing import Dict, List

from src.tricycle_processor import TricycleProcessor
from src.config import settings

# 📝 Step 5: Add logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('tricycle.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# 📋 Step 1: Batch Processing Configuration
DEFAULT_CONFIG = {
    "book": "john",
    "chapters": [3],
    "parallel_processing": True,
    "max_concurrent": 2,
    "skip_existing": False,
    "regenerate_existing_audio": False,
    "max_retries": 3,
    "retry_delay": 1.0,
    "retry_backoff_factor": 2.0,
    "retry_jitter": True,
    "quality_threshold": 0.8,
    "quality_check": True,
    # Fail chapters below threshold (vs just warn)
    "fail_on_low_quality": False,
    # Metrics to track
    "quality_metrics": ["confidence_avg", "word_count", "alignment_coverage"],
}


async def run_tricycle():
    """Main entry point for tricycle batch processing"""
    
    if not settings.elevenlabs_api_key:
        print("❌ ELEVENLABS_API_KEY not set in .env file")
        print("Please copy .env.example to .env and add your API key")
        return

    # 📝 Log startup information
    logger.info("=== TRICYCLE ALIGNMENT STARTING ===")
    logger.info(f"Configuration: {DEFAULT_CONFIG}")
    logger.info(
        f"ElevenLabs API Key: {'***' + settings.elevenlabs_api_key[-4:] if settings.elevenlabs_api_key else 'None'}")

    # Create and run processor
    processor = TricycleProcessor(DEFAULT_CONFIG)
    await processor.run_batch_processing()


if __name__ == "__main__":
    asyncio.run(run_tricycle())
