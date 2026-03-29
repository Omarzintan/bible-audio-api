#!/usr/bin/env python3
"""
Complete test script for word timestamps with SQLAlchemy database.
This demonstrates the full workflow from forced alignment to database storage.
"""

from src.database import init_database, get_session, get_word_timestamps_for_verse, search_words, VerseTimestamp, WordTimestamp
from src.bible_ingestion import BibleIngestion
from src.audio_synthesis import AudioSynthesis
import sys
import os
import traceback
import argparse
sys.path.append(os.path.dirname(os.path.abspath(__file__)))


def test_complete_workflow():
    """Test complete workflow from Bible text to word timestamps"""
    print("\n🔄 Testing Complete Workflow")
    print("=" * 30)

    # Initialize components
    synthesis = AudioSynthesis()

    # Use BibleIngestion as context manager
    with BibleIngestion() as ingestion:
        # Get John Chapter 1 verses
        verses = ingestion.get_chapter_verses("john", 1)
        print(f"📖 Found {len(verses)} verses in John Chapter 1")

        # Test with first 3 verses for speed
        test_verses = verses[:3]
        print(f"🎯 Testing with verses: {test_verses}")

        try:
            # Step 1: Generate audio with forced alignment
            print("\n🎵 Step 1: Generating audio with forced alignment...")
            output_path = "data/test_john_1_complete.mp3"

            # Simulate forced alignment data (in real usage, this comes from ElevenLabs)
            alignment_data = {
                "words": [
                    {"text": "In", "start": 0.08, "end": 0.42, "confidence": 0.95},
                    {"text": "the", "start": 0.42, "end": 0.56, "confidence": 0.98},
                    {"text": "beginning", "start": 0.56,
                        "end": 0.98, "confidence": 0.97},
                    {"text": "was", "start": 0.98, "end": 1.12, "confidence": 0.96},
                    {"text": "the", "start": 1.12, "end": 1.26, "confidence": 0.98},
                    {"text": "Word", "start": 1.26,
                        "end": 1.68, "confidence": 0.99},
                    {"text": "and", "start": 1.68, "end": 1.82, "confidence": 0.95},
                    {"text": "the", "start": 1.82, "end": 1.96, "confidence": 0.98},
                    {"text": "Word", "start": 1.96,
                        "end": 2.38, "confidence": 0.99},
                    {"text": "was", "start": 2.38, "end": 2.52, "confidence": 0.96},
                    {"text": "with", "start": 2.52,
                        "end": 2.74, "confidence": 0.94},
                    {"text": "God", "start": 2.74, "end": 3.08, "confidence": 0.97},
                    {"text": "and", "start": 3.08, "end": 3.22, "confidence": 0.95},
                    {"text": "the", "start": 3.22, "end": 3.36, "confidence": 0.98},
                    {"text": "Word", "start": 3.36,
                        "end": 3.78, "confidence": 0.99},
                    {"text": "was", "start": 3.78, "end": 3.92, "confidence": 0.96},
                    {"text": "God", "start": 3.92, "end": 4.26, "confidence": 0.97},
                ]
            }

            # Step 2: Create timestamps using forced alignment
            print("\n⏱️  Step 2: Creating verse and word timestamps...")
            timestamps_data = synthesis.create_aligned_timestamps_from_forced_alignment(
                book_id="john",
                chapter_num=1,
                verses=test_verses,
                audio_path=output_path,
                alignment_data=alignment_data
            )
            verses = test_verses,
            audio_path = output_path,
            alignment_data = alignment_data
        # )

            print(f"✅ Created timestamps:")
            print(f"   Verses: {timestamps_data['total_verses']}")
            print(f"   Words: {timestamps_data['total_words']}")

            # Show sample data
            if timestamps_data["verse_timestamps"]:
                verse = timestamps_data["verse_timestamps"][0]
                print(f"\n📝 Sample verse: {verse['verse_ref']}")
                print(
                    f"   Timing: {verse['start_ms']}ms - {verse['end_ms']}ms")
                print(f"   Words: {verse['word_count']}")

                if verse["words"]:
                    print(f"   First 3 words:")
                    for i, word in enumerate(verse["words"][:3]):
                        print(
                            f"     {word['word']}: {word['start_ms']}ms - {word['end_ms']}ms")

            # Step 3: Save to database
            print("\n💾 Step 3: Saving timestamps to database...")
            synthesis.save_timestamps_to_database(
                book_id="john",
                chapter_num=1,
                timestamps_data=timestamps_data,
                database_url="sqlite:///data/bible.db"
            )

            # Step 4: Verify database storage
            print("\n🔍 Step 4: Verifying database storage...")

            # Initialize database connection
            engine = init_database("sqlite:///data/bible.db")
            session = get_session(engine)

            try:
                # Check verse timestamps
                verses = session.query(VerseTimestamp).filter(
                    VerseTimestamp.verse_ref.like("john.1.%")
                ).all()
                print(f"   Verse timestamps in database: {len(verses)}")

                # Check word timestamps for first verse
                if verses:
                    verse_ref = verses[0].verse_ref
                    words = get_word_timestamps_for_verse(session, verse_ref)
                    print(f"   Word timestamps for {verse_ref}: {len(words)}")

                    # Show sample words
                    for i, word in enumerate(words[:3]):
                        print(
                            f"     {word.word}: {word.start_ms}ms - {word.end_ms}ms")

                # Test word search
                search_results = search_words(session, "Word")
                print(
                    f"   Search results for 'Word': {len(search_results)} matches")

                # Test relationship
                verse_with_words = verses[0] if verses else None
                if verse_with_words:
                    print(
                        f"   Verse {verse_with_words.verse_ref} has {len(verse_with_words.words)} words")

            finally:
                session.close()

            print("\n🎉 Complete workflow test successful!")
            return True

        except Exception as e:
            print(f"\n❌ Error in workflow: {e}")
            traceback.print_exc()
            return False


