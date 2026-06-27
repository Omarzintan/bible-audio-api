"""
Audio synthesis orchestrator.

Uses a pluggable TTSBackend for audio generation and the forced_alignment
module for timestamp extraction. Swap the backend without touching this file.
"""

from src.database import init_database, get_session, VerseTimestamp
from src.database import save_word_timestamps
import asyncio
import os
import sys
from typing import Dict, List, Optional
from concurrent.futures import ThreadPoolExecutor

from src.config import settings
from src.tts.base import TTSBackend
from src.tts.elevenlabs import ElevenLabsTTS
import src.forced_alignment as fa

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class AudioSynthesis:
    """🔊 Audio synthesis orchestrator — TTS backend is swappable."""

    def __init__(self, tts_backend: TTSBackend = None, version: str = None, alignment_only: bool = False, voice_alias: str = None, regenerate: bool = False):
        self.tts = tts_backend or ElevenLabsTTS()
        self.version = version or settings.bible_version
        self.alignment_only = alignment_only
        self.regenerate = regenerate
        self._voice_alias = voice_alias  # explicit override; falls back to settings

    def _get_voice_alias(self) -> str:
        """Return the effective voice alias (explicit override or settings default)."""
        return self._voice_alias if self._voice_alias is not None else settings.get_voice_alias()

    def get_audio_path(self, book_id: str, chapter_num: int, format: str = "m4a", version: str = None,
                       segment_num: int = None, start_verse: int = None, end_verse: int = None) -> str:
        """Generate structured audio file path"""
        resolved_version = version or self.version or settings.bible_version
        voice_alias = self._get_voice_alias()
        if segment_num and start_verse and end_verse:
            filename = f"{book_id}_{chapter_num}_part{segment_num}_v{start_verse}-{end_verse}.{format}"
            return f"{format}/{resolved_version}/{voice_alias}/{book_id}/{filename}"
        else:
            filename = f"{book_id}_{chapter_num}.{format}"
            return f"{format}/{resolved_version}/{voice_alias}/{book_id}/{filename}"

    def get_full_audio_path(self, book_id: str, chapter_num: int, format: str = "m4a", segment_num: int = None, start_verse: int = None, end_verse: int = None, version: str = None) -> str:
        """Generate full audio file path including storage directory"""
        relative_path = self.get_audio_path(
            book_id, chapter_num, format, version or self.version, segment_num, start_verse, end_verse)
        return f"{settings.audio_storage_path}/{relative_path}"

    def generate_chapter_audio(self, book_id: str, chapter_num: int, verses: List[str], segment_num: int = None, start_verse: int = None, end_verse: int = None, book_name: str = None) -> Dict:
        """Generate audio for a chapter via the configured TTS backend. Blocking."""
        if segment_num:
            print(
                f"🎤 Starting synthesis for {book_id} chapter {chapter_num} segment {segment_num} (verses {start_verse}-{end_verse})")
        else:
            print(f"🎤 Starting synthesis for {book_id} chapter {chapter_num}")

        # Check if audio already exists (MP3 = ElevenLabs path, M4A = Kokoro path)
        audio_path = self.get_full_audio_path(
            book_id, chapter_num, "mp3", segment_num, start_verse, end_verse)
        m4a_path = self.get_full_audio_path(
            book_id, chapter_num, "m4a", segment_num, start_verse, end_verse)

        if self.alignment_only:
            if os.path.exists(m4a_path):
                print(
                    f"🔗 Alignment-only: using existing M4A for {book_id} chapter {chapter_num}")
                audio_path = m4a_path
            elif os.path.exists(audio_path):
                print(
                    f"🔗 Alignment-only: using existing MP3 for {book_id} chapter {chapter_num}")
            else:
                raise FileNotFoundError(
                    f"Alignment-only mode requires existing audio but none found for {book_id} chapter {chapter_num}. "
                    f"Expected: {m4a_path}")
            return {
                "book_id": book_id,
                "chapter_num": chapter_num,
                "verse_count": len(verses),
                "audio_path": audio_path,
                "segments": 1,
                "segment_info": [{
                    "segment_num": segment_num or 1,
                    "start_verse": start_verse or 1,
                    "end_verse": end_verse or len(verses),
                    "audio_path": audio_path,
                    "verses": verses,
                }]
            }

        if not self.regenerate and (os.path.exists(audio_path) or os.path.exists(m4a_path)):
            audio_path = audio_path if os.path.exists(audio_path) else m4a_path
            print(
                f"✅ Audio already exists for {book_id} chapter {chapter_num}, skipping synthesis")

            # Use segment_num for segments, otherwise 1 for normal chapters
            actual_segment_num = segment_num if segment_num else 1
            actual_start_verse = start_verse if start_verse else 1
            actual_end_verse = end_verse if end_verse else len(verses)

            return {
                "book_id": book_id,
                "chapter_num": chapter_num,
                "verse_count": len(verses),
                "audio_path": audio_path,
                "segments": 1,  # Single segment (this specific segment)
                "segment_info": [{
                    "segment_num": actual_segment_num,
                    "start_verse": actual_start_verse,
                    "end_verse": actual_end_verse,
                    "audio_path": audio_path,
                    "verses": verses
                }]
            }

        announcement = f"{book_name}, Chapter {chapter_num}." if book_name else None
        full_text = " ".join(verses)
        if announcement:
            full_text = announcement + " " + full_text
        print(f"📝 Text length: {len(full_text)} characters")

        # Check if chapter is too long and needs splitting (only for non-segment calls)
        if not segment_num and len(full_text) > 10000:
            print(
                f"🔄 Chapter too long ({len(full_text)} chars), splitting into segments...")
            return self._synthesize_long_chapter(book_id, chapter_num, verses)

        # Generate audio via the pluggable TTS backend
        m4a_path = self.get_full_audio_path(
            book_id, chapter_num, "m4a", segment_num, start_verse, end_verse)
        os.makedirs(os.path.dirname(m4a_path), exist_ok=True)
        m4a_path = self.tts.synthesize(full_text, m4a_path)

        return {
            "book_id": book_id,
            "chapter_num": chapter_num,
            "verse_count": len(verses),
            "audio_path": m4a_path,
            "segments": 1,
            "segment_info": [{
                "segment_num": 1,
                "start_verse": 1,
                "end_verse": len(verses),
                "audio_path": m4a_path,
                "verses": verses
            }]
        }

    async def generate_chapter_audio_async(self, book_id: str, chapter_num: int, verses: List[str], book_name: str = None) -> Dict:
        """Async wrapper: run generate_chapter_audio in a thread pool."""
        loop = asyncio.get_event_loop()
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = await loop.run_in_executor(
                executor, self._generate_chapter_audio_sync, book_id, chapter_num, verses, book_name
            )
        return result

    def _generate_chapter_audio_sync(self, book_id: str, chapter_num: int, verses: List[str], book_name: str = None) -> Dict:
        """Blocking entry point used by the thread pool executor."""
        return self.generate_chapter_audio(book_id, chapter_num, verses, book_name=book_name)

    async def get_forced_alignment(self, audio_path: str, text: str) -> Dict:
        """Get word-level alignment for any audio file. Delegates to forced_alignment module."""
        return await fa.get_forced_alignment(audio_path, text)

    def map_alignment_to_timestamps(
            self, book_id: str, chapter_num: int, verses: List[str], audio_file: str, alignment_data: dict,
            segment_num: int = None, start_verse: int = None, end_verse: int = None):
        """Map forced alignment data to verse/word timestamps. Delegates to forced_alignment module."""

        relative_audio_path = self.get_audio_path(
            book_id, chapter_num, "m4a", self.version, segment_num, start_verse, end_verse)

        if not alignment_data or "words" not in alignment_data:
            print("⚠️ No alignment data available, skipping timestamps")
            return {"verse_timestamps": [], "word_timestamps": []}

        return fa.create_verse_timestamps(
            alignment_data=alignment_data,
            verses=verses,
            book_id=book_id,
            chapter_num=chapter_num,
            relative_audio_path=relative_audio_path,
            start_verse=start_verse,
        )

    def save_timestamps_to_database(self, timestamps_data: dict):
        """Save both verse and word timestamps to database using SQLAlchemy"""

        # Initialize database - use version-specific path
        engine = init_database(
            self.version, voice_alias=self._get_voice_alias() or None)
        session = get_session(engine)

        try:
            # Save verse timestamps with proper merge handling
            for verse_data in timestamps_data["verse_timestamps"]:
                verse_ref = verse_data["verse_ref"]

                # Check if record already exists by verse_ref
                existing = session.query(VerseTimestamp).filter_by(
                    verse_ref=verse_ref).first()

                if existing:
                    # Update existing record
                    existing.file_path = verse_data["file_path"]
                    existing.start_ms = verse_data["start_ms"]
                    existing.end_ms = verse_data["end_ms"]
                    existing.qa_status = verse_data.get("qa_status", "passed")
                    verse_timestamp = existing
                else:
                    # Create new record
                    verse_timestamp = VerseTimestamp(
                        verse_ref=verse_data["verse_ref"],
                        file_path=verse_data["file_path"],
                        start_ms=verse_data["start_ms"],
                        end_ms=verse_data["end_ms"],
                        qa_status=verse_data.get("qa_status", "passed")
                    )
                    session.add(verse_timestamp)

                # Save word timestamps for this verse
                if "words" in verse_data:
                    save_word_timestamps(
                        session, verse_data["verse_ref"], verse_data["words"])

            session.commit()
            print(
                f"✅ Saved {timestamps_data['total_verses']} verses and {timestamps_data['total_words']} words to database")

        except Exception as e:
            session.rollback()
            print(f"❌ Error saving timestamps to database: {e}")
            raise
        finally:
            session.close()

    def _synthesize_long_chapter(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Synthesize a long chapter by splitting it into segments.
        Handles chapters that exceed the 10,000 character limit.
        """
        print(
            f"🔄 Processing long chapter {book_id} {chapter_num} with {len(verses)} verses")

        # Find split point (50% verse count)
        split_point = len(verses) // 2
        segment1_verses = verses[:split_point]
        segment2_verses = verses[split_point:]

        print(f"📋 Splitting at verse {split_point + 1}:")
        print(
            f"   Segment 1: verses 1-{split_point} ({len(segment1_verses)} verses)")
        print(
            f"   Segment 2: verses {split_point + 1}-{len(verses)} ({len(segment2_verses)} verses)")

        # Check if segments are still too long (fallback to 3 segments)
        segment1_text = " ".join(segment1_verses)
        segment2_text = " ".join(segment2_verses)

        if len(segment1_text) > 10000 or len(segment2_text) > 10000:
            print(f"⚠️  Segments still too long, falling back to 3-segment split")
            return self._synthesize_long_chapter_in_three_segments(book_id, chapter_num, verses)

        # Process both segments using the main synthesis method
        print("🎤 Processing segment 1...")
        segment1_result = self.generate_chapter_audio(
            book_id, chapter_num, segment1_verses, 1, 1, split_point)

        print("🎤 Processing segment 2...")
        segment2_result = self.generate_chapter_audio(
            book_id, chapter_num, segment2_verses, 2, split_point + 1, len(verses))

        return {
            "book_id": book_id,
            "chapter_num": chapter_num,
            "verse_count": len(verses),
            "segments": 2,
            "segment_info": [
                {
                    "segment_num": 1,
                    "start_verse": 1,
                    "end_verse": split_point,
                    "verses": segment1_verses,
                    "audio_path": segment1_result["segment_info"][0]["audio_path"]
                },
                {
                    "segment_num": 2,
                    "start_verse": split_point + 1,
                    "end_verse": len(verses),
                    "verses": segment2_verses,
                    "audio_path": segment2_result["segment_info"][0]["audio_path"]
                }
            ]
        }

    def _synthesize_long_chapter_in_three_segments(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Fallback method for extremely long chapters - split into 3 segments.
        """
        print(f"🔄 Splitting into 3 segments for {book_id} {chapter_num}")

        # Find split points (roughly 1/3 each)
        split1 = len(verses) // 3
        split2 = (len(verses) * 2) // 3

        segment1_verses = verses[:split1]
        segment2_verses = verses[split1:split2]
        segment3_verses = verses[split2:]

        print(f"📋 3-segment split:")
        print(
            f"   Segment 1: verses 1-{split1} ({len(segment1_verses)} verses)")
        print(
            f"   Segment 2: verses {split1 + 1}-{split2} ({len(segment2_verses)} verses)")
        print(
            f"   Segment 3: verses {split2 + 1}-{len(verses)} ({len(segment3_verses)} verses)")

        # Process all three segments using the main synthesis method
        segment1_result = self.generate_chapter_audio(
            book_id, chapter_num, segment1_verses, 1, 1, split1)
        segment2_result = self.generate_chapter_audio(
            book_id, chapter_num, segment2_verses, 2, split1 + 1, split2)
        segment3_result = self.generate_chapter_audio(
            book_id, chapter_num, segment3_verses, 3, split2 + 1, len(verses))

        return {
            "book_id": book_id,
            "chapter_num": chapter_num,
            "verse_count": len(verses),
            "segments": 3,
            "segment_info": [
                {
                    "segment_num": 1,
                    "start_verse": 1,
                    "end_verse": split1,
                    "verses": segment1_verses,
                    "audio_path": segment1_result["segment_info"][0]["audio_path"]
                },
                {
                    "segment_num": 2,
                    "start_verse": split1 + 1,
                    "end_verse": split2,
                    "verses": segment2_verses,
                    "audio_path": segment2_result["segment_info"][0]["audio_path"]
                },
                {
                    "segment_num": 3,
                    "start_verse": split2 + 1,
                    "end_verse": len(verses),
                    "verses": segment3_verses,
                    "audio_path": segment3_result["segment_info"][0]["audio_path"]
                }
            ]
        }
