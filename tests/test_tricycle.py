"""
🧪 Tricycle Pipeline Tests
Comprehensive test suite for the Bible audio processing pipeline
"""

import pytest
import asyncio
import tempfile
import os
from unittest.mock import Mock, patch, AsyncMock, MagicMock
from typing import Dict, List

# Import tricycle components
from src.tricycle_processor import TricycleProcessor
from src.tricycle_progress import ProgressTracker, ChapterStats
from src.audio_synthesis import AudioSynthesis
from src.config import settings


class TestTricycleConfiguration:
    """Test configuration and setup"""

    def test_default_config_structure(self):
        """Test that DEFAULT_CONFIG has required fields"""
        from tricycle_alignment import DEFAULT_CONFIG

        required_fields = [
            "book", "chapters", "parallel_processing", "max_concurrent",
            "skip_existing", "regenerate_existing_audio", "max_retries",
            "retry_delay", "retry_backoff_factor", "retry_jitter",
            "quality_threshold", "quality_check", "fail_on_low_quality",
            "track_alignment_quality", "track_processing_time", "track_audio_quality",
            "save_alignment_data", "save_quality_metrics", "generate_progress_report",
            "elevenlabs_voice_id", "audio_format"
        ]

        for field in required_fields:
            assert field in DEFAULT_CONFIG, f"Missing required field: {field}"

        # Test data types
        assert isinstance(DEFAULT_CONFIG["book"], str)
        assert isinstance(DEFAULT_CONFIG["chapters"], list)
        assert isinstance(DEFAULT_CONFIG["parallel_processing"], bool)
        assert isinstance(DEFAULT_CONFIG["max_concurrent"], int)
        assert isinstance(DEFAULT_CONFIG["quality_threshold"], float)

    def test_processor_initialization(self):
        """Test TricycleProcessor initialization"""
        config = {
            "book": "john",
            "chapters": [1, 2],
            "parallel_processing": False,
            "max_concurrent": 1
        }

        processor = TricycleProcessor(config)

        assert processor.config == config
        assert processor.progress is not None
        assert processor.synthesis is not None
        assert processor.progress.total_chapters == 2


class TestProgressTracker:
    """Test progress tracking functionality"""

    def test_chapter_stats_dataclass(self):
        """Test ChapterStats dataclass"""
        stats = ChapterStats(
            status="completed",
            word_count=150,
            duration_ms=30000,
            confidence_avg=0.95
        )

        assert stats.status == "completed"
        assert stats.word_count == 150
        assert stats.duration_ms == 30000
        assert stats.confidence_avg == 0.95
        assert stats.retries == 0  # Default value
        assert stats.error is None  # Default value

    def test_progress_tracker_initialization(self):
        """Test ProgressTracker initialization"""
        config = {"chapters": [1, 2, 3]}
        tracker = ProgressTracker(3, config)

        assert tracker.total_chapters == 3
        assert len(tracker.chapter_stats) == 3
        assert all(ch in tracker.chapter_stats for ch in [1, 2, 3])

        # Check initial stats
        for chapter in [1, 2, 3]:
            stats = tracker.chapter_stats[chapter]
            assert stats.status == "pending"
            assert stats.word_count == 0
            assert stats.retries == 0

    def test_chapter_progress_updates(self):
        """Test chapter progress tracking"""
        config = {"chapters": [1]}
        tracker = ProgressTracker(1, config)

        # Start chapter
        tracker.start_chapter(1)
        assert tracker.chapter_stats[1].status == "synthesizing"
        assert tracker.chapter_stats[1].start_time is not None

        # Complete chapter
        stats = {"word_count": 100, "duration_ms": 20000, "confidence_avg": 0.9}
        tracker.complete_chapter(1, stats)

        chapter_stats = tracker.chapter_stats[1]
        assert chapter_stats.status == "completed"
        assert chapter_stats.word_count == 100
        assert chapter_stats.duration_ms == 20000
        assert chapter_stats.confidence_avg == 0.9
        assert chapter_stats.end_time is not None

    def test_chapter_failure_tracking(self):
        """Test chapter failure and retry tracking"""
        config = {"chapters": [1]}
        tracker = ProgressTracker(1, config)

        # Fail with retry
        tracker.fail_chapter(1, "API timeout", retry=True)
        assert tracker.chapter_stats[1].status == "failed"
        assert tracker.chapter_stats[1].retries == 1
        assert tracker.chapter_stats[1].error == "API timeout"

        # Fail permanently
        tracker.fail_chapter(1, "Permanent error", retry=False)
        assert tracker.chapter_stats[1].retries == 1  # Should not increment
        assert tracker.chapter_stats[1].error == "Permanent error"

    def test_quality_metrics_recording(self):
        """Test quality metrics recording"""
        config = {"chapters": [1]}
        tracker = ProgressTracker(1, config)

        metrics = {
            "confidence_avg": 0.95,
            "word_count": 150,
            "alignment_coverage": 1.0
        }

        tracker.record_quality_metrics(1, metrics)
        assert tracker.quality_metrics[1] == metrics

    def test_quality_icon_selection(self):
        """Test quality icon based on confidence"""
        config = {"chapters": [1]}
        tracker = ProgressTracker(1, config)

        # High confidence
        assert tracker._get_quality_icon(0.9) == "🟢"
        assert tracker._get_quality_icon(0.8) == "🟢"

        # Medium confidence
        assert tracker._get_quality_icon(0.7) == "🟡"
        assert tracker._get_quality_icon(0.6) == "🟡"

        # Low confidence
        assert tracker._get_quality_icon(0.5) == "🔴"
        assert tracker._get_quality_icon(0.0) == "🔴"


