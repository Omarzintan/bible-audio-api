"""
📊 Tricycle Progress Tracker
Real-time progress tracking and dashboard for Bible audio processing
"""

import logging
import time
from typing import Dict, List, Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ChapterStats:
    """Statistics for a single chapter"""
    status: str = "pending"  # pending, synthesizing, aligning, saving, completed, failed
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    word_count: int = 0
    duration_ms: int = 0
    confidence_avg: float = 0.0
    alignment_coverage: float = 0.0
    retries: int = 0
    error: Optional[str] = None


class ProgressTracker:
    """📊 Enhanced Progress Tracking with Real-time Dashboard"""

    def __init__(self, total_chapters: int, config: Dict):
        self.total_chapters = total_chapters
        self.config = config
        self.start_time = time.time()
        self.chapter_stats: Dict[int, ChapterStats] = {}
        self.quality_metrics: Dict[int, Dict] = {}

        # Initialize stats for all chapters
        for chapter in config["chapters"]:
            self.chapter_stats[chapter] = ChapterStats()

    def start_chapter(self, chapter: int):
        """Start processing a chapter"""
        self.chapter_stats[chapter].status = "synthesizing"
        self.chapter_stats[chapter].start_time = time.time()
        self._print_dashboard()

    def update_chapter_progress(self, chapter: int, status: str, message: str = ""):
        """Update chapter status and message"""
        self.chapter_stats[chapter].status = status
        self._print_dashboard()

    def complete_chapter(self, chapter: int, stats: Dict):
        """Mark chapter as completed with stats"""
        chapter_stats = self.chapter_stats[chapter]
        chapter_stats.status = "completed"
        chapter_stats.end_time = time.time()
        chapter_stats.word_count = stats.get("word_count", 0)
        chapter_stats.duration_ms = stats.get("duration_ms", 0)
        chapter_stats.confidence_avg = stats.get("confidence_avg", 0.0)
        chapter_stats.alignment_coverage = stats.get("alignment_coverage", 0.0)
        self._print_dashboard()

    def fail_chapter(self, chapter: int, error: str, retry: bool = True):
        """Mark chapter as failed"""
        self.chapter_stats[chapter].status = "failed"
        self.chapter_stats[chapter].error = error
        if retry:
            self.chapter_stats[chapter].retries += 1
        else:
            logger.error(f"Chapter {chapter} failed permanently: {error}")
        self._print_dashboard()

    def record_quality_metrics(self, chapter: int, metrics: Dict):
        """Record quality metrics for a chapter"""
        self.quality_metrics[chapter] = metrics

    def get_retry_count(self, chapter: int) -> int:
        """Get retry count for a chapter"""
        return self.chapter_stats[chapter].retries

    def _get_status_icon(self, status: str) -> str:
        """Get icon for status"""
        icons = {
            "pending": "⏳",
            "synthesizing": "🎤",
            "aligning": "🔄",
            "saving": "💾",
            "completed": "✅",
            "failed": "❌"
        }
        return icons.get(status, "❓")

    def _get_quality_icon(self, confidence: float) -> str:
        """Get quality icon based on confidence score"""
        if confidence >= 0.8:
            return "🟢"
        elif confidence >= 0.6:
            return "🟡"
        else:
            return "🔴"

    def _print_dashboard(self):
        """Print real-time progress dashboard"""
        elapsed = time.time() - self.start_time

        # Clear screen (works on most terminals)
        print("\033[2J\033[H", end="")

        print("🚲 TRICYCLE ALIGNMENT DASHBOARD")
        print("=" * 50)

        # Overall progress
        completed = sum(1 for stats in self.chapter_stats.values()
                        if stats.status == "completed")
        failed = sum(1 for stats in self.chapter_stats.values()
                     if stats.status == "failed")
        in_progress = sum(1 for stats in self.chapter_stats.values()
                          if stats.status in ["synthesizing", "aligning", "saving"])

        progress_pct = (completed / self.total_chapters) * 100

        print(
            f"📊 Overall Progress: {completed}/{self.total_chapters} chapters ({progress_pct:.1f}%)")
        print(f"⏱️  Elapsed Time: {elapsed/60:.1f}m")
        print(
            f"🔄 Active: {in_progress} | ✅ Completed: {completed} | ❌ Failed: {failed}")

        # Chapter list with status
        print(f"\n📋 Chapter Status:")
        for chapter in self.config["chapters"]:
            if chapter in self.chapter_stats:
                stats = self.chapter_stats[chapter]
                icon = self._get_status_icon(stats.status)
                word_count = stats.word_count
                duration_s = stats.duration_ms / 1000 if stats.duration_ms else 0
                confidence = stats.confidence_avg
                quality_icon = self._get_quality_icon(confidence)

                retry_text = f" ({stats.retries} retries)" if stats.retries > 0 else ""

                if stats.status == "completed":
                    print(
                        f"  {icon} Chapter {chapter}: ✅ {word_count} words, {duration_s:.1f}s audio {quality_icon}{confidence:.2f}{retry_text}")
                elif stats.status == "failed":
                    print(
                        f"  {icon} Chapter {chapter}: FAILED{retry_text} - {stats.error}")
                else:
                    print(
                        f"  {icon} Chapter {chapter}: {stats.status.replace('_', ' ').title()}...")

        print("\n" + "=" * 50)

    def print_final_summary(self):
        """Print final processing summary"""
        elapsed = time.time() - self.start_time

        print("\n🎊 TRICYCLE ALIGNMENT - FINAL SUMMARY")
        print("=" * 50)

        # Success rate
        completed = sum(1 for stats in self.chapter_stats.values()
                        if stats.status == "completed")
        failed = sum(1 for stats in self.chapter_stats.values()
                     if stats.status == "failed")
        success_rate = (completed / self.total_chapters) * 100

        print(
            f"✅ Success Rate: {completed}/{self.total_chapters} chapters ({success_rate:.1f}%)")

        # Quality summary
        if self.quality_metrics:
            confidences = [m.get("confidence_avg", 0) for m in self.quality_metrics.values()
                           if m.get("confidence_avg", 0) > 0]
            if confidences:
                avg_confidence = sum(confidences) / len(confidences)
                min_confidence = min(confidences)
                max_confidence = max(confidences)

                print(f"\n📊 Quality Summary:")
                print(f"  🎯 Average Confidence: {avg_confidence:.3f}")
                print(
                    f"  📈 Confidence Range: {min_confidence:.3f} - {max_confidence:.3f}")

                # Threshold compliance
                threshold = self.config.get("quality_threshold", 0.8)
                compliant = sum(1 for c in confidences if c >= threshold)
                compliance_rate = (compliant / len(confidences)) * 100
                print(
                    f"  ✅ Threshold Compliance: {compliance_rate:.1f}% (≥ {threshold})")

                # Quality warnings
                warnings = [ch for ch, m in self.quality_metrics.items()
                            if m.get("confidence_avg", 0) < threshold and m.get("confidence_avg", 0) > 0]
                if warnings:
                    print(f"  ⚠️  Quality Warnings: {len(warnings)}")
                    for ch in warnings:
                        conf = self.quality_metrics[ch]["confidence_avg"]
                        print(
                            f"    📖 Chapter {ch}: confidence_avg {conf:.3f} < {threshold}")

        print(f"\n⏱️  Total Processing Time: {elapsed/60:.1f}m")

        # Per-chapter breakdown
        print(f"\n📊 Per-Chapter Breakdown:")
        for chapter in sorted(self.chapter_stats.keys()):
            stats = self.chapter_stats[chapter]
            if stats.status == "completed":
                duration_s = stats.duration_ms / 1000 if stats.duration_ms else 0
                processing_time = (
                    stats.end_time - stats.start_time) if stats.end_time and stats.start_time else 0
                print(
                    f"  ✅ Chapter {chapter}: {stats.word_count} words, {duration_s:.1f}s audio, {processing_time:.1f}s processing")

        print(f"\n🎯 Ready for API testing!")
        print("🔥 Run: python src/api.py")
        print("=" * 50)
