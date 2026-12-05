"""STTBackend — abstract base class for speech-to-text backends."""
from abc import ABC, abstractmethod
from typing import List, Tuple


class STTBackend(ABC):
    @abstractmethod
    def transcribe(self, audio_path: str) -> List[Tuple[float, float, str]]:
        """
        Transcribe an audio file and return word-level timestamps.

        Args:
            audio_path: Absolute path to the audio file.

        Returns:
            List of (start_s, end_s, word) tuples in chronological order.
        """
