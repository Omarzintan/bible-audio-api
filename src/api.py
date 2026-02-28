from typing import Optional
from sqlalchemy.orm import sessionmaker
from pydub import AudioSegment
from fastapi.responses import FileResponse, StreamingResponse
from fastapi import FastAPI, HTTPException, Response
import io
import os
import sys
import uvicorn

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.config import settings
from src.database import VerseTimestamp, init_database

app = FastAPI(title="Bible Audio API", version="1.0.0")

# Database session
engine = init_database(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Helper function for database access


def with_db(func):
    def wrapper(*args, **kwargs):
        db = SessionLocal()
        try:
            return func(db, *args, **kwargs)
        finally:
            db.close()
    return wrapper


@app.get("/")
async def root():
    return {"message": "Bible Audio API", "version": "1.0.0"}


@app.get("/api/verses/{book}/{chapter}/{verse}/audio")
async def get_verse_audio(book: str, chapter: int, verse: int):
    """
    Stream audio for a specific verse.

    Example: /api/verses/john/1/1/audio
    """
    verse_ref = f"{book}.{chapter}.{verse}"

    db = SessionLocal()
    try:
        verse_timestamp = db.query(VerseTimestamp).filter(
            VerseTimestamp.verse_ref == verse_ref
        ).first()

        if not verse_timestamp:
            raise HTTPException(
                status_code=404, detail=f"Verse {verse_ref} not found")

        if not os.path.exists(verse_timestamp.file_path):
            raise HTTPException(status_code=404, detail="Audio file not found")

        # Load the full chapter audio
        audio = AudioSegment.from_mp3(verse_timestamp.file_path)

        # Extract the verse segment
        start_ms = verse_timestamp.start_ms
        end_ms = verse_timestamp.end_ms
        verse_audio = audio[start_ms:end_ms]

        # Convert to bytes for streaming
        buffer = io.BytesIO()
        verse_audio.export(buffer, format="mp3")
        buffer.seek(0)

        return StreamingResponse(
            io.BytesIO(buffer.read()),
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": f"inline; filename={verse_ref}.mp3"
            }
        )
    finally:
        db.close()


@app.get("/api/chapters/{book}/{chapter}/audio")
async def get_chapter_audio(book: str, chapter: int):
    """
    Stream full chapter audio.

    Example: /api/chapters/john/1/audio
    """
    file_path = f"{settings.audio_storage_path}/{book}_{chapter}.mp3"

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Chapter audio not found")

    return FileResponse(
        file_path,
        media_type="audio/mpeg",
        filename=f"{book}_{chapter}.mp3"
    )


@app.get("/api/verses/{book}/{chapter}/{verse}/info")
async def get_verse_info(book: str, chapter: int, verse: int):
    """
    Get timing information for a specific verse.

    Example: /api/verses/john/1/1/info
    """
    verse_ref = f"{book}.{chapter}.{verse}"

    db = SessionLocal()
    try:
        verse_timestamp = db.query(VerseTimestamp).filter(
            VerseTimestamp.verse_ref == verse_ref
        ).first()

        if not verse_timestamp:
            raise HTTPException(
                status_code=404, detail=f"Verse {verse_ref} not found")

        return {
            "verse_ref": verse_timestamp.verse_ref,
            "file_path": verse_timestamp.file_path,
            "start_ms": verse_timestamp.start_ms,
            "end_ms": verse_timestamp.end_ms,
            "duration_ms": verse_timestamp.end_ms - verse_timestamp.start_ms,
            "wer_score": verse_timestamp.wer_score,
            "qa_status": verse_timestamp.qa_status.value if verse_timestamp.qa_status else None
        }
    finally:
        db.close()


@app.get("/api/chapters/{book}/{chapter}/verses")
async def get_chapter_verses(book: str, chapter: int):
    """
    Get all verses for a chapter with their timing info.

    Example: /api/chapters/john/1/verses
    """
    db = SessionLocal()
    try:
        verses = db.query(VerseTimestamp).filter(
            VerseTimestamp.verse_ref.like(f"{book}.{chapter}.%")
        ).order_by(VerseTimestamp.verse_ref).all()

        if not verses:
            raise HTTPException(
                status_code=404, detail="Chapter verses not found")

        return [
            {
                "verse_ref": verse.verse_ref,
                "start_ms": verse.start_ms,
                "end_ms": verse.end_ms,
                "duration_ms": verse.end_ms - verse.start_ms,
                "qa_status": verse.qa_status.value if verse.qa_status else None
            }
            for verse in verses
        ]
    finally:
        db.close()


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "database": "connected"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
