#!/usr/bin/env python3
"""
Test forced alignment using existing audio file
"""

import os
from pathlib import Path

from src.bible_ingestion import BibleIngestion
from src.audio_synthesis import AudioSynthesis
from src.config import settings


def test_forced_alignment_only():
    """Test forced alignment using existing audio file."""
    print("🎵 Testing ElevenLabs Forced Alignment with existing audio...")

    # Check for Bible XML file
    xml_file = "data/bible.xml"
    if not os.path.exists(xml_file):
        print(f"❌ Bible XML file not found: {xml_file}")
        print("Please place your Bible XML file in the data/ directory")
        return

    # Check for existing audio file
    # Use M4A file for better seeking support and universal compatibility
    audio_file = "./audio/john_1.m4a"
    if not os.path.exists(audio_file):
        print(f"❌ Audio file not found: {audio_file}")
        print("Please run 'python pilot_alignment.py' first to generate audio")
        return

    # Load Bible text
    print("📖 Loading John Chapter 1...")
    try:
        with BibleIngestion(xml_file) as ingestion:
            # Get John book ID
            available_books = ingestion.get_available_books()
            john_ids = ['jhn', 'john', 'JHN', 'JOHN']
            john_id = None
            for book_id in john_ids:
                if book_id in available_books:
                    john_id = book_id
                    break

            if not john_id:
                print(
                    f"❌ John book not found. Available books: {available_books}")
                return

            print(f"🎯 Using John book ID: {john_id}")
            metadata = ingestion.get_chapter_metadata(john_id, 1)
            verses = metadata["verses"]

            print(
                f"✅ Loaded {len(verses)} verses from John Chapter {metadata['chapter_num']}")
    except Exception as e:
        print(f"❌ Error loading Bible text: {e}")
        return

    # Initialize audio synthesis
    print("🎤 Initializing audio synthesis...")
    synthesis = AudioSynthesis()

    # Create full text for alignment
    full_text = " ".join(verses)
    print(f"📝 Full text length: {len(full_text)} characters")
    print(f"📝 First 100 chars: {full_text[:100]}...")

    # Get forced alignment using existing audio
    print("🎯 Getting forced alignment from existing audio...")
    try:
        alignment_data = synthesis.get_forced_alignment(audio_file, full_text)

        if alignment_data and "words" in alignment_data:
            words = alignment_data["words"]
            print(
                f"✅ Forced alignment successful! Found {len(words)} word alignments")

            # Show first few word alignments
            print("\n📊 Sample word alignments:")
            for i, word in enumerate(words[:10]):
                word_text = word.get("text", "")
                start_sec = word.get("start", 0)
                end_sec = word.get("end", 0)
                start_ms = int(start_sec * 1000)
                end_ms = int(end_sec * 1000)
                loss = word.get("loss", 0)
                print(
                    f"  {i+1}: '{word_text}' - {start_ms}ms to {end_ms}ms (loss: {loss:.4f})")

            # Create verse timestamps from forced alignment
            print("\n📌 Creating verse timestamps from forced alignment...")
            timestamps_data = synthesis.create_aligned_timestamps_from_forced_alignment(
                john_id, 1, verses, audio_file, alignment_data)

            # Extract verse timestamps for display
            verse_timestamps = timestamps_data["verse_timestamps"]
            word_timestamps = timestamps_data["word_timestamps"]

            # Show sample verse timestamps
            print("\n📋 Sample verse timestamps:")
            for i, ts in enumerate(verse_timestamps[:5]):
                duration = ts['end_ms'] - ts['start_ms']
                word_count = ts.get('word_count', 0)
                print(
                    f"  {ts['verse_ref']}: {ts['start_ms']}ms - {ts['end_ms']}ms ({duration}ms, {word_count} words)")
            if len(verse_timestamps) > 5:
                print(f"  ... and {len(verse_timestamps) - 5} more")

            # Show word timestamp summary
            print(f"\n📊 Generated {len(word_timestamps)} word timestamps")
            if word_timestamps:
                print("📝 Sample word timestamps:")
                for i, word in enumerate(word_timestamps[:5]):
                    print(
                        f"  {word['word']}: {word['start_ms']}ms - {word['end_ms']}ms ({word['verse_ref']})")
                if len(word_timestamps) > 5:
                    print(f"  ... and {len(word_timestamps) - 5} more")

            # Save timestamps to database
            print("\n💾 Saving timestamps to database...")
            synthesis.save_timestamps_to_database(timestamps_data)

            print("\n🎉 Forced alignment test completed successfully!")
            print(f"📁 Used audio file: {audio_file}")
            print(f"🗄️ Updated database: {settings.database_url}")
            print("🔥 You can now test the API with precise verse timestamps!")

        else:
            print("❌ Forced alignment failed or no data returned")
            return

    except Exception as e:
        print(f"❌ Error during forced alignment: {e}")
        return


if __name__ == "__main__":
    if not settings.elevenlabs_api_key:
        print("❌ ELEVENLABS_API_KEY not set in .env file")
        print("Please copy .env.example to .env and add your API key")
        exit(1)

    test_forced_alignment_only()
