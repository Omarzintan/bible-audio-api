#!/usr/bin/env python3
"""
Convert existing MP3 audio files to MP4 format for better seeking support.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from pydub import AudioSegment
import glob

def convert_mp3_to_mp4():
    """Convert all MP3 files in audio directory to MP4"""
    audio_dir = "./audio"
    
    if not os.path.exists(audio_dir):
        print(f"❌ Audio directory not found: {audio_dir}")
        return
    
    mp3_files = glob.glob(os.path.join(audio_dir, "*.mp3"))
    
    if not mp3_files:
        print("❌ No MP3 files found in audio directory")
        return
    
    print(f"🎵 Found {len(mp3_files)} MP3 files to convert...")
    
    for mp3_path in mp3_files:
        try:
            # Generate MP4 path
            mp4_path = mp3_path.replace('.mp3', '.mp4')
            
            # Skip if MP4 already exists
            if os.path.exists(mp4_path):
                print(f"⏭️  MP4 already exists: {os.path.basename(mp4_path)}")
                continue
            
            print(f"🔄 Converting {os.path.basename(mp3_path)} to MP4...")
            
            # Load MP3 and export as MP4
            audio = AudioSegment.from_mp3(mp3_path)
            audio.export(mp4_path, format="mp4")
            
            # Verify conversion
            mp4_size = os.path.getsize(mp4_path)
            mp3_size = os.path.getsize(mp3_path)
            
            print(f"✅ Converted: {os.path.basename(mp3_path)}")
            print(f"   MP3 size: {mp3_size:,} bytes")
            print(f"   MP4 size: {mp4_size:,} bytes")
            print(f"   Size ratio: {mp4_size/mp3_size:.2f}x")
            print()
            
        except Exception as e:
            print(f"❌ Error converting {mp3_path}: {e}")
    
    print("🎊 Conversion complete!")
    print("📍 MP4 files will be served by default for better seeking support")

if __name__ == "__main__":
    convert_mp3_to_mp4()
