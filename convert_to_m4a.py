#!/usr/bin/env python3
"""
Convert existing MP3 audio files to M4A format for better seeking support and universal compatibility.
"""

import glob
from pydub import AudioSegment
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))


def convert_mp3_to_m4a():
    """Convert all MP3 files in audio directory to M4A"""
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
            # Generate M4A path
            m4a_path = mp3_path.replace('.mp3', '.m4a')

            # Skip if M4A already exists
            if os.path.exists(m4a_path):
                print(f"⏭️  M4A already exists: {os.path.basename(m4a_path)}")
                continue

            print(f"🔄 Converting {os.path.basename(mp3_path)} to M4A...")

            # Load MP3 and export as M4A (MP4 container with AAC codec)
            audio = AudioSegment.from_mp3(mp3_path)
            audio.export(m4a_path, format="mp4", codec="aac")

            # Verify conversion
            m4a_size = os.path.getsize(m4a_path)
            mp3_size = os.path.getsize(mp3_path)

            print(f"✅ Converted: {os.path.basename(mp3_path)}")
            print(f"   MP3 size: {mp3_size:,} bytes")
            print(f"   M4A size: {m4a_size:,} bytes")
            print(f"   Size ratio: {m4a_size/mp3_size:.2f}x")
            print()

        except Exception as e:
            print(f"❌ Error converting {mp3_path}: {e}")

    print("🎊 Conversion complete!")
    print("📍 M4A files will be served by default for better seeking and universal compatibility")


if __name__ == "__main__":
    convert_mp3_to_m4a()