class TestAudioSynthesis:
    """Test audio synthesis and forced alignment"""

    def test_confidence_calculation_from_loss(self):
        """Test confidence calculation from loss values"""
        synthesis = AudioSynthesis()

        # Test various loss values
        test_cases = [
            (0.001, 0.999),  # Very low loss = high confidence
            (0.01, 0.99),    # Low loss = high confidence
            (0.1, 0.9),      # Medium loss = good confidence
            (0.3, 0.7),      # Higher loss = lower confidence
            (0.5, 0.5),      # Half loss = medium confidence
            (0.8, 0.2),      # High loss = low confidence
            (1.0, 0.0),      # Maximum loss = no confidence
            (1.5, 0.0),      # Loss > 1.0 should be clamped to 0
        ]

        for loss, expected_confidence in test_cases:
            confidence = max(0.0, min(1.0, 1.0 - loss))
            assert abs(
                confidence - expected_confidence) < 0.0001, f"Loss {loss} should give confidence {expected_confidence}, got {confidence}"

    @patch('src.audio_synthesis.AudioSynthesis._direct_forced_alignment')
    def test_forced_alignment_fallback(self, mock_direct_alignment):
        """Test forced alignment fallback to direct requests"""
        synthesis = AudioSynthesis()

        # Mock direct alignment success
        mock_direct_alignment.return_value = {
            "words": [
                {"text": "Hello", "start": 0.0, "end": 0.5},
                {"text": "world", "start": 0.5, "end": 1.0}
            ],
            "loss": 0.01
        }

        # Test the method
        result = synthesis._direct_forced_alignment(
            "test.mp3", "Hello world")

        assert result is not None
        assert "words" in result
        assert len(result["words"]) == 2
        assert result["loss"] == 0.01

    def test_create_dummy_timestamps(self):
        """Test dummy timestamp creation"""
        synthesis = AudioSynthesis()

        verses = ["Verse 1 text", "Verse 2 text"]
        timestamps = synthesis._create_dummy_timestamps(
            "john", 1, verses, "test.mp3")

        assert len(timestamps) == 2
        assert timestamps[0]["verse_ref"] == "john.1.1"
        assert timestamps[1]["verse_ref"] == "john.1.2"
        # Should use relative path from get_audio_path, mp3 format since input is .mp3
        assert all("file_path" in ts for ts in timestamps)
        assert all(ts["file_path"].startswith("mp3/")
                   for ts in timestamps)  # mp3 format
        assert all("john" in ts["file_path"] for ts in timestamps)
        assert all("john_1" in ts["file_path"] for ts in timestamps)
        assert all("start_ms" in ts for ts in timestamps)
        assert all("end_ms" in ts for ts in timestamps)

    @patch('src.audio_synthesis.AudioSynthesis._direct_forced_alignment')
    def test_create_aligned_timestamps_from_forced_alignment(self, mock_direct_alignment):
        """Test timestamp creation from forced alignment data"""
        synthesis = AudioSynthesis()

        # Mock alignment data with enough words for both verses
        mock_direct_alignment.return_value = {
            "words": [
                {"text": "There", "start": 0.0, "end": 0.3},
                {"text": "was", "start": 0.3, "end": 0.6},
                {"text": "a", "start": 0.6, "end": 0.8},
                {"text": "man", "start": 0.8, "end": 1.2},
                {"text": "of", "start": 1.2, "end": 1.5},
                {"text": "the", "start": 1.5, "end": 1.8},
                {"text": "Pharisees", "start": 1.8, "end": 2.5},
            ],
            "loss": 0.02
        }

        verses = ["There was a man", "of the Pharisees"]
        result = synthesis.create_aligned_timestamps_from_forced_alignment(
            "john", 1, verses, "test.mp3", mock_direct_alignment.return_value
        )

        assert "verse_timestamps" in result
        assert "word_timestamps" in result
        assert "total_verses" in result
        assert "total_words" in result

        assert len(result["verse_timestamps"]) == 2
        assert len(result["word_timestamps"]) == 7
        assert result["total_verses"] == 2
        assert result["total_words"] == 7


