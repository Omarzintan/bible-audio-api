from sqlalchemy import create_engine, Column, String, Integer, Float, Enum
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import enum
import uuid

Base = declarative_base()

class QAStatus(enum.Enum):
    PENDING = "pending"
    PASSED = "passed"
    FLAGGED = "flagged"
    RESYNTHESIZED = "re-synthesized"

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
    qa_status = Column(Enum(QAStatus), default=QAStatus.PENDING)

def init_database(database_url: str):
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    return engine

def get_session(engine):
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return SessionLocal()
