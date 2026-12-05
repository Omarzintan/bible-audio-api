#!/usr/bin/env python3
"""
Test script for segment-aware Bible Audio API endpoints
Tests both single-segment and cross-segment verse info responses
"""
import requests
import time
import json

BASE_URL = "http://localhost:8000"

def test_segment_aware_info_endpoint():
    print("🧪 Testing Segment-Aware Verse Info Endpoint...")
    
    # Test health check first
    print("\n1. Health Check:")
    try:
        response = requests.get(f"{BASE_URL}/api/health")
        print(f"   ✅ {response.json()}")
    except Exception as e:
        print(f"   ❌ {e}")
        return
    
    # Test single-segment verse info (normal chapter)
    print("\n2. Single-Segment Verse Info (John 1:1-3):")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/1-3/info?include_words=true")
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ Status: {response.status_code}")
            print(f"   📊 Segments: {data.get('segments', 'N/A')}")
            print(f"   📚 Verse count: {data.get('verse_count', 'N/A')}")
            print(f"   📋 Sample verse: {data['verses'][0]['verse_ref']}")
            print(f"   ⏱️  Timing: {data['verses'][0]['start_ms']}ms - {data['verses'][0]['end_ms']}ms")
            
            # Check word timestamps
            if data['verses'][0].get('words'):
                word_count = len(data['verses'][0]['words'])
                print(f"   🔤 Word count: {word_count}")
                if word_count > 0:
                    first_word = data['verses'][0]['words'][0]
                    print(f"   🔤 First word: '{first_word['word']}' ({first_word['start_ms']}ms - {first_word['end_ms']}ms)")
            
            # Verify single segment
            if data.get('segments') == 1:
                print("   ✅ Correctly detected as single segment")
            else:
                print(f"   ⚠️  Expected 1 segment, got {data.get('segments')}")
        else:
            print(f"   ❌ Status: {response.status_code}")
            print(f"   ❌ Response: {response.text}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    # Test cross-segment verse info (1 Kings 8 - spans segments)
    print("\n3. Cross-Segment Verse Info (1 Kings 8:30-40):")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/1kgs/8/30-40/info?include_words=true")
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ Status: {response.status_code}")
            print(f"   📊 Segments: {data.get('segments', 'N/A')}")
            print(f"   📚 Verse count: {data.get('verse_count', 'N/A')}")
            
            # Check timing progression
            verses = data['verses']
            first_verse = verses[0]
            last_verse = verses[-1]
            
            print(f"   📋 First verse: {first_verse['verse_ref']} ({first_verse['start_ms']}ms - {first_verse['end_ms']}ms)")
            print(f"   📋 Last verse: {last_verse['verse_ref']} ({last_verse['start_ms']}ms - {last_verse['end_ms']}ms)")
            
            # Verify multiple segments
            if data.get('segments', 0) > 1:
                print(f"   ✅ Correctly detected as {data.get('segments')} segments")
                
                # Check for timing offset (should be > 650ms between segments)
                segment_boundary_found = False
                for i, verse in enumerate(verses[:-1]):
                    next_verse = verses[i + 1]
                    # Check if we crossed segment boundary (large jump in timing)
                    timing_gap = next_verse['start_ms'] - verse['end_ms']
                    if timing_gap > 500:  # More than 500ms gap suggests segment boundary
                        segment_boundary_found = True
                        print(f"   🔄 Segment boundary detected between {verse['verse_ref']} and {next_verse['verse_ref']}")
                        print(f"   ⏱️  Timing gap: {timing_gap}ms (includes 650ms pause)")
                        break
                
                if not segment_boundary_found:
                    print("   ⚠️  No clear segment boundary detected in timing")
            else:
                print(f"   ⚠️  Expected multiple segments, got {data.get('segments')}")
            
            # Check word timestamps with offsets
            if verses and verses[0].get('words'):
                word_count = len(verses[0]['words'])
                print(f"   🔤 First verse word count: {word_count}")
                if word_count > 0:
                    first_word = verses[0]['words'][0]
                    print(f"   🔤 First word: '{first_word['word']}' ({first_word['start_ms']}ms - {first_word['end_ms']}ms)")
        else:
            print(f"   ❌ Status: {response.status_code}")
            print(f"   ❌ Response: {response.text}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    # Test single-segment within long chapter (1 Kings 8:10-20)
    print("\n4. Single-Segment within Long Chapter (1 Kings 8:10-20):")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/1kgs/8/10-20/info")
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ Status: {response.status_code}")
            print(f"   📊 Segments: {data.get('segments', 'N/A')}")
            print(f"   📚 Verse count: {data.get('verse_count', 'N/A')}")
            
            # Should be single segment even though it's a long chapter
            if data.get('segments') == 1:
                print("   ✅ Correctly detected as single segment within long chapter")
            else:
                print(f"   ⚠️  Expected 1 segment, got {data.get('segments')}")
                
            # Check timing continuity
            verses = data['verses']
            timing_gaps = []
            for i, verse in enumerate(verses[:-1]):
                next_verse = verses[i + 1]
                gap = next_verse['start_ms'] - verse['end_ms']
                timing_gaps.append(gap)
            
            avg_gap = sum(timing_gaps) / len(timing_gaps) if timing_gaps else 0
            print(f"   ⏱️  Average timing gap between verses: {avg_gap:.1f}ms")
            
        else:
            print(f"   ❌ Status: {response.status_code}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    # Test edge case: single verse in segment 2
    print("\n5. Single Verse in Second Segment (1 Kings 8:34):")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/1kgs/8/34/info")
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ Status: {response.status_code}")
            print(f"   📊 Segments: {data.get('segments', 'N/A')}")
            print(f"   📚 Verse count: {data.get('verse_count', 'N/A')}")
            
            verse = data['verses'][0]
            print(f"   📋 Verse: {verse['verse_ref']}")
            print(f"   ⏱️  Timing: {verse['start_ms']}ms - {verse['end_ms']}ms")
            
            # Should have timing offset (since it's in segment 2)
            if verse['start_ms'] > 30000:  # Rough estimate for segment 2 start
                print("   ✅ Timing offset applied correctly for segment 2 verse")
            else:
                print("   ⚠️  Timing may not have correct offset for segment 2")
                
        else:
            print(f"   ❌ Status: {response.status_code}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    print("\n🎉 Segment-aware API testing completed!")

def test_audio_consistency():
    """Test that audio and info endpoints return consistent timing"""
    print("\n🔄 Testing Audio-Info Consistency...")
    
    test_cases = [
        ("john", 1, 1, 3),      # Single segment
        ("1kgs", 8, 30, 40),     # Cross segment
    ]
    
    for book, chapter, start_verse, end_verse in test_cases:
        print(f"\n📊 Testing {book} {chapter}:{start_verse}-{end_verse}:")
        
        try:
            # Get info endpoint
            info_response = requests.get(f"{BASE_URL}/api/verses/{book}/{chapter}/{start_verse}-{end_verse}/info")
            info_data = info_response.json()
            
            # Get audio endpoint
            audio_response = requests.get(f"{BASE_URL}/api/verses/{book}/{chapter}/{start_verse}-{end_verse}/audio")
            
            if info_response.status_code == 200 and audio_response.status_code == 200:
                verses = info_data['verses']
                total_duration = verses[-1]['end_ms'] - verses[0]['start_ms']
                audio_size = len(audio_response.content)
                
                print(f"   ✅ Info: {len(verses)} verses, {total_duration}ms total")
                print(f"   ✅ Audio: {audio_size} bytes")
                print(f"   📊 Segments: {info_data.get('segments', 'N/A')}")
                
                # Rough sanity check: audio should be proportional to duration
                duration_seconds = total_duration / 1000
                estimated_size = duration_seconds * 16000  # Rough estimate for 128kbps
                size_ratio = audio_size / estimated_size
                
                if 0.5 < size_ratio < 3.0:  # Allow some variance
                    print("   ✅ Audio size seems reasonable for duration")
                else:
                    print(f"   ⚠️  Audio size unusual: {size_ratio:.2f}x expected")
            else:
                print(f"   ❌ Info: {info_response.status_code}, Audio: {audio_response.status_code}")
                
        except Exception as e:
            print(f"   ❌ {e}")

if __name__ == "__main__":
    print("🚀 Starting Segment-Aware API Tests...")
    print("Make sure the server is running with: python src/api.py")
    print("Waiting 2 seconds for server to start...")
    time.sleep(2)
    
    test_segment_aware_info_endpoint()
    test_audio_consistency()
    
    print("\n🎉 All tests completed!")
