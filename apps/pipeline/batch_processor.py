#!/usr/bin/env python3
"""
🚀 Batch Bible Audio Processor
Command-line interface for batch processing Bible chapters with tracking
"""

from tricycle_alignment import run_with_config
import argparse
import json
import os
import sys
import uuid
from datetime import datetime
from typing import Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def load_processing_log() -> Dict:
    """Load or create processing log file"""
    try:
        with open('processing_log.json', 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        return {"runs": {}, "failed_chapters": []}


def save_processing_log(log_data: Dict):
    """Save processing log file"""
    with open('processing_log.json', 'w') as f:
        json.dump(log_data, f, indent=2)


def log_run_result(run_id: str, config: Dict, results: Dict, status: str = "completed", error: str = None):
    """Log the result of a processing run"""
    log_data = load_processing_log()

    # Calculate summary
    total_chapters = len(config['chapters'])
    successful = len([r for r in results.values()
                     if r.get('status') == 'success'])
    failed = len([r for r in results.values() if r.get('status') == 'failed'])

    # Log the run
    log_data['runs'][run_id] = {
        "timestamp": datetime.now().isoformat(),
        "book": config['book'],
        "chapters": config['chapters'],
        "version": config.get('bible_version', 'kjv'),
        "voice_id": config.get('elevenlabs_voice_id', 'default'),
        "status": status,
        "error": error,
        "results": results,
        "summary": {
            "total": total_chapters,
            "successful": successful,
            "failed": failed,
            "success_rate": (successful / total_chapters * 100) if total_chapters > 0 else 0
        }
    }

    # Update failed chapters list
    for chapter, result in results.items():
        if result.get('status') == 'failed':
            failed_chapter = {
                "book": config['book'],
                "chapter": int(chapter),
                "version": config.get('bible_version', 'kjv'),
                "voice_id": config.get('elevenlabs_voice_id', 'default'),
                "error": result.get('error', 'Unknown error'),
                "retry_count": result.get('retry_count', 0),
                "last_attempt": datetime.now().isoformat(),
                "run_id": run_id
            }

            # Remove existing entry for this chapter if it exists
            log_data['failed_chapters'] = [
                fc for fc in log_data['failed_chapters']
                if not (fc['book'] == config['book'] and fc['chapter'] == int(chapter))
            ]

            # Add new failed entry
            log_data['failed_chapters'].append(failed_chapter)

    save_processing_log(log_data)


def parse_chapters(chapters_str: str) -> List[int]:
    """Parse chapter string like '1-3,6,8-10' into list of integers"""
    chapters = []

    for part in chapters_str.split(','):
        part = part.strip()
        if '-' in part:
            # Range like '1-3'
            start, end = map(int, part.split('-'))
            chapters.extend(range(start, end + 1))
        else:
            # Single chapter like '6'
            chapters.append(int(part))

    return sorted(list(set(chapters)))  # Remove duplicates and sort


def run_batch_with_tracking(config: Dict) -> str:
    """Run batch processing with tracking"""
    run_id = str(uuid.uuid4())[:8]

    print(f"🚀 Starting Batch Run {run_id}")
    print(f"📚 Book: {config['book']}")
    print(f"📖 Chapters: {config['chapters']}")
    print(f"📖 Version: {config.get('bible_version', 'kjv')}")
    backend = config.get('tts_backend', 'elevenlabs')
    if backend == 'kokoro':
        print(
            f"�️  TTS: Kokoro ({config.get('kokoro_voice', 'bm_george')} @ {config.get('kokoro_speed', 0.85)}x)")
    else:
        print(
            f"�🎤 TTS: ElevenLabs (voice: {config.get('elevenlabs_voice_id', 'default')})")

    try:
        # Run the processing and capture results
        run_with_config(config, run_id)

        # For now, we'll infer success from the fact that no exception was raised
        results = {}
        for chapter in config['chapters']:
            # Check if audio file was created (simple success check)

            # Construct the actual audio file path
            audio_path = f"audio/m4a/{config.get('bible_version', 'kjv')}/default/{config['book']}/{config['book']}_{chapter}.m4a"

            if os.path.exists(audio_path):
                results[str(chapter)] = {"status": "success"}
            else:
                results[str(chapter)] = {
                    "status": "failed", "error": "Audio file not found"}

        # Log successful completion
        log_run_result(run_id, config, results, status="completed")

        print(f"✅ Batch Run {run_id} completed successfully")
        return run_id

    except Exception as e:
        print(f"❌ Batch Run {run_id} failed: {e}")

        # Log the failure
        log_run_result(run_id, config, {}, status="failed", error=str(e))
        raise


def print_processing_summary(run_id: str):
    """Print summary of processing run results from JSON log"""
    log_data = load_processing_log()

    if run_id not in log_data['runs']:
        print(f"❌ No results found for run {run_id}")
        return

    run_data = log_data['runs'][run_id]
    summary = run_data['summary']

    print(f"\n📊 Run {run_id} Summary:")
    print("=" * 50)
    print(f"📚 Book: {run_data['book']} ({run_data['version']})")
    print(f"🗓️  Date: {run_data['timestamp']}")
    print(f"✅ Successful: {summary['successful']}/{summary['total']} chapters")
    print(f"❌ Failed: {summary['failed']}/{summary['total']} chapters")
    print(f"📈 Success Rate: {summary['success_rate']:.1f}%")

    if run_data['results']:
        print(f"\n📋 Chapter Details:")
        for chapter, result in run_data['results'].items():
            status_icon = "✅" if result.get('status') == 'success' else "❌"
            quality_str = f" (Quality: {result.get('quality', 0):.2f})" if result.get(
                'quality') else ""
            time_str = f" ({result.get('time', 0):.1f}s)" if result.get(
                'time') else ""
            error_str = f" - {result.get('error', '')}" if result.get(
                'error') else ""

            print(
                f"   {status_icon} Chapter {chapter}{quality_str}{time_str}{error_str}")


def get_failed_chapters(book: str = None, version: str = None, limit: int = None) -> List[Dict]:
    """Get list of failed chapters for regeneration"""
    log_data = load_processing_log()
    failed = log_data['failed_chapters']

    # Filter by book and version if specified
    if book:
        failed = [fc for fc in failed if fc['book'] == book]
    if version:
        failed = [fc for fc in failed if fc['version'] == version]

    # Sort by retry count (fewest retries first)
    failed.sort(key=lambda x: x['retry_count'])

    # Apply limit if specified
    if limit:
        failed = failed[:limit]

    return failed


def regenerate_failed_chapters(book: str = None, version: str = None, max_retries: int = 3, dry_run: bool = False):
    """Regenerate chapters that previously failed"""
    failed_chapters = get_failed_chapters(book, version)

    if not failed_chapters:
        print("✅ No failed chapters found!")
        return

    print(f"🔄 Found {len(failed_chapters)} failed chapters to regenerate:")

    for fc in failed_chapters:
        if fc['retry_count'] >= max_retries:
            print(
                f"⏭️  Skipping {fc['book']} {fc['chapter']} (max retries reached: {fc['retry_count']})")
            continue

        print(
            f"🔄 Regenerating {fc['book']} {fc['chapter']} (attempt {fc['retry_count'] + 1})")
        print(f"   Previous error: {fc['error']}")

        if dry_run:
            print(f"   🏃 DRY RUN - Would regenerate")
            continue

        config = {
            'book': fc['book'],
            'chapters': [fc['chapter']],
            'bible_version': fc['version'],
            'elevenlabs_voice_id': fc['voice_id'],
            'regenerate_existing_audio': True
        }

        try:
            run_batch_with_tracking(config)
        except Exception as e:
            print(
                f"❌ Regeneration failed for {fc['book']} {fc['chapter']}: {e}")


def main():
    """Main CLI interface"""
    parser = argparse.ArgumentParser(
        description="Batch Bible Audio Processor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process single chapter
  python batch_processor.py --book john --chapters 1

  # Process chapter range
  python batch_processor.py --book john --chapters 1-5

  # Process multiple ranges
  python batch_processor.py --book john --chapters 1-3,6-10

  # Process with custom settings
  python batch_processor.py --book john --chapters 1-3 --version esv --parallel --max-concurrent 3

  # Show run summary
  python batch_processor.py --summary abc12345

  # List failed chapters
  python batch_processor.py --failed

  # Regenerate failed chapters
  python batch_processor.py --regenerate-failed --max-retries 5

  # Dry run regeneration
  python batch_processor.py --regenerate-failed --dry-run
        """
    )

    # Processing arguments
    parser.add_argument('--book', type=str,
                        help='Book ID (e.g., john, genesis)')
    parser.add_argument('--chapters', type=str,
                        help='Chapters to process (e.g., 1-3,6,8-10)')
    parser.add_argument('--version', type=str, default='kjv',
                        help='Bible version (default: kjv)')

    # Processing options
    parser.add_argument('--parallel', action='store_true',
                        help='Enable parallel processing')
    parser.add_argument('--max-concurrent', type=int, default=2,
                        help='Max concurrent chapters (default: 2)')
    parser.add_argument('--regenerate', action='store_true',
                        help='Regenerate existing audio')
    parser.add_argument('--skip-existing', action='store_true',
                        help='Skip already processed chapters')

    # TTS backend
    parser.add_argument('--tts-backend', type=str, default='elevenlabs',
                        choices=['elevenlabs', 'kokoro'],
                        help='TTS backend to use (default: elevenlabs)')

    # ElevenLabs settings
    parser.add_argument('--voice-id', type=str, help='ElevenLabs voice ID')

    # Kokoro settings
    parser.add_argument('--kokoro-voice', type=str, default='bm_george',
                        help='Kokoro voice name (default: bm_george)')
    parser.add_argument('--kokoro-speed', type=float, default=0.85,
                        help='Kokoro speaking speed (default: 0.85)')
    parser.add_argument('--kokoro-keep-wav', action='store_true',
                        help='Keep WAV files after M4A conversion (default: delete)')
    parser.add_argument('--alignment-only', action='store_true',
                        help='Skip TTS generation, run alignment on existing audio files only')
    parser.add_argument('--force-realignment', action='store_true',
                        help='Re-run alignment even if timestamps already exist in the DB')

    # Management commands
    parser.add_argument('--summary', type=str, help='Show summary of run ID')
    parser.add_argument('--failed', action='store_true',
                        help='List failed chapters')
    parser.add_argument('--regenerate-failed',
                        action='store_true', help='Regenerate failed chapters')
    parser.add_argument('--max-retries', type=int, default=3,
                        help='Max retries for regeneration (default: 3)')
    parser.add_argument('--dry-run', action='store_true',
                        help='Show what would be done without executing')

    args = parser.parse_args()

    # Handle management commands
    if args.summary:
        print_processing_summary(args.summary)
        return

    if args.failed:
        failed = get_failed_chapters()
        if failed:
            print(f"📋 Failed Chapters ({len(failed)}):")
            for fc in failed:
                print(
                    f"   {fc['book']} {fc['chapter']} ({fc['version']}/{fc['voice_id']}): {fc['error']} (retries: {fc['retry_count']})")
        else:
            print("✅ No failed chapters found!")
        return

    if args.regenerate_failed:
        regenerate_failed_chapters(
            max_retries=args.max_retries, dry_run=args.dry_run)
        return

    # Validate processing arguments
    if not args.book or not args.chapters:
        parser.error("--book and --chapters are required for processing")

    # Build configuration
    config = {
        'book': args.book,
        'chapters': parse_chapters(args.chapters),
        'bible_version': args.version,
        'parallel_processing': args.parallel,
        'max_concurrent': args.max_concurrent,
        'regenerate_existing_audio': args.regenerate,
        'skip_existing': args.skip_existing,
    }

    # Add TTS backend settings
    config['tts_backend'] = args.tts_backend
    if args.voice_id:
        config['elevenlabs_voice_id'] = args.voice_id
        config['voice_alias'] = args.voice_id
    if args.tts_backend == 'kokoro':
        config['kokoro_voice'] = args.kokoro_voice
        config['kokoro_speed'] = args.kokoro_speed
        config['kokoro_keep_wav'] = args.kokoro_keep_wav
    config['alignment_only'] = args.alignment_only
    config['force_realignment'] = args.force_realignment

    # Dry run mode
    if args.dry_run:
        print("🏃 DRY RUN MODE")
        print(f"Would process: {config}")
        return

    # Run the batch processing
    try:
        run_id = run_batch_with_tracking(config)
        print(f"\n🎉 Batch processing completed!")
        print(f"📊 View summary: python batch_processor.py --summary {run_id}")
    except Exception as e:
        print(f"❌ Batch processing failed: {e}")
        return 1


if __name__ == "__main__":
    exit(main())
