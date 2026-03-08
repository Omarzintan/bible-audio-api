from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from typing import List, Optional
from pydub import AudioSegment
import sqlite3
import io
import os
import re

app = FastAPI(title="Bible Audio API - PythonAnywhere", version="0.1.0")

# Add CORS middleware for Daily Dew
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for testing
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database connection (SQLite for PythonAnywhere)


def get_db_connection():
    conn = sqlite3.connect('john1.db')
    conn.row_factory = sqlite3.Row  # Enable dict-like access
    return conn

# Pydantic models for response validation


class VerseInfo(BaseModel):
    verse_ref: str
    start_ms: int
    end_ms: int
    duration_ms: int


class VerseRangeInfo(BaseModel):
    book: str
    chapter: int
    start_verse: int
    end_verse: int
    verse_count: int
    start_ms: int
    end_ms: int
    total_duration_ms: int
    verses: List[VerseInfo]


class AudioResponse(BaseModel):
    audio_url: str
    start_ms: int
    end_ms: int
    duration_ms: int
    verses: str
    chapter: str


@app.get("/")
async def root():
    return {
        "message": "Bible Audio API - PythonAnywhere",
        "scope": "john-1",
        "status": "testing",
        "version": "0.1.0"
    }


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM verse_timestamps")
        count = cursor.fetchone()[0]
        conn.close()
        return {
            "status": "healthy",
            "database": "connected",
            "verses_count": count,
            "scope": "john-1"
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "database": "disconnected",
            "error": str(e),
            "scope": "john-1"
        }


@app.get("/api/verses/john/1/{verse_range}/audio")
async def get_verse_audio(verse_range: str):
    """
    Stream audio for John Chapter 1 verses.

    Args:
        verse_range: Verse range (e.g., "1", "1-5", "1-51")

    Returns:
        Audio snippet for the requested verse range
    """
    # Parse verse range
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid verse range format: {verse_range}. Use format like '1-5' or '1'"
        )

    # Validate range for John Chapter 1 (51 verses)
    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid verse range for John 1: {verse_range}. Must be between 1-51"
        )

    conn = get_db_connection()
    try:
        # Get first and last verse timestamps
        cursor = conn.cursor()

        cursor.execute(
            "SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?",
            (f"john.1.{start_verse}",)
        )
        first_verse = cursor.fetchone()

        cursor.execute(
            "SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?",
            (f"john.1.{end_verse}",)
        )
        last_verse = cursor.fetchone()

        if not first_verse or not last_verse:
            raise HTTPException(
                status_code=404,
                detail=f"Verse {verse_range} not found in John Chapter 1"
            )

        # Check if audio file exists
        audio_file = "john_1.mp3"
        if not os.path.exists(audio_file):
            raise HTTPException(
                status_code=404,
                detail="Audio file not found"
            )

        # Load the full chapter audio
        audio = AudioSegment.from_mp3(audio_file)

        # Extract the range segment (from start of first verse to end of last verse)
        start_ms = first_verse["start_ms"]
        end_ms = last_verse["end_ms"]
        range_audio = audio[start_ms:end_ms]

        # Convert to bytes for streaming
        buffer = io.BytesIO()
        range_audio.export(buffer, format="mp3")
        buffer.seek(0)

        # Create a descriptive filename
        range_filename = f"john_1_{start_verse}-{end_verse}.mp3"

        return StreamingResponse(
            io.BytesIO(buffer.read()),
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": f"inline; filename={range_filename}"
            }
        )

    finally:
        conn.close()


@app.get("/api/verses/john/1/{verse_range}/info")
async def get_verse_info(verse_range: str):
    """
    Get timing information for John Chapter 1 verses.

    Args:
        verse_range: Verse range (e.g., "1", "1-5", "1-51")

    Returns:
        Detailed timing information for the verse range
    """
    # Parse verse range
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid verse range format: {verse_range}. Use format like '1-5' or '1'"
        )

    # Validate range for John Chapter 1 (51 verses)
    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid verse range for John 1: {verse_range}. Must be between 1-51"
        )

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        verses = []

        # Get all verses in the range
        for verse_num in range(start_verse, end_verse + 1):
            cursor.execute(
                "SELECT verse_ref, start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?",
                (f"john.1.{verse_num}",)
            )
            result = cursor.fetchone()
            if result:
                verses.append(VerseInfo(
                    verse_ref=result["verse_ref"],
                    start_ms=result["start_ms"],
                    end_ms=result["end_ms"],
                    duration_ms=result["end_ms"] - result["start_ms"]
                ))

        if not verses:
            raise HTTPException(
                status_code=404,
                detail=f"Verses {verse_range} not found in John Chapter 1"
            )

        # Calculate total duration
        total_duration = verses[-1].end_ms - verses[0].start_ms

        return VerseRangeInfo(
            book="john",
            chapter=1,
            start_verse=start_verse,
            end_verse=end_verse,
            verse_count=len(verses),
            start_ms=verses[0].start_ms,
            end_ms=verses[-1].end_ms,
            total_duration_ms=total_duration,
            verses=verses
        )

    finally:
        conn.close()