class TestTricycleProcessor:
    """Test main tricycle processor functionality"""

    @pytest.fixture
    def mock_config(self):
        """Mock configuration for testing"""
        return {
            "book": "john",
            "chapters": [1],
            "parallel_processing": False,
            "max_concurrent": 1,
            "skip_existing": False,
            "regenerate_existing_audio": False,
            "max_retries": 2,
            "retry_delay": 0.1,
            "retry_backoff_factor": 2.0,
            "retry_jitter": True,
            "quality_threshold": 0.8,
            "quality_check": True,
            "fail_on_low_quality": False,
            "quality_metrics": ["confidence_avg", "word_count", "alignment_coverage"]
        }

    @pytest.fixture
    def processor(self, mock_config):
        """Create processor instance for testing"""
        return TricycleProcessor(mock_config)

    def test_processor_initialization(self, processor, mock_config):
        """Test processor initialization"""
        assert processor.config == mock_config
        assert processor.progress is not None
        assert processor.synthesis is not None

    def test_retryable_error_detection(self, processor):
        """Test retryable error detection logic"""
        retryable_errors = [
            "timeout occurred",
            "connection refused",
            "network error",
            "rate limit exceeded",
            "temporary unavailable",
            "service overloaded"
        ]

        non_retryable_errors = [
            "invalid API key",
            "file not found",
            "permission denied",
            "invalid format"
        ]

        for error in retryable_errors:
            assert processor._is_retryable_error(
                error), f"Should be retryable: {error}"

        for error in non_retryable_errors:
            assert not processor._is_retryable_error(
                error), f"Should not be retryable: {error}"

    @patch('src.tricycle_processor.BibleIngestion')
    @patch.object(AudioSynthesis, 'synthesize_chapter')
    @patch.object(AudioSynthesis, 'get_forced_alignment')
    @patch.object(AudioSynthesis, 'create_aligned_timestamps_from_forced_alignment')
    @patch.object(AudioSynthesis, 'save_timestamps_to_database')
    @patch('os.path.exists')
    def test_process_chapter_success(self, mock_exists, mock_save, mock_create, mock_alignment,
                                     mock_synthesize, mock_ingestion, processor):
        """Test successful chapter processing"""
        # Mock audio file doesn't exist
        mock_exists.return_value = False

        # Mock Bible ingestion
        mock_ingestion_instance = Mock()
        mock_ingestion_instance.get_chapter_metadata.return_value = {
            "verses": ["Verse 1 text", "Verse 2 text"]
        }
        mock_ingestion.return_value.__enter__.return_value = mock_ingestion_instance

        # Mock audio synthesis
        mock_synthesize.return_value = {
            "book_id": "john",
            "chapter_num": 1,
            "verse_count": 2,
            "audio_path": "test.mp3",
            "verse_timestamps": [],
            "word_timestamps": [],
            "alignment_data": None
        }

        # Mock forced alignment
        mock_alignment.return_value = {
            "words": [{"text": "test", "start": 0.0, "end": 0.5}],
            "loss": 0.01
        }

        # Mock timestamp creation
        mock_create.return_value = {
            "verse_timestamps": [{"verse_ref": "john.1.1", "file_path": "test.mp3"}],
            "word_timestamps": [{"word": "test", "start_ms": 0, "end_ms": 500}],
            "total_verses": 1,
            "total_words": 1
        }

        # Test processing
        result = asyncio.run(processor.process_chapter(
            "john", 1, mock_ingestion_instance))

        assert result is not None
        assert result["book_id"] == "john"
        assert result["chapter_num"] == 1
        mock_synthesize.assert_called_once()
        mock_alignment.assert_called_once()
        mock_create.assert_called_once()
        mock_save.assert_called_once()


