from sqlalchemy import create_engine, Column, String, Integer, Float, Enum, ForeignKey, UniqueConstraint, Index
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from src.config import settings
from src.config import settings
import enum
import uuid
import os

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
