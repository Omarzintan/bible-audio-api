from bible_parser import BibleRepository
from typing import List, Dict, Tuple
from src.config import settings
import os


class BibleIngestion:
    def __init__(self, db_path: str = None, xml_file_path: str = None, version: str = None):
        """
        Initialize Bible ingestion with either database path or XML file.

        Args:
            db_path: Path to existing Bible database (e.g., "data/kjv/bible.db")
            xml_file_path: Path to XML file for parsing (legacy support)
            version: Bible version (used for default path resolution)
        """
        if db_path:
            # Direct database connection (preferred for multi-version setup)
            self.db_path = db_path
            self.xml_path = None
        elif xml_file_path:
            # Legacy XML parsing support
            self.xml_path = xml_file_path
            self.db_path = None
        elif version:
            # Use version-based database path
            self.db_path = settings.get_bible_db_path(version)
            self.xml_path = None
        else:
            # Default to current version's database
            self.db_path = settings.get_bible_db_path()
            self.xml_path = None

        self.repo = None

    def __enter__(self):
        if self.db_path:
            # Direct database connection
            self.repo = BibleRepository()
            self.repo.initialize(self.db_path)
        elif self.xml_path:
            # Legacy XML parsing
            self.repo = BibleRepository(xml_path=self.xml_path)
            self.repo.initialize(self.db_path or "bible.db")
        else:
            raise ValueError(
                "Either db_path or xml_file_path must be provided")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.repo:
            self.repo.close()

    def get_chapter_verses(self, book_id: str, chapter_num: int) -> List[str]:
        """Get all verses for a specific chapter as a list of strings."""
        if not self.repo:
            raise RuntimeError(
                "BibleIngestion must be used as context manager")

        verses = self.repo.get_verses(book_id, chapter_num)
        return [verse.text.strip() for verse in verses]

    def get_chapter_metadata(self, book_id: str, chapter_num: int) -> Dict:
        """Get metadata about a chapter for processing."""
        if not self.repo:
            raise RuntimeError(
                "BibleIngestion must be used as context manager")

        verses = self.repo.get_verses(book_id, chapter_num)
        # We don't need parentheses in the text for audio generation and alignment.
        verse_texts = [verse.text.strip().replace("(", "").replace(")", "") for verse in verses]

        return {
            "book_id": book_id,
            "chapter_num": chapter_num,
            "total_verses": len(verses),
            "verses": verse_texts
        }

    def get_available_books(self) -> List[str]:
        """Get list of available book IDs."""
        if not self.repo:
            raise RuntimeError(
                "BibleIngestion must be used as context manager")

        books = self.repo.get_books()
        return [book.id for book in books]

    def get_book_by_id(self, book_id: str) -> Dict:
        """Get book by ID."""
        if not self.repo:
            raise RuntimeError(
                "BibleIngestion must be used as context manager")

        books = self.repo.get_books()
        for book in books:
            if book.id == book_id:
                return {
                    "id": book.id,
                    "title": book.title,
                    "abbrev": book.abbrev
                }
        return None

    def search_verses(self, query: str) -> List[Dict]:
        """Search for verses containing the query text."""
        if not self.repo:
            raise RuntimeError(
                "BibleIngestion must be used as context manager")

        results = self.repo.search_verses(query)
        return [
            {
                "book_id": verse.book_id,
                "chapter_num": verse.chapter_num,
                "verse_num": verse.num,
                "text": verse.text,
                "verse_ref": f"{verse.book_id}.{verse.chapter_num}.{verse.num}"
            }
            for verse in results
        ]

# Example usage for pilot


def load_john_chapter_1(xml_file_path: str) -> Tuple[Dict, List[str]]:
    """Convenience function for pilot: Load John Chapter 1."""
    with BibleIngestion(xml_file_path) as ingestion:
        # John book ID is typically "jhn" in most Bible formats (lowercase)
        metadata = ingestion.get_chapter_metadata("jhn", 1)
        verses = metadata["verses"]

        return metadata, verses