@app.get("/api/chapters/john/1/audio")
async def get_chapter_audio():
    """
    Stream full John Chapter 1 audio.

    Returns:
        Full chapter audio file as FileResponse
    """
    audio_file = "john_1.mp3"

    if not os.path.exists(audio_file):
        raise HTTPException(
            status_code=404,
            detail="John Chapter 1 audio file not found"
        )

    return FileResponse(
        audio_file,
        media_type="audio/mpeg",
        filename="john_1.mp3"
    )


@app.get("/api/chapters/john/1/verses")
async def get_chapter_verses():
    """
    Get all verses for John Chapter 1 with timing info.

    Returns:
        List of all verses with their timing information
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT verse_ref, start_ms, end_ms FROM verse_timestamps WHERE verse_ref LIKE 'john.1.%' ORDER BY verse_ref"
        )
        results = cursor.fetchall()

        if not results:
            raise HTTPException(
                status_code=404,
                detail="John Chapter 1 verses not found"
            )

        verses = []
        for result in results:
            verses.append(VerseInfo(
                verse_ref=result["verse_ref"],
                start_ms=result["start_ms"],
                end_ms=result["end_ms"],
                duration_ms=result["end_ms"] - result["start_ms"]
            ))

        return verses

    finally:
        conn.close()


@app.get("/audio/john_1.mp3")
async def serve_audio():
    """
    Serve the John Chapter 1 audio file directly.

    Returns:
        Audio file as FileResponse
    """
    audio_file = "john_1.mp3"

    if not os.path.exists(audio_file):
        raise HTTPException(
            status_code=404,
            detail="Audio file not found"
        )

    return FileResponse(
        audio_file,
        media_type="audio/mpeg",
        filename="john_1.mp3"
    )

# Legacy endpoints for compatibility with your original API structure


@app.get("/api/verses/{book}/{chapter}/{verse_range}/audio")
async def get_verse_audio_legacy(book: str, chapter: int, verse_range: str):
    """
    Legacy endpoint for compatibility.
    Only supports John Chapter 1 in PythonAnywhere version.
    """
    if book.lower() != "john" or chapter != 1:
        raise HTTPException(
            status_code=400,
            detail="PythonAnywhere version only supports John Chapter 1. Use /api/verses/john/1/{verse_range}/audio"
        )

    return await get_verse_audio(verse_range)


@app.get("/api/verses/{book}/{chapter}/{verse_range}/info")
async def get_verse_info_legacy(book: str, chapter: int, verse_range: str):
    """
    Legacy endpoint for compatibility.
    Only supports John Chapter 1 in PythonAnywhere version.
    """
    if book.lower() != "john" or chapter != 1:
        raise HTTPException(
            status_code=400,
            detail="PythonAnywhere version only supports John Chapter 1. Use /api/verses/john/1/{verse_range}/info"
        )

    return await get_verse_info(verse_range)


@app.get("/api/chapters/{book}/{chapter}/audio")
async def get_chapter_audio_legacy(book: str, chapter: int):
    """
    Legacy endpoint for compatibility.
    Only supports John Chapter 1 in PythonAnywhere version.
    """
    if book.lower() != "john" or chapter != 1:
        raise HTTPException(
            status_code=400,
            detail="PythonAnywhere version only supports John Chapter 1. Use /api/chapters/john/1/audio"
        )

    return await get_chapter_audio()


@app.get("/api/chapters/{book}/{chapter}/verses")
async def get_chapter_verses_legacy(book: str, chapter: int):
    """
    Legacy endpoint for compatibility.
    Only supports John Chapter 1 in PythonAnywhere version.
    """
    if book.lower() != "john" or chapter != 1:
        raise HTTPException(
            status_code=400,
            detail="PythonAnywhere version only supports John Chapter 1. Use /api/chapters/john/1/verses"
        )

    return await get_chapter_verses()

# Add OpenAPI documentation customization


@app.get("/docs", include_in_schema=False)
async def custom_docs():
    """Redirect to FastAPI docs."""
    return {"message": "API docs available at /docs", "docs_url": "/docs"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