def test_database_queries():
    """Test various database queries"""
    print("\n🔍 Testing Database Queries")
    print("=" * 30)

    from src.database import init_database, get_session, search_words, get_verse_with_words

    # Use absolute path to avoid duplication
    engine = init_database("data/kjv/default/audio_timestamps.db")
    session = get_session(engine)

    try:
        # Test 1: Get verse with words
        print("📝 Test 1: Get verse with words")
        verse = get_verse_with_words(session, "john.1.1")
        if verse:
            print(f"   Verse: {verse.verse_ref}")
            print(f"   Timing: {verse.start_ms}ms - {verse.end_ms}ms")
            print(f"   Words: {len(verse.words)}")

        # Test 2: Search for specific words
        print("\n🔍 Test 2: Search for 'God'")
        results = search_words(session, "God")
        for result in results:
            print(
                f"   {result.word} in {result.verse_ref}: {result.start_ms}ms - {result.end_ms}ms")

        # Test 3: Get all verses with word counts
        print("\n📊 Test 3: All verses with word counts")
        verses = session.query(VerseTimestamp).filter(
            VerseTimestamp.verse_ref.like("john.1.%")
        ).all()

        for verse in verses:
            word_count = len(verse.words)
            print(f"   {verse.verse_ref}: {word_count} words")

    finally:
        session.close()


def cleanup_test_data():
    """Clean up test data"""
    print("\n🧹 Cleaning up test data...")

    engine = init_database("sqlite:///data/bible.db")
    session = get_session(engine)

    try:
        # Delete test verses
        session.query(WordTimestamp).filter(
            WordTimestamp.verse_ref.like("john.1.%")
        ).delete()

        session.query(VerseTimestamp).filter(
            VerseTimestamp.verse_ref.like("john.1.%")
        ).delete()

        session.commit()
        print("✅ Test data cleaned up")

    except Exception as e:
        print(f"❌ Error cleaning up: {e}")
        session.rollback()
    finally:
        session.close()


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Test word timestamps with SQLAlchemy")
    parser.add_argument("--cleanup", action="store_true",
                        help="Clean up test data")
    parser.add_argument("--queries", action="store_true",
                        help="Test database queries only")
    parser.add_argument("--all", action="store_true", help="Run all tests")

    args = parser.parse_args()

    if args.cleanup:
        cleanup_test_data()
    elif args.queries:
        test_database_queries()
    elif args.all:
        success = test_complete_workflow()
        if success:
            test_database_queries()
            print("\n📝 Run with --cleanup to remove test data")
    else:
        success = test_complete_workflow()
        if success:
            print("\n📝 Use --queries to test database operations")
            print("📝 Use --cleanup to remove test data")
            print("📝 Use --all to run complete test suite")
