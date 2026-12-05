"""
🚲 Tricycle Processor
Main batch processing engine for Bible audio synthesis and forced alignment
"""

import asyncio
import logging
import os
import re
from typing import Dict, List, Optional

from src.audio_synthesis import AudioSynthesis
from src.tts.base import TTSBackend
from src.tricycle_progress import ProgressTracker
from src.config import settings
from src.bible_ingestion import BibleIngestion
from src.config import settings

logger = logging.getLogger(__name__)


class TricycleProcessor:
    """🚲 Enhanced batch processor for Bible Chapters"""

    def __init__(self, config: Dict, tts_backend: TTSBackend = None):
        self.config = config
        self.audio_version = config.get(
            'bible_version', settings.bible_version)
        self.progress = ProgressTracker(len(config["chapters"]), config)
        self.synthesis = AudioSynthesis(
            tts_backend=tts_backend,
            version=self.audio_version,
            alignment_only=config.get("alignment_only", False),
            voice_alias=config.get("voice_alias", None),
            regenerate=config.get("regenerate_existing_audio", False))

    def _chapter_has_timestamps(self, book_id: str, chapter: int, expected_verse_count: int) -> bool:
        """Return True if all verses for a chapter already have timestamps in the DB."""
        try:
            from src.database import init_database, get_session, VerseTimestamp
            engine = init_database(
                self.audio_version, voice_alias=self.config.get("voice_alias"))
            session = get_session(engine)
            try:
                count = session.query(VerseTimestamp).filter(
                    VerseTimestamp.verse_ref.like(f"{book_id}.{chapter}.%")
                ).count()
                return count >= expected_verse_count
            finally:
                session.close()
        except Exception as e:
            logger.warning(
                f"Could not check DB timestamps for {book_id}.{chapter}: {e}")
            return False

    async def check_existing_chapters(self) -> List[int]:
        """Check which chapters are already processed (complete verse coverage)"""
        processed = []

        if self.config.get("skip_existing", False):
            book_id = self.config['book']

            if self.config.get("skip_alignment", False):
                # No timestamps are written when alignment is skipped — check M4A file instead
                print("🔍 Checking for existing M4A files...")
                for chapter_num in self.config["chapters"]:
                    relative_path = settings.get_audio_path(
                        book_id, chapter_num, "m4a", self.audio_version)
                    full_path = os.path.join(
                        settings.audio_storage_path, relative_path)
                    if os.path.exists(full_path):
                        processed.append(chapter_num)
                        print(f"✅ Chapter {chapter_num}: M4A exists, skipping")
                    else:
                        print(
                            f"🔄 Chapter {chapter_num}: no M4A found, will generate")
            else:
                print("🔍 Checking for existing chapters...")
                from src.database import init_database, get_session, VerseTimestamp

                engine = init_database(
                    self.audio_version, voice_alias=self.config.get("voice_alias"))
                session = get_session(engine)

                try:
                    # Get expected verse counts for all chapters in this book
                    from src.database import BibleIngestion
                    with BibleIngestion(settings.get_bible_db_path()) as bible:
                        expected_verses = {}
                        for chapter_num in self.config["chapters"]:
                            verses = bible.get_verses(book_id, chapter_num)
                            expected_verses[chapter_num] = len(verses)

                    # Check each chapter for complete coverage
                    for chapter_num in self.config["chapters"]:
                        expected_count = expected_verses[chapter_num]

                        missing_verses = []
                        for verse_num in range(1, expected_count + 1):
                            verse_ref = f"{book_id}.{chapter_num}.{verse_num}"
                            exists = session.query(VerseTimestamp).filter_by(
                                verse_ref=verse_ref).first()
                            if not exists:
                                missing_verses.append(verse_num)

                        if not missing_verses:
                            processed.append(chapter_num)
                            print(
                                f"✅ Chapter {chapter_num}: complete ({expected_count} verses)")
                        else:
                            print(
                                f"🔄 Chapter {chapter_num}: incomplete - missing {len(missing_verses)} verses")
                            if len(missing_verses) <= 5:
                                print(f"   Missing: {missing_verses}")

                except Exception as e:
                    print(f"❌ Error checking existing chapters: {e}")
                finally:
                    session.close()

        return processed

    async def run_batch_processing(self):
        """Run the complete batch processing pipeline"""

        print("🚲 Starting Tricycle Batch Processing...")
        print(f"📚 Book: {self.config['book']}")
        print(f"📖 Chapters: {self.config['chapters']}")
        print(f"🔄 Parallel Processing: {self.config['parallel_processing']}")
        print(f"⚡ Max Concurrency: {self.config['max_concurrent']}")

        # Load Bible text from database
        try:
            with BibleIngestion(version=self.config.get('bible_version', settings.bible_version)):
                # Get book ID from config
                book_id = self.config['book']
                if not book_id:
                    print(
                        f"❌ Could not find {self.config['book'].title()} book in Bible database")
                    return

                print(
                    f"🎯 Using {self.config['book'].title()} book ID: {book_id}")

        except Exception as e:
            print(f"❌ Error loading Bible text from database: {e}")
            print(
                f"💡 Try placing Bible database at: {settings.get_bible_db_path(self.config.get('bible_version', settings.bible_version))}")
            return

        # Check existing chapters if skip_existing is enabled
        chapters_to_process = self.config["chapters"].copy()
        if self.config["skip_existing"]:
            processed = await self.check_existing_chapters()
            chapters_to_process = [
                ch for ch in chapters_to_process if ch not in processed]
            print(f"⏭️  Skipping {len(processed)} already processed chapters")

            if not chapters_to_process:
                print("✅ All chapters already processed!")
                self.progress.print_final_summary()
                return

        print(
            f"🔄 Processing {len(chapters_to_process)} chapters: {chapters_to_process}")

        # Create audio directory
        os.makedirs(settings.audio_storage_path, exist_ok=True)

        # 🚀 Choose processing method
        if self.config["parallel_processing"]:
            await self._process_chapters_parallel(book_id, chapters_to_process, self.audio_version)
        else:
            await self._process_chapters_sequential(book_id, chapters_to_process, self.audio_version)

        # Print final summary
        self.progress.print_final_summary()

        print("\n🎉 Tricycle batch processing completed!")
        print("🔥 Test the API with: python src/api.py")
        print("📁 Audio files are already in M4A format in ./audio/")

    async def _process_chapters_sequential(self, book_id: str, chapters: List[int], version: str):
        """Process chapters sequentially (one at a time)"""
        from src.bible_ingestion import BibleIngestion

        with BibleIngestion(version=version) as ingestion:
            for chapter in chapters:
                await self.process_chapter(book_id, chapter, ingestion)

    async def _process_chapters_parallel(self, book_id: str, chapters: List[int], version: str):
        """Process chapters in parallel with concurrency control"""
        from src.bible_ingestion import BibleIngestion

        # Create semaphore for concurrency control
        semaphore = asyncio.Semaphore(self.config["max_concurrent"])

        async def process_with_semaphore(chapter: int):
            async with semaphore:
                # We need to create a new ingestion instance for each parallel task
                with BibleIngestion(version=version) as ingestion:
                    return await self.process_chapter(book_id, chapter, ingestion)

        # Create tasks for all chapters
        tasks = [process_with_semaphore(chapter) for chapter in chapters]

        # Wait for all tasks to complete
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Handle any exceptions that occurred
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                chapter = chapters[i]
                logger.error(
                    f"Chapter {chapter} failed with exception: {result}")
                self.progress.fail_chapter(chapter, str(result), retry=False)

    async def process_chapter(self, book_id: str, chapter: int, ingestion) -> Dict:
        """Process a single chapter with retry logic"""
        max_retries = self.config["max_retries"]
        base_delay = self.config["retry_delay"]
        backoff_factor = self.config["retry_backoff_factor"]
        jitter = self.config["retry_jitter"]

        # Get chapter verses
        try:
            metadata = ingestion.get_chapter_metadata(book_id, chapter)
            verses = metadata["verses"]
            book_title = metadata.get("book_title")
        except Exception as e:
            error_msg = f"Failed to load chapter {chapter}: {e}"
            logger.error(error_msg)
            self.progress.fail_chapter(chapter, error_msg)
            raise

        # Retry loop
        for attempt in range(max_retries + 1):
            try:
                if attempt > 0:
                    # Calculate delay with exponential backoff and jitter
                    delay = base_delay * (backoff_factor ** (attempt - 1))
                    if jitter:
                        import random
                        # 50-100% of delay
                        delay *= (0.5 + random.random() * 0.5)

                    print(
                        f"🔄 Chapter {chapter}: Retry attempt {attempt}/{max_retries} after {delay:.1f}s delay")
                    await asyncio.sleep(delay)

                # Start/restart chapter processing
                if attempt == 0:
                    self.progress.start_chapter(chapter)

                # 🚀 Step 1: Synthesizing
                self.progress.update_chapter_progress(
                    chapter, "synthesizing", "Checking audio file...")

                # Check for existing audio files
                audio_path = self.synthesis.get_full_audio_path(
                    book_id, chapter, "m4a")
                mp3_path = self.synthesis.get_full_audio_path(
                    book_id, chapter, "mp3")

                audio_exists = os.path.exists(
                    audio_path) or os.path.exists(mp3_path)
                regenerate = self.config.get(
                    'regenerate_existing_audio', False)

                if audio_exists and not regenerate:
                    # Audio already exists - skip synthesis
                    logger.info(
                        f"Audio already exists for chapter {chapter}, skipping synthesis")

                    # Use existing audio file
                    if os.path.exists(audio_path):
                        result_audio_path = audio_path
                    else:
                        result_audio_path = mp3_path

                    result = {
                        "book_id": book_id,
                        "chapter_num": chapter,
                        "verse_count": len(verses),
                        "audio_path": result_audio_path,
                        "verse_timestamps": [],
                        "word_timestamps": [],
                        "alignment_data": None
                    }

                else:
                    # Generate new audio
                    logger.info(
                        f"Generating new audio for chapter {chapter}")
                    self.progress.update_chapter_progress(
                        chapter, "synthesizing", "Generating audio...")

                    result = await self.synthesis.generate_chapter_audio_async(book_id, chapter, verses, book_name=book_title)

                # Step 2: Get forced alignment (or skip it)
                if self.config.get("skip_alignment", False):
                    logger.info(
                        f"⏭️  Skipping alignment for chapter {chapter} — no timestamps written")
                    result['verse_timestamps'] = []
                    result['word_timestamps'] = []
                    word_count = 0
                    confidence_avg = 1.0
                elif not self.config.get("force_realignment", False) and self._chapter_has_timestamps(book_id, chapter, len(verses)):
                    logger.info(
                        f"⏭️  Chapter {chapter}: timestamps already in DB, skipping alignment")
                    result['verse_timestamps'] = []
                    result['word_timestamps'] = []
                    word_count = len(verses)
                    confidence_avg = 1.0
                else:
                    self.progress.update_chapter_progress(
                        chapter, "aligning", "Getting forced alignment...")

                    try:
                        # Create full text for alignment
                        full_text = " ".join(verses)

                        # Get real alignment data using the audio file(s)
                        if result.get('segments', 1) == 1:
                            # Single segment - normal flow
                            alignment_data = await self.synthesis.get_forced_alignment(
                                result['audio_path'], full_text)

                            if alignment_data and "words" in alignment_data:
                                logger.info(
                                    f"✅ Got forced alignment for chapter {chapter}: {len(alignment_data['words'])} words")

                                # Create aligned timestamps from forced alignment
                                timestamps_data = self.synthesis.map_alignment_to_timestamps(
                                    book_id, chapter, verses, result['audio_path'], alignment_data)

                                # Save timestamps to database
                                self.synthesis.save_timestamps_to_database(
                                    timestamps_data)

                                # Update result with real alignment data
                                result['alignment_data'] = alignment_data
                                result['verse_timestamps'] = timestamps_data["verse_timestamps"]
                                result['word_timestamps'] = timestamps_data["word_timestamps"]
                            else:
                                logger.warning(
                                    f"⚠️ No alignment data returned for chapter {chapter}")
                                word_count = 0
                                confidence_avg = 0.0
                        else:
                            # Multiple segments - process each segment separately
                            logger.info(
                                f"🔄 Processing {result['segments']} segments for chapter {chapter}")

                            all_verse_timestamps = []
                            all_word_timestamps = []
                            segment_losses = []

                            for segment in result['segment_info']:
                                segment_text = " ".join(segment['verses'])
                                logger.info(
                                    f"🎤 Aligning segment {segment['segment_num']}: verses {segment['start_verse']}-{segment['end_verse']}")

                                # Get forced alignment for this segment
                                segment_alignment = await self.synthesis.get_forced_alignment(
                                    segment['audio_path'], segment_text)

                                if segment_alignment and "words" in segment_alignment:
                                    logger.info(
                                        f"✅ Got forced alignment for segment {segment['segment_num']}: {len(segment_alignment['words'])} words")

                                    # Collect loss for this segment
                                    segment_loss = segment_alignment.get(
                                        'loss', 0.0)
                                    segment_losses.append(segment_loss)

                                    # Create aligned timestamps for this segment
                                    segment_timestamps = self.synthesis.map_alignment_to_timestamps(
                                        book_id, chapter, segment['verses'], segment['audio_path'], segment_alignment,
                                        segment['segment_num'], segment['start_verse'], segment['end_verse'])

                                    # Save segment timestamps to database
                                    self.synthesis.save_timestamps_to_database(
                                        segment_timestamps)

                                    # Collect all timestamps
                                    all_verse_timestamps.extend(
                                        segment_timestamps["verse_timestamps"])
                                    all_word_timestamps.extend(
                                        segment_timestamps["word_timestamps"])
                                else:
                                    logger.warning(
                                        f"❌ Failed to get alignment for segment {segment['segment_num']}")

                            # Update result with combined alignment data
                            result['alignment_data'] = {
                                "segments": result['segments'],
                                "processed": True,
                                "segment_losses": segment_losses,
                                "total_loss": sum(segment_losses)
                            }
                            result['verse_timestamps'] = all_verse_timestamps
                            result['word_timestamps'] = all_word_timestamps

                        # Calculate metrics (works for both single and multi-segment)
                        word_count = len(result.get('word_timestamps', []))

                        # Calculate confidence from loss (lower loss = higher confidence)
                        if result.get('segments', 1) == 1:
                            # Single segment - use alignment_data loss
                            loss = result.get('alignment_data',
                                              {}).get('loss', 0.0)
                        else:
                            # Multi-segment - use total loss from all segments
                            loss = result.get('alignment_data', {}).get(
                                'total_loss', 0.1)

                        # Convert loss to confidence score (1.0 - loss gives us confidence)
                        # Clamp between 0 and 1
                        confidence_avg = max(0.0, min(1.0, 1.0 - loss))

                    except Exception as e:
                        logger.error(
                            f"❌ Forced alignment failed for chapter {chapter}: {e}")
                        # Continue with dummy timestamps if alignment fails
                        word_count = 0
                        confidence_avg = 0.0

                # Extract stats (data is already saved in previous steps)
                verse_timestamps = result.get('verse_timestamps', [])

                if verse_timestamps and len(verse_timestamps) >= 2:
                    duration_ms = verse_timestamps[-1]['end_ms'] - \
                        verse_timestamps[0]['start_ms']
                else:
                    duration_ms = 0

                # 📊 Step 5: Calculate additional quality metrics
                alignment_coverage = 0.0
                alignment_data = result.get('alignment_data')
                word_timestamps = result.get('word_timestamps', [])

                # Calculate alignment coverage using actual word timestamps (like test script)
                if alignment_data and isinstance(alignment_data, dict) and alignment_data.get('words'):
                    aligned_words = len(alignment_data['words'])
                    # More accurate word count using actual word timestamps
                    if word_timestamps:
                        total_words = len(word_timestamps)
                    else:
                        # Fallback to text-based counting
                        total_words = sum(
                            len(re.findall(r'\b\w+\b', verse)) for verse in verses)

                    alignment_coverage = aligned_words / total_words if total_words > 0 else 0.0
                elif word_timestamps:
                    # Use word timestamps if available
                    total_words = len(word_timestamps)
                    aligned_words = total_words  # All words are aligned
                    alignment_coverage = 1.0

                # Handle audio_path for both single and multi-segment chapters
                if result.get('segments', 1) == 1:
                    audio_path = result['audio_path']
                else:
                    # For multi-segment, use first segment's path or descriptive text
                    if result.get('segment_info') and len(result['segment_info']) > 0:
                        audio_path = f"Multiple segments: {result['segment_info'][0]['audio_path']} + {result['segments']-1} more"
                    else:
                        audio_path = f"Multiple segments ({result['segments']} files)"

                stats = {
                    "word_count": word_count,
                    "duration_ms": duration_ms,
                    "audio_path": audio_path,
                    "confidence_avg": confidence_avg,
                    "alignment_coverage": alignment_coverage  # 📊 Step 5: Additional metric
                }

                # 📊 Step 5: Record quality metrics (complete like test script)
                quality_metrics = {
                    "confidence_avg": confidence_avg,
                    "word_count": word_count,
                    "alignment_coverage": alignment_coverage,
                    "duration_ms": duration_ms,
                    "verse_count": len(result['verse_timestamps']),
                    "word_timestamps_count": len(result.get('word_timestamps', [])),
                    "has_alignment_data": result.get('alignment_data') is not None
                }
                self.progress.record_quality_metrics(chapter, quality_metrics)

                # Success! Complete the chapter
                self.progress.complete_chapter(chapter, stats)
                return result

            except Exception as e:
                error_msg = str(e)

                # Determine if error is retryable
                retryable = self._is_retryable_error(error_msg)

                if attempt < max_retries and retryable:
                    self.progress.fail_chapter(chapter, error_msg, retry=True)
                    logger.warning(
                        f"Chapter {chapter} failed (attempt {attempt}), retrying: {error_msg}")
                    continue
                else:
                    self.progress.fail_chapter(chapter, error_msg, retry=False)
                    logger.error(
                        f"Chapter {chapter} failed permanently: {error_msg}")
                    raise

    def _is_retryable_error(self, error_msg: str) -> bool:
        """Determine if an error is retryable"""
        retryable_patterns = [
            "timeout", "connection", "network", "rate limit",
            "temporary", "unavailable", "overloaded"
        ]

        error_lower = error_msg.lower()
        return any(pattern in error_lower for pattern in retryable_patterns)
