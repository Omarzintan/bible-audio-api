"""
Skateboard: local TTS audio generation using kokoro-onnx.

Tests generating a single Bible chapter (default: John 1) to a WAV file.
Requires the kokoro model files alongside this script (or at MODEL_DIR):
  - kokoro-v1.0.onnx
  - voices-v1.0.bin

Download from:
  https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0

Usage:
    python skateboard_kokoro.py
    python skateboard_kokoro.py --book john --chapter 3 --voice af_heart
"""

from src.bible_ingestion import BibleIngestion
import argparse
import os
import sys
import time

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MODEL_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(MODEL_DIR, "kokoro-v1.0.onnx")
VOICES_PATH = os.path.join(MODEL_DIR, "voices-v1.0.bin")
OUTPUT_DIR = os.path.join(MODEL_DIR, "skateboard_output")


def check_model_files():
    missing = [p for p in (MODEL_PATH, VOICES_PATH) if not os.path.exists(p)]
    if missing:
        print("❌ Missing model files:")
        for p in missing:
            print(f"   {p}")
        print("\nDownload from:")
        print("  https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0")
        sys.exit(1)


def get_verses(book: str, chapter: int) -> list[str]:
    with BibleIngestion() as bible:
        verses = bible.get_chapter_verses(book, chapter)
    if not verses:
        print(f"❌ No verses found for {book} {chapter}. Check Bible DB path.")
        sys.exit(1)
    return verses


def generate_audio(text: str, kokoro, voice: str, speed: float = 1.0, trim: bool = True, lang: str = "en-us") -> np.ndarray:
    samples, sample_rate = kokoro.create(
        text, voice=voice, speed=speed, lang=lang, trim=trim)
    return samples, sample_rate


def main():
    parser = argparse.ArgumentParser(description="Kokoro-ONNX TTS skateboard")
    parser.add_argument("--book",    default="john",
                        help="Bible book ID (default: john)")
    parser.add_argument("--chapter", default=1, type=int,
                        help="Chapter number (default: 1)")
    parser.add_argument("--voice",   default="af_heart",
                        help="Kokoro voice (default: af_heart)")
    parser.add_argument("--speed",   default=1.0, type=float,
                        help="Speaking speed multiplier (default: 1.0, slower: 0.8, faster: 1.2)")
    parser.add_argument("--no-trim", action="store_true",
                        help="Disable silence trimming between sentences (adds more natural pauses)")
    parser.add_argument("--lang",    default="en-us",
                        help="Phonemization language (default: en-us, british: en-gb)")
    args = parser.parse_args()

    check_model_files()

    print(f"📖 Loading {args.book.title()} chapter {args.chapter}...")
    verses = get_verses(args.book, args.chapter)
    full_text = " ".join(verses)
    print(f"✅ {len(verses)} verses loaded ({len(full_text)} chars)")

    print(f"\n🔧 Loading Kokoro model...")
    from kokoro_onnx import Kokoro
    kokoro = Kokoro(MODEL_PATH, VOICES_PATH)
    print("✅ Model loaded")

    print(f"\n🎙️  Generating audio with voice '{args.voice}'...")
    t0 = time.time()
    trim = not args.no_trim
    samples, sample_rate = generate_audio(
        full_text, kokoro, args.voice, args.speed, trim=trim, lang=args.lang)
    elapsed = time.time() - t0
    duration = len(samples) / sample_rate
    print(f"✅ Generated {duration:.1f}s of audio in {elapsed:.1f}s "
          f"(RTF: {elapsed/duration:.2f}x)")

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    suffix = f"_speed{args.speed}{'_notrim' if args.no_trim else ''}"
    out_path = os.path.join(
        OUTPUT_DIR, f"{args.book}_{args.chapter}_{args.voice}{suffix}.wav")
    sf.write(out_path, samples, sample_rate)
    print(f"\n💾 Saved → {out_path}")


if __name__ == "__main__":
    main()
