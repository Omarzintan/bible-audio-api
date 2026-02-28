#!/usr/bin/env python3
"""
Pilot script: Test real ElevenLabs alignment for John Chapter 1
"""
import asyncio
import os
from pathlib import Path

from src.bible_ingestion import BibleIngestion
from src.audio_synthesis import AudioSynthesis
from src.config import settings


async def run_alignment_pilot():
    """Run the pilot synthesis with real alignment."""
    print("🎵 Starting Bible Audio API Alignment Pilot - John Chapter 1")

    # Check for Bible XML file
    xml_file = "data/bible.xml"
    if not os.path.exists(xml_file):
        print(f"❌ Bible XML file not found: {xml_file}")
        print("Please place your Bible XML file in the data/ directory")
        return

    # Load Bible text
    print("📖 Loading John Chapter 1...")
    try:
        with BibleIngestion(xml_file) as ingestion:
            # Debug: Show available books
            available_books = ingestion.get_available_books()
            # Show first 10
            print(f"📚 Available books: {available_books[:10]}...")

            # Try different possible John book IDs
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
    print("🎤 Initializing audio synthesis with alignment...")
    synthesis = AudioSynthesis()

    # Create audio directory
    os.makedirs(settings.audio_storage_path, exist_ok=True)

    # Synthesize chapter with standard API
    print("🔊 Synthesizing audio with standard ElevenLabs API...")
    try:
        result = await synthesis.synthesize_chapter(john_id, 1, verses)
        print(f"✅ Audio saved to: {result['audio_path']}")

        # Check if we got alignment data (should be None with standard API)
        if result.get('alignment_data'):
            print("🎯 ALIGNMENT DATA RECEIVED!")
            print(f"📊 Alignment keys: {list(result['alignment_data'].keys())}")
            if 'chars' in result['alignment_data']:
                char_count = len(result['alignment_data']['chars'])
                print(f"📝 Character alignments: {char_count}")
        else:
            print(
                "⚠️ No alignment data - using dummy timestamps (will be replaced with forced alignment)")

        # Show sample timestamps
        print("\n📋 Sample timestamps (dummy for now):")
        for i, ts in enumerate(result['verse_timestamps'][:3]):
            duration = ts['end_ms'] - ts['start_ms']
            print(
                f"  {ts['verse_ref']}: {ts['start_ms']}ms - {ts['end_ms']}ms ({duration}ms)")
        if len(result['verse_timestamps']) > 3:
            print(f"  ... and {len(result['verse_timestamps']) - 3} more")

        print("\n🎉 Pilot completed successfully!")
        print(f"📁 Check the audio file: {result['audio_path']}")
        print(f"🗄️ Database: {settings.database_url}")
        print("🔥 Test the API with: python src/api.py")

    except Exception as e:
        print(f"❌ Error during synthesis: {e}")
        return

if __name__ == "__main__":
    if not settings.elevenlabs_api_key:
        print("❌ ELEVENLABS_API_KEY not set in .env file")
        print("Please copy .env.example to .env and add your API key")
        exit(1)

    asyncio.run(run_alignment_pilot())
