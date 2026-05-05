"""
Audio Synthesis with ElevenLabs API - Simple version.
Uses standard API calls, no alignment. Forced alignment will be added separately.
"""

from src.database import init_database, get_session, VerseTimestamp
from src.database import save_word_timestamps
import asyncio
import logging
import os
import sys
import requests
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor

from pydub import AudioSegment
from elevenlabs.client import ElevenLabs
from elevenlabs import save

from src.config import settings
import urllib3

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class AudioSynthesis:
    """🔊 Audio synthesis with ElevenLabs TTS and forced alignment"""

    def __init__(self):
        self.client = ElevenLabs(api_key=settings.elevenlabs_api_key)
        self.voice_id = settings.elevenlabs_voice_id

    def get_audio_path(self, book_id: str, chapter_num: int, format: str = "m4a", version: str = None,
                       segment_num: int = None, start_verse: int = None, end_verse: int = None) -> str:
        """Generate structured audio file path"""
        if segment_num and start_verse and end_verse:
            # Handle segment files
            filename = f"{book_id}_{chapter_num}_part{segment_num}_v{start_verse}-{end_verse}.{format}"
            relative_path = f"{format}/{settings.bible_version}/{settings.get_voice_alias()}/{book_id}/{filename}"
            return relative_path
        else:
            # Handle regular chapter files
            return settings.get_audio_path(book_id, chapter_num, format, version)

    def get_full_audio_path(self, book_id: str, chapter_num: int, format: str = "m4a", segment_num: int = None, start_verse: int = None, end_verse: int = None) -> str:
        """Generate full audio file path including storage directory"""
        # Delegate all path building to get_audio_path
        relative_path = self.get_audio_path(
            book_id, chapter_num, format, None, segment_num, start_verse, end_verse)
        return f"{settings.audio_storage_path}/{relative_path}"

    def synthesize_chapter_with_alignment(self, book_id: str, chapter_num: int, verses: List[str], segment_num: int = None, start_verse: int = None, end_verse: int = None) -> Dict:
        """
        Synthesize a chapter using standard ElevenLabs API (no alignment).
        We'll use forced alignment separately for timestamps.
        This is a blocking method that runs in thread pool.
        """
        if segment_num:
            print(
                f"🎤 Starting synthesis for {book_id} chapter {chapter_num} segment {segment_num} (verses {start_verse}-{end_verse})")
        else:
            print(f"🎤 Starting synthesis for {book_id} chapter {chapter_num}")

        # Check if audio already exists
        audio_path = self.get_full_audio_path(
            book_id, chapter_num, "mp3", segment_num, start_verse, end_verse)

        if os.path.exists(audio_path):
            m4a_path = self.get_full_audio_path(
                book_id, chapter_num, "m4a", segment_num, start_verse, end_verse)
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
                    "audio_path": m4a_path,
                    "verses": verses
                }]
            }

        full_text = " ".join(verses)
        print(f"📝 Text length: {len(full_text)} characters")

        # Check if chapter is too long and needs splitting (only for non-segment calls)
        if not segment_num and len(full_text) > 10000:
            print(
                f"🔄 Chapter too long ({len(full_text)} chars), splitting into segments...")
            return self._synthesize_long_chapter(book_id, chapter_num, verses)

        # Generate audio using standard ElevenLabs API
        print("🔊 Calling ElevenLabs TTS API...")
        audio_stream = self.client.text_to_speech.convert(
            text=full_text,
            voice_id=self.voice_id,
            model_id="eleven_multilingual_v2",
            output_format="mp3_44100_128"
        )

        # Create directory structure if it doesn't exist
        os.makedirs(os.path.dirname(audio_path), exist_ok=True)

        # Save audio file (ElevenLabs returns Iterator[bytes])
        print(f"💾 Saving audio to: {audio_path}")
        with open(audio_path, "wb") as f:
            chunk_count = 0
            for chunk in audio_stream:
                f.write(chunk)
                chunk_count += 1
        print(f"✅ Audio saved: {chunk_count} chunks written")

        print(f"✅ Audio saved to: {audio_path}")

        # Convert MP3 to M4A for better seeking support and universal compatibility
        m4a_path = self.get_full_audio_path(
            book_id, chapter_num, "m4a", segment_num, start_verse, end_verse)

        # Create directory structure if it doesn't exist
        os.makedirs(os.path.dirname(m4a_path), exist_ok=True)
        try:
            print("🔄 Converting to M4A...")
            audio_segment = AudioSegment.from_mp3(
                audio_path)  # Fixed variable name
            # M4A = MP4 container with AAC audio
            audio_segment.export(m4a_path, format="mp4", codec="aac")
            print(f"✅ Audio converted to M4A: {m4a_path}")
        except Exception as e:
            print(f"⚠️ Could not convert to M4A, using MP3: {e}")
            m4a_path = audio_path  # Fallback to MP3

        return {
            "book_id": book_id,
            "chapter_num": chapter_num,
            "verse_count": len(verses),
            "audio_path": audio_path,
            "segments": 1,  # Single segment (normal chapter)
            "segment_info": [{
                "segment_num": 1,
                "start_verse": 1,
                "end_verse": len(verses),
                "audio_path": m4a_path,
                "verses": verses
            }]
        }

    async def synthesize_chapter(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Main synthesis method - uses ThreadPoolExecutor for true parallelism.
        """
        loop = asyncio.get_event_loop()

        # Run blocking synthesis in thread pool
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = await loop.run_in_executor(
                executor,
                self._blocking_synthesize_chapter,
                book_id, chapter_num, verses
            )
        return result

    def _blocking_synthesize_chapter(self, book_id: str, chapter_num: int, verses: List[str]) -> Dict:
        """
        Blocking synthesis method that runs in thread pool.
        """
        return self.synthesize_chapter_with_alignment(book_id, chapter_num, verses)

    async def get_forced_alignment(self, audio_path: str, text: str) -> Dict:
        """
        Get forced alignment from ElevenLabs API using ThreadPoolExecutor for true parallelism.
        Returns word-level timestamps for the given audio and text.
        """
        loop = asyncio.get_event_loop()

        # Run blocking alignment in thread pool
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = await loop.run_in_executor(
                executor,
                self._blocking_get_forced_alignment,
                audio_path, text
            )
        return result

    def _blocking_get_forced_alignment(self, audio_path: str, text: str) -> Dict:
        """
        Get forced alignment from ElevenLabs API using the Python client.
        Returns word-level timestamps for the given audio and text.
        """
        print("🎯 Getting forced alignment from ElevenLabs...")

        try:
            print("📤 Sending forced alignment request using ElevenLabs client...")

            # Open the file as a file object (not just the path)
            with open(audio_path, "rb") as audio_file:
                # Use the ElevenLabs client's forced_alignment create method
                result = self.client.forced_alignment.create(
                    file=audio_file,  # Pass the file object, not path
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
                print("⚠️ No words found in alignment result")
                return {}

        except Exception as e:
            print(f"❌ Error during forced alignment: {e}")

            # Fall back to direct API method
            print("🔄 Falling back to direct requests...")
            return self._direct_forced_alignment(audio_path, text)

        finally:
            print(f"🔚 Forced alignment completed for {audio_path}")

    def _direct_forced_alignment(self, audio_path: str, text: str) -> Dict:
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
            elif audio_path.endswith('.wav'):
                mime_type = "audio/wav"
                filename = "audio.wav"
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
            self, book_id: str, chapter_num: int, verses: List[str], audio_file: str, alignment_data: dict,
            segment_num: int = None, start_verse: int = None, end_verse: int = None):
        """Create verse and word timestamps from forced alignment data"""

        # Use get_audio_path() for consistent path building (handles segments automatically)
        relative_audio_path = self.get_audio_path(
            book_id, chapter_num, "m4a", None, segment_num, start_verse, end_verse)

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
        search_from = 0

        for i, verse in enumerate(verses):
            # Calculate actual verse number based on segment start verse
            actual_verse_num = start_verse + i if start_verse else i + 1
            verse_ref = f"{book_id}.{chapter_num}.{actual_verse_num}"
            normalized_verse = normalized_verses[i]  # Use normalized version

            # Find this verse in the spoken text, starting after the previous match
            verse_start_pos = spoken_text.find(normalized_verse, search_from)
            if verse_start_pos == -1:
                print(f"⚠️ Could not find verse {verse_ref} in spoken text")
                print(f"   Looking for: '{normalized_verse}'")
                print(
                    f"   Context: '{spoken_text[max(0, verse_start_pos-50):min(verse_start_pos+50, len(spoken_text))]}...'")
                continue

            verse_end_pos = verse_start_pos + len(normalized_verse)
            search_from = verse_end_pos  # advance cursor past this match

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
                # Store relative path
                "file_path": relative_audio_path,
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

    def save_timestamps_to_database(self, timestamps_data: dict):
        """Save both verse and word timestamps to database using SQLAlchemy"""

        # Initialize database - use structured path
        engine = init_database()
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
        segment1_result = self.synthesize_chapter_with_alignment(
            book_id, chapter_num, segment1_verses, 1, 1, split_point)

        print("🎤 Processing segment 2...")
        segment2_result = self.synthesize_chapter_with_alignment(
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
        segment1_result = self.synthesize_chapter_with_alignment(
            book_id, chapter_num, segment1_verses, 1, 1, split1)
        segment2_result = self.synthesize_chapter_with_alignment(
            book_id, chapter_num, segment2_verses, 2, split1 + 1, split2)
        segment3_result = self.synthesize_chapter_with_alignment(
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
