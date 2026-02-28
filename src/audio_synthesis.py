"""
Audio Synthesis with ElevenLabs API - Simple version.
Uses standard API calls, no alignment. Forced alignment will be added separately.
"""

from typing import List, Dict
from elevenlabs import ElevenLabs

from src.config import settings
from src.database import init_database, get_session, VerseTimestamp


class AudioSynthesis:
    def __init__(self):
        self.client = ElevenLabs(api_key=settings.elevenlabs_api_key)
        self.voice_id = settings.elevenlabs_voice_id

    async def synthesize_chapter_with_alignment(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Synthesize a chapter using standard ElevenLabs API (no alignment).
        We'll use forced alignment separately for timestamps.
        """
        full_text = " ".join(verses)

        # Generate audio using standard ElevenLabs API
        audio = self.client.text_to_speech.convert(
            text=full_text,
            voice_id=self.voice_id,
            model_id="eleven_multilingual_v2",
            output_format="mp3_44100_128"
        )

        # Save audio file (ElevenLabs returns Iterator[bytes])
        audio_path = f"./audio/{book_id}_{chapter_num}.mp3"
        with open(audio_path, "wb") as f:
            for chunk in audio:
                f.write(chunk)

        print(f"✅ Audio saved to: {audio_path}")

        # For now, return dummy timestamps - we'll replace with forced alignment later
        verse_timestamps = self._create_dummy_timestamps(
            book_id, chapter_num, verses, audio_path)

        # Save timestamps to database
        self.save_timestamps_to_db(verse_timestamps)

        return {
            "book_id": book_id,
            "chapter_num": chapter_num,
            "verse_count": len(verses),
            "audio_path": audio_path,
            "verse_timestamps": verse_timestamps,
            "alignment_data": None  # No alignment data with standard API
        }

    def _create_dummy_timestamps(self, book_id: str, chapter_num: int, verses: List[str], audio_path: str) -> List[Dict]:
        """
        Create dummy timestamps for verses (temporary - will be replaced with forced alignment).
        """
        timestamps = []

        # Simple approach: divide audio evenly among verses
        # This is just a placeholder - we'll replace with forced alignment
        # 3 seconds per verse (rough estimate)
        estimated_duration_per_verse = 3000

        for i, verse_text in enumerate(verses):
            verse_num = i + 1
            verse_ref = f"{book_id}.{chapter_num}.{verse_num}"

            # Simple sequential timing
            start_ms = i * estimated_duration_per_verse
            end_ms = (i + 1) * estimated_duration_per_verse

            timestamps.append({
                "verse_ref": verse_ref,
                "file_path": audio_path,
                "start_ms": start_ms,
                "end_ms": end_ms
            })

        return timestamps

    def save_timestamps_to_db(self, timestamps: List[Dict]):
        """Save verse timestamps to database."""
        engine = init_database(settings.database_url)
        session = get_session(engine)

        try:
            for timestamp in timestamps:
                # Check if record exists and update, or create new
                existing = session.query(VerseTimestamp).filter(
                    VerseTimestamp.verse_ref == timestamp["verse_ref"]
                ).first()

                if existing:
                    # Update existing record
                    existing.start_ms = timestamp["start_ms"]
                    existing.end_ms = timestamp["end_ms"]
                    existing.file_path = timestamp["file_path"]
                else:
                    # Create new record
                    verse_record = VerseTimestamp(
                        verse_ref=timestamp["verse_ref"],
                        file_path=timestamp["file_path"],
                        start_ms=timestamp["start_ms"],
                        end_ms=timestamp["end_ms"]
                    )
                    session.add(verse_record)

            session.commit()
            print(f"💾 Updated {len(timestamps)} verse timestamps")

        except Exception as e:
            session.rollback()
            print(f"❌ Error saving timestamps: {e}")
            raise
        finally:
            session.close()

    async def synthesize_chapter(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Main synthesis method - uses standard ElevenLabs API.
        """
        return await self.synthesize_chapter_with_alignment(book_id, chapter_num, verses)
