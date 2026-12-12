from sqlalchemy import create_engine, Column, String, Integer, Float, Enum, ForeignKey, UniqueConstraint, Index, event, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from src.config import settings
import enum
import uuid
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple, Union

Base = declarative_base()

# ====== ENUMS ======


class QAStatus(enum.Enum):
    PENDING = "pending"
    PASSED = "passed"
    FLAGGED = "flagged"
    RESYNTHESIZED = "re-synthesized"

# ====== DATABASE MODELS ======


class VerseTimestamp(Base):
    __tablename__ = "verse_timestamps"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    verse_ref = Column(String, nullable=False, unique=True)  # e.g., "JHN.1.1"
    file_path = Column(String, nullable=False)  # Path to chapter audio file
    start_ms = Column(Integer, nullable=False)  # Start offset in milliseconds
    end_ms = Column(Integer, nullable=False)    # End offset in milliseconds

    # QA fields
    wer_score = Column(Float, nullable=True)
    stt_transcript = Column(String, nullable=True)
    # Use String instead of Enum for SQLite compatibility
    qa_status = Column(String, nullable=True, default="pending")

    # Relationship to word timestamps
    words = relationship("WordTimestamp", backref="verse",
                         cascade="all, delete-orphan")


class WordTimestamp(Base):
    __tablename__ = "word_timestamps"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    verse_ref = Column(String, ForeignKey(
        'verse_timestamps.verse_ref'), nullable=False)
    word = Column(String, nullable=False)
    start_ms = Column(Integer, nullable=False)
    end_ms = Column(Integer, nullable=False)
    word_index = Column(Integer, nullable=False)
    confidence_score = Column(Float, nullable=True)

    # Constraints and indexes
    __table_args__ = (
        UniqueConstraint('verse_ref', 'word_index',
                         name='unique_verse_word_index'),
        Index('idx_word_timestamps_verse_ref', 'verse_ref'),
        Index('idx_word_timestamps_word', 'word'),
        Index('idx_word_timestamps_word_index', 'word_index'),
    )

# ====== DATABASE SETUP ======


def init_database(version: str = None, voice_alias: str = None):
    """Initialize database and create all tables using structured path"""
    database_url = settings.get_database_path(version, voice_alias=voice_alias)

    # Create directory structure if it doesn't exist
    db_path = database_url.replace("sqlite:///", "")
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    return engine


def get_session(engine):
    """Create a new database session"""
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()

# ====== DATABASE OPERATIONS ======


def save_word_timestamps(session, verse_ref: str, word_timestamps_data: list):
    """Save word timestamps for a verse, replacing any existing ones"""
    # Delete existing word timestamps for this verse
    session.query(WordTimestamp).filter_by(verse_ref=verse_ref).delete()

    # Add new word timestamps
    for word_data in word_timestamps_data:
        word_timestamp = WordTimestamp(
            verse_ref=verse_ref,
            word=word_data["word"],
            start_ms=word_data["start_ms"],
            end_ms=word_data["end_ms"],
            word_index=word_data["word_index"],
            confidence_score=word_data.get("confidence_score")
        )
        session.add(word_timestamp)


def get_word_timestamps_for_verse(session, verse_ref: str):
    """Get all word timestamps for a specific verse"""
    return session.query(WordTimestamp).filter_by(verse_ref=verse_ref).order_by(WordTimestamp.word_index).all()


def search_words(session, search_term: str, limit: int = 100):
    """Search for words across all verses"""
    return session.query(WordTimestamp).filter(
        WordTimestamp.word.like(f"%{search_term}%")
    ).limit(limit).all()


def get_verse_with_words(session, verse_ref: str):
    """Get verse timestamp along with all its word timestamps"""
    verse = session.query(VerseTimestamp).filter_by(
        verse_ref=verse_ref).first()
    if verse:
        verse.words = get_word_timestamps_for_verse(session, verse_ref)
    return verse


def get_chapter_verses_with_nums_from_db(
    bible_db_path: str, book_id: str, chapter_num: int
) -> List[Tuple[int, str]]:
    """Retrieve canonical (verse_num, text) pairs from bible.db for a given chapter."""
    if not os.path.exists(bible_db_path):
        raise FileNotFoundError(f"Bible database not found at {bible_db_path}")

    conn = sqlite3.connect(bible_db_path, timeout=30)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT verse_num, text FROM verses WHERE book_id=? AND chapter_num=? ORDER BY verse_num ASC",
            (book_id.lower(), chapter_num),
        )
        return [(int(r[0]), r[1]) for r in cursor.fetchall()]
    finally:
        conn.close()


def get_chapter_verses_from_db(bible_db_path: str, book_id: str, chapter_num: int) -> List[str]:
    """Retrieve canonical verse texts from bible.db for a given chapter."""
    return [text for _, text in get_chapter_verses_with_nums_from_db(bible_db_path, book_id, chapter_num)]


def save_chapter_timestamps(
    engine_or_db_path: Union[str, Any],
    timestamps_data: Dict[str, Any],
    qa_status: str = "passed",
) -> None:
    """Save both verse and word timestamps to database using SQLAlchemy."""
    if isinstance(engine_or_db_path, str):
        db_path = engine_or_db_path.replace("sqlite:///", "")
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        # busy_timeout=30s lets concurrent writers queue instead of immediately failing
        engine = create_engine(
            f"sqlite:///{db_path}", connect_args={"timeout": 30})

        @event.listens_for(engine, "connect")
        def set_wal_mode(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA journal_mode=WAL")
            dbapi_conn.execute("PRAGMA synchronous=NORMAL")

        Base.metadata.create_all(engine)
    else:
        engine = engine_or_db_path

    session = get_session(engine)
    try:
        for verse_data in timestamps_data.get("verse_timestamps", []):
            verse_ref = verse_data["verse_ref"]
            existing = session.query(VerseTimestamp).filter_by(
                verse_ref=verse_ref).first()
            if existing:
                existing.file_path = verse_data["file_path"]
                existing.start_ms = verse_data["start_ms"]
                existing.end_ms = verse_data["end_ms"]
                existing.qa_status = verse_data.get("qa_status", qa_status)
            else:
                verse_timestamp = VerseTimestamp(
                    verse_ref=verse_data["verse_ref"],
                    file_path=verse_data["file_path"],
                    start_ms=verse_data["start_ms"],
                    end_ms=verse_data["end_ms"],
                    qa_status=verse_data.get("qa_status", qa_status),
                )
                session.add(verse_timestamp)

            if "words" in verse_data:
                save_word_timestamps(session, verse_ref, verse_data["words"])

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