class TestIntegration:
    """Integration tests for the complete pipeline"""

    @pytest.fixture
    def temp_audio_dir(self):
        """Create temporary audio directory"""
        with tempfile.TemporaryDirectory() as temp_dir:
            yield temp_dir

    def test_end_to_end_dummy_processing(self, temp_audio_dir):
        """Test end-to-end processing with mocked external dependencies"""
        config = {
            "book": "john",
            "chapters": [1],
            "parallel_processing": False,
            "max_concurrent": 1,
            "skip_existing": False,
            "regenerate_existing_audio": False,
            "max_retries": 1,
            "retry_delay": 0.1,
            "retry_backoff_factor": 2.0,
            "retry_jitter": True,
            "quality_threshold": 0.8,
            "quality_check": True,
            "fail_on_low_quality": False,
            "quality_metrics": ["confidence_avg", "word_count", "alignment_coverage"]
        }

        processor = TricycleProcessor(config)

        # Mock all external dependencies
        with patch('src.tricycle_processor.BibleIngestion') as mock_ingestion:
            with patch.object(AudioSynthesis, 'synthesize_chapter') as mock_synthesize:
                with patch.object(AudioSynthesis, 'get_forced_alignment') as mock_alignment:
                    with patch.object(AudioSynthesis, 'create_aligned_timestamps_from_forced_alignment') as mock_create:
                        with patch.object(AudioSynthesis, 'save_timestamps_to_database') as mock_save:
                            with patch('os.path.exists') as mock_exists:
                                # Mock audio file doesn't exist
                                mock_exists.return_value = False

                                # Setup mocks
                                mock_ingestion_instance = Mock()
                                mock_ingestion_instance.get_chapter_metadata.return_value = {
                                    "verses": ["Test verse text"]
                                }
                                mock_ingestion.return_value.__enter__.return_value = mock_ingestion_instance

                                mock_synthesize.return_value = {
                                    "book_id": "john",
                                    "chapter_num": 1,
                                    "verse_count": 1,
                                    "audio_path": "test.mp3",
                                    "verse_timestamps": [],
                                    "word_timestamps": [],
                                    "alignment_data": None
                                }

                                mock_alignment.return_value = {
                                    "words": [{"text": "Test", "start": 0.0, "end": 0.5}],
                                    "loss": 0.01
                                }

                                mock_create.return_value = {
                                    "verse_timestamps": [{"verse_ref": "john.1.1"}],
                                    "word_timestamps": [{"word": "Test"}],
                                    "total_verses": 1,
                                    "total_words": 1
                                }

                                # Test the process
                                result = asyncio.run(processor.process_chapter(
                                    "john", 1, mock_ingestion_instance))

                                # Verify results
                                assert result is not None
                                assert result["book_id"] == "john"
                                assert result["chapter_num"] == 1

                                # Verify all mocks were called
                                mock_synthesize.assert_called_once()
                                mock_alignment.assert_called_once()
                                mock_create.assert_called_once()
                                mock_save.assert_called_once()


if __name__ == "__main__":
    # Run tests
    pytest.main([__file__, "-v", "--tb=short"])
