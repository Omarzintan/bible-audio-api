#!/usr/bin/env python3
"""
Generate word-level timestamps for existing verses using forced alignment.
This script processes existing audio files and creates word-level timing data.
"""

import sqlite3
import json
import os
from pydub import AudioSegment
import requests

def get_db_connection():
    conn = sqlite3.connect('john1.db')
    conn.row_factory = sqlite3.Row
    return conn

def get_verse_text(verse_ref):
    """Get verse text from Bible XML or hardcoded for now"""
    # For John Chapter 1, we'll hardcode some verses for testing
    verses = {
        "john.1.1": "In the beginning was the Word, and the Word was with God, and the Word was God.",
        "john.1.2": "He was in the beginning with God.",
        "john.1.3": "All things were made through him, and without him was not any thing made that was made.",
        "john.1.4": "In him was life, and the life was the light of men.",
        "john.1.5": "The light shines in the darkness, and the darkness has not overcome it.",
        # Add more verses as needed
    }
    return verses.get(verse_ref, "")

def simulate_forced_alignment(verse_text, audio_duration_ms):
    """
    Simulate forced alignment by distributing words evenly across the audio duration.
    In production, this would use ElevenLabs forced alignment API.
    """
    words = verse_text.split()
    total_words = len(words)
    
    if total_words == 0:
        return []
    
    # Calculate average word duration
    avg_word_duration = audio_duration_ms / total_words
    
    word_timestamps = []
    for i, word in enumerate(words):
        start_ms = int(i * avg_word_duration)
        end_ms = int((i + 1) * avg_word_duration)
        
        word_timestamps.append({
            "text": word,
            "start": start_ms / 1000,  # Convert to seconds
            "end": end_ms / 1000,
            "confidence": 0.9  # Simulated confidence
        })
    
    return word_timestamps

def save_word_timestamps_to_db(verse_ref, word_timestamps, db_connection):
    """Save word-level timestamps to database"""
    cursor = db_connection.cursor()
    
    # Clear existing word timestamps for this verse
    cursor.execute("DELETE FROM word_timestamps WHERE verse_ref = ?", (verse_ref,))
    
    # Insert new word timestamps
    for i, word_data in enumerate(word_timestamps):
        if word_data.get("text", "").strip():
            cursor.execute("""
                INSERT INTO word_timestamps 
                (verse_ref, word, start_ms, end_ms, word_index, confidence_score)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                verse_ref,
                word_data["text"],
                int(word_data["start"] * 1000),  # Convert to milliseconds
                int(word_data["end"] * 1000),
                i,
                word_data.get("confidence", 0.0)
            ))
    
    db_connection.commit()
    print(f"✅ Saved {len(word_timestamps)} word timestamps for {verse_ref}")

def generate_word_timestamps_for_verse(verse_ref):
    """Generate word timestamps for a single verse"""
    conn = get_db_connection()
    
    try:
        # Get verse timing
        cursor = conn.cursor()
        cursor.execute("SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?", (verse_ref,))
        verse_timing = cursor.fetchone()
        
        if not verse_timing:
            print(f"❌ Verse {verse_ref} not found in database")
            return
        
        # Get verse text
        verse_text = get_verse_text(verse_ref)
        if not verse_text:
            print(f"❌ No text available for {verse_ref}")
            return
        
        # Calculate verse duration
        verse_duration_ms = verse_timing["end_ms"] - verse_timing["start_ms"]
        
        # Generate word timestamps (simulated forced alignment)
        word_timestamps = simulate_forced_alignment(verse_text, verse_duration_ms)
        
        # Adjust timestamps to be relative to verse start time
        for word_data in word_timestamps:
            word_data["start"] = (word_data["start"] * 1000 + verse_timing["start_ms"]) / 1000
            word_data["end"] = (word_data["end"] * 1000 + verse_timing["start_ms"]) / 1000
        
        # Save to database
        save_word_timestamps_to_db(verse_ref, word_timestamps, conn)
        
        print(f"✅ Processed {verse_ref}: {len(word_timestamps)} words, {verse_duration_ms}ms duration")
        
    except Exception as e:
        print(f"❌ Error processing {verse_ref}: {e}")
    finally:
        conn.close()

def generate_word_timestamps_for_chapter():
    """Generate word timestamps for all verses in John Chapter 1"""
    conn = get_db_connection()
    
    try:
        # Get all verses in John Chapter 1
        cursor = conn.cursor()
        cursor.execute("SELECT verse_ref FROM verse_timestamps WHERE verse_ref LIKE 'john.1.%' ORDER BY verse_ref")
        verses = cursor.fetchall()
        
        print(f"📝 Found {len(verses)} verses to process")
        
        for verse_row in verses:
            verse_ref = verse_row["verse_ref"]
            generate_word_timestamps_for_verse(verse_ref)
        
        print(f"✅ Completed processing {len(verses)} verses")
        
    except Exception as e:
        print(f"❌ Error: {e}")
    finally:
        conn.close()

def test_word_timestamps():
    """Test word timestamp retrieval"""
    conn = get_db_connection()
    
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT verse_ref, COUNT(*) as word_count
            FROM word_timestamps 
            WHERE verse_ref LIKE 'john.1.%' 
            GROUP BY verse_ref 
            ORDER BY verse_ref
        """)
        
        results = cursor.fetchall()
        
        print("📊 Word timestamp summary:")
        for row in results:
            print(f"  {row['verse_ref']}: {row['word_count']} words")
        
        # Test specific verse
        cursor.execute("""
            SELECT word, start_ms, end_ms, word_index
            FROM word_timestamps 
            WHERE verse_ref = ? 
            ORDER BY word_index
            LIMIT 5
        """, ("john.1.1",))
        
        words = cursor.fetchall()
        print(f"\n📝 Sample words from john.1.1:")
        for word in words:
            print(f"  {word['word']}: {word['start_ms']}ms - {word['end_ms']}ms")
        
    finally:
        conn.close()

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        command = sys.argv[1]
        
        if command == "generate":
            print("🚀 Generating word timestamps for John Chapter 1...")
            generate_word_timestamps_for_chapter()
        elif command == "test":
            print("🧪 Testing word timestamps...")
            test_word_timestamps()
        elif command.startswith("john.1."):
            print(f"🎯 Processing single verse: {command}")
            generate_word_timestamps_for_verse(command)
        else:
            print("Usage:")
            print("  python generate_word_timestamps.py generate  # Generate all verses")
            print("  python generate_word_timestamps.py test      # Test word timestamps")
            print("  python generate_word_timestamps.py john.1.1  # Process single verse")
    else:
        print("🚀 Generating word timestamps for John Chapter 1...")
        generate_word_timestamps_for_chapter()
        test_word_timestamps()
