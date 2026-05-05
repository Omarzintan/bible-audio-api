"""
TTSBackend — abstract base class for audio generation backends.

Any backend must implement `synthesize`, which takes the chapter text
and a target output path, generates audio, and returns the path written.
"""

from abc import ABC, abstractmethod


class TTSBackend(ABC):
    @abstractmethod
    def synthesize(self, text: str, output_path: str) -> str:
        """
        Generate audio from text and save it to output_path.

        Args:
            text:        Full chapter text (all verses joined).
            output_path: Desired file path for the output audio.

        Returns:
            Actual path the audio was written to (may differ if format changed).
        """
