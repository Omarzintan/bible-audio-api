"""
Audio Synthesis with ElevenLabs API - Simple version.
Uses standard API calls, no alignment. Forced alignment will be added separately.
"""

from src.database import init_database, get_session, VerseTimestamp
from src.config import settings
import os
import sys
import requests
from typing import List, Dict, Optional
from sqlalchemy.orm import sessionmaker
from elevenlabs import ElevenLabs
from pydub import AudioSegment
from src.database import save_word_timestamps
import urllib3

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class AudioSynthesis:
    def __init__(self):
        self.client = ElevenLabs(api_key=settings.elevenlabs_api_key)
        self.voice_id = settings.elevenlabs_voice_id

    async def synthesize_chapter_with_alignment(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Synthesize a chapter using standard ElevenLabs API (no alignment).
        We'll use forced alignment separately for timestamps.
        """
        print(f"🎤 Starting synthesis for {book_id} chapter {chapter_num}")
        full_text = " ".join(verses)
        print(f"📝 Text length: {len(full_text)} characters")

        # Generate audio using standard ElevenLabs API
        print("🔊 Calling ElevenLabs TTS API...")
        audio_stream = self.client.text_to_speech.convert(
            text=full_text,
            voice_id=self.voice_id,
            model_id="eleven_multilingual_v2",
            output_format="mp3_44100_128"
        )

        # Save audio file (ElevenLabs returns Iterator[bytes])
        audio_path = f"./audio/{book_id}_{chapter_num}.mp3"
        print(f"💾 Saving audio to: {audio_path}")
        with open(audio_path, "wb") as f:
            chunk_count = 0
            for chunk in audio_stream:
                f.write(chunk)
                chunk_count += 1
        print(f"✅ Audio saved: {chunk_count} chunks written")

        print(f"✅ Audio saved to: {audio_path}")

        # Convert MP3 to M4A for better seeking support and universal compatibility
        m4a_path = f"./audio/{book_id}_{chapter_num}.m4a"
        try:
            print("🔄 Converting to M4A...")
            from pydub import AudioSegment
            audio_segment = AudioSegment.from_mp3(
                audio_path)  # Fixed variable name
            # M4A = MP4 container with AAC audio
            audio_segment.export(m4a_path, format="mp4", codec="aac")
            print(f"✅ Audio converted to M4A: {m4a_path}")
        except Exception as e:
            print(f"⚠️ Could not convert to M4A, using MP3: {e}")
            m4a_path = audio_path  # Fallback to MP3

        # For now, return dummy timestamps - we'll replace with forced alignment later
        verse_timestamps = self._create_dummy_timestamps(
            book_id, chapter_num, verses, m4a_path)

        # Save timestamps to database
        print("💾 Saving timestamps to database...")

        # Prepare timestamps data in the correct format for merge operation
        timestamps_data = {
            "verse_timestamps": verse_timestamps,
            "word_timestamps": [],  # No word timestamps in dummy mode
            "total_verses": len(verse_timestamps),
            "total_words": 0
        }

        self.save_timestamps_to_database(timestamps_data)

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

    async def synthesize_chapter(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Main synthesis method - uses standard ElevenLabs API.
        """
        return await self.synthesize_chapter_with_alignment(book_id, chapter_num, verses)

    def get_forced_alignment(self, audio_path: str, text: str) -> Dict:
        """
        Get forced alignment from ElevenLabs API using the Python client.
        Returns word-level timestamps for the given audio and text.
        """
        print("🎯 Getting forced alignment from ElevenLabs...")

        try:
            print("📤 Sending forced alignment request using ElevenLabs client...")

            # Use the ElevenLabs client's forced_alignment create method
            result = self.client.forced_alignment.create(
                file=audio_path,  # Pass the file path
                text=text
            )

            print("✅ Forced alignment successful!")
            print(f"📊 Result type: {type(result)}")

            # Parse the result
            if hasattr(result, 'words') and result.words:
                words = result.words
                print(f"📊 Found {len(words)} word alignments")

                # Convert to dictionary format for consistency
                word_list = []
                for word in words:
                    word_dict = {
                        "text": word.text if hasattr(word, 'text') else str(word),
                        "start": word.start if hasattr(word, 'start') else 0,
                        "end": word.end if hasattr(word, 'end') else 0,
                        "loss": word.loss if hasattr(word, 'loss') else 0
                    }
                    word_list.append(word_dict)

                return {"words": word_list}
            else:
                print("⚠️ No word alignments found in response")
                print(f"📊 Response: {result}")
                return {}

        except Exception as e:
            print(f"❌ Error during forced alignment: {e}")
            # Fallback to direct requests if client fails
            print("🔄 Falling back to direct requests...")
            return self._get_forced_alignment_direct(audio_path, text)

    def _get_forced_alignment_direct(self, audio_path: str, text: str) -> Dict:
        """
        Fallback method using direct requests.
        """
        try:
            # Read audio file
            with open(audio_path, "rb") as f:
                audio_data = f.read()

            # Determine MIME type based on file extension
            if audio_path.endswith('.m4a'):
                mime_type = "audio/mp4"
                filename = "audio.m4a"
            else:
                mime_type = "audio/mpeg"
                filename = "audio.mp3"

            # Prepare the request
            url = "https://api.elevenlabs.io/v1/forced-alignment"
            headers = {
                "xi-api-key": settings.elevenlabs_api_key,
                "Accept": "application/json"
            }

            # Create multipart form data
            files = {
                "file": (filename, audio_data, mime_type)
            }

            data = {
                "text": text
            }

            print("📤 Sending forced alignment request using direct API...")

            # Make the request with SSL verification disabled
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

            response = requests.post(
                url, headers=headers, files=files, data=data, verify=False)

            if response.status_code == 200:
                result = response.json()
                print("✅ Forced alignment successful!")

                if "words" in result:
                    words = result["words"]
                    print(f"📊 Found {len(words)} word alignments")
                    return result
                else:
                    print("⚠️ No word alignments found in response")
                    return {}
            else:
                print(f"❌ Error: {response.status_code}")
                print(f"❌ Response: {response.text}")
                return {}

        except Exception as e:
            print(f"❌ Error during direct forced alignment: {e}")
            return {}

    def create_aligned_timestamps_from_forced_alignment(
            self, book_id: str, chapter_num: int, verses: List[str], audio_file: str, alignment_data: dict):
        """Create verse and word timestamps from forced alignment data"""

        if not alignment_data or "words" not in alignment_data:
            print("⚠️ No alignment data available, using dummy timestamps")
            return self._create_dummy_timestamps(book_id, chapter_num, verses, audio_file)

        words = alignment_data["words"]
        print(
            f"📝 Processing {len(words)} word alignments for {len(verses)} verses")

        # Convert all words to text with timestamps
        word_timeline = []
        for word in words:
            word_text = word.get("text", "")
            start_sec = word.get("start", 0)
            end_sec = word.get("end", 0)
            start_ms = int(start_sec * 1000)
            end_ms = int(end_sec * 1000)

            if word_text.strip():  # Include spaces for accurate text matching
                word_timeline.append({
                    "text": word_text,
                    "start_ms": start_ms,
                    "end_ms": end_ms
                })

        # Create the full spoken text from word timeline (without spaces)
        spoken_text = "".join([word["text"] for word in word_timeline])
        print(f"📝 Spoken text length: {len(spoken_text)} characters")
        print(f"📝 Full spoken text: '{spoken_text}'")
        print(f"📝 Spoken text first 200 chars: '{spoken_text[:200]}...'")
        print(f"📝 Spoken text last 200 chars: '...{spoken_text[-200:]}'")

        # Create normalized verse text (match ElevenLabs behavior)
        def normalize_text(text):
            """Normalize text to match ElevenLabs TTS behavior"""
            # Remove line breaks and extra whitespace
            text = ' '.join(text.split())  # Normalize whitespace

            # Process text to match ElevenLabs behavior:
            # - Remove spaces between words outside parentheses
            # - Keep spaces inside parentheses

            result = ""
            in_parentheses = False

            for char in text:
                if char == '(':
                    in_parentheses = True
                    result += char
                elif char == ')':
                    in_parentheses = False
                    result += char
                elif char == ' ':
                    # Keep spaces inside parentheses, remove outside
                    if in_parentheses:
                        result += char
                    # else: skip spaces outside parentheses
                else:
                    result += char

            return result

        normalized_verses = [normalize_text(verse) for verse in verses]
        print(f"📝 Original verses: {len(verses)}")
        print(f"📝 Normalized verses: {len(normalized_verses)}")

        # Show sample comparison
        if verses:
            print(f"📝 Original verse 1: '{verses[0]}'")
            print(f"📝 Normalized verse 1: '{normalized_verses[0]}'")
            print(f"📝 Spoken text start: '{spoken_text[:100]}...'")

        # Find verse boundaries using word-to-text matching
        verse_timestamps = []
        word_timestamps = []
        current_word_index = 0

        for i, verse in enumerate(verses):
            verse_ref = f"{book_id}.{chapter_num}.{i+1}"
            normalized_verse = normalized_verses[i]  # Use normalized version

            # Find this verse in the spoken text
            verse_start_pos = spoken_text.find(normalized_verse)
            if verse_start_pos == -1:
                print(f"⚠️ Could not find verse {verse_ref} in spoken text")
                print(f"   Looking for: '{normalized_verse}'")
                print(
                    f"   Context: '{spoken_text[max(0, verse_start_pos-50):min(verse_start_pos+50, len(spoken_text))]}...'")
                continue

            verse_end_pos = verse_start_pos + len(normalized_verse)

            # Find which words correspond to this verse
            verse_start_ms = None
            verse_end_ms = None

            # Map character positions to word indices
            char_count = 0
            verse_words = []

            for j, word in enumerate(word_timeline):
                word_end_pos = char_count + len(word["text"])

                # Check if this word belongs to the current verse
                if (char_count >= verse_start_pos and char_count < verse_end_pos):
                    verse_words.append({
                        "word": word["text"],  # Changed from "text" to "word"
                        "start_ms": word["start_ms"],
                        "end_ms": word["end_ms"],
                        "word_index": j
                    })

                # Find start word
                if verse_start_ms is None and verse_start_pos < word_end_pos:
                    verse_start_ms = word["start_ms"]
                    start_word_index = j

                # Find end word
                if verse_end_pos <= word_end_pos:
                    verse_end_ms = word["end_ms"]
                    end_word_index = j
                    break

                char_count = word_end_pos

            # Fallback if we couldn't find precise boundaries
            if verse_start_ms is None:
                verse_start_ms = word_timeline[current_word_index]["start_ms"]
            if verse_end_ms is None:
                verse_end_ms = verse_start_ms + 3000  # Default 3 seconds

            # Create verse timestamp
            verse_timestamps.append({
                "verse_ref": verse_ref,
                "file_path": audio_file,  # Fixed: use audio_file parameter
                "start_ms": verse_start_ms,
                "end_ms": verse_end_ms,
                "word_count": len(verse_words),
                "words": verse_words  # Include word-level data
            })

            # Also add to word_timestamps list for easier access
            for word_data in verse_words:
                word_timestamps.append({
                    "verse_ref": verse_ref,
                    "word": word_data["word"],
                    "start_ms": word_data["start_ms"],
                    "end_ms": word_data["end_ms"],
                    "word_index": word_data["word_index"]
                })

            # Show the words that were used for this verse
            verse_word_text = "".join([w["word"] for w in verse_words])
            print(f"📌 {verse_ref}: {verse_start_ms}ms - {verse_end_ms}ms")
            print(f"    Words: {len(verse_words)} words")
            print(
                f"    Original: '{verse[:50]}{'...' if len(verse) > 50 else ''}'")
            print(
                f"    Matched: '{verse_word_text[:50]}{'...' if len(verse_word_text) > 50 else ''}'")

            # Update for next verse
            current_word_index = end_word_index + 1

        return {
            "verse_timestamps": verse_timestamps,
            "word_timestamps": word_timestamps,
            "total_verses": len(verse_timestamps),
            "total_words": len(word_timestamps)
        }

    def save_timestamps_to_database(self, timestamps_data: dict, database_url: str = "sqlite:///data/bible_audio.db"):
        """Save both verse and word timestamps to database using SQLAlchemy"""
        from src.database import init_database, get_session, save_word_timestamps, VerseTimestamp

        # Initialize database
        engine = init_database(database_url)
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
