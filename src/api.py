from src.database import VerseTimestamp, init_database
from src.config import settings
from src.audio_synthesis import AudioSynthesis
from typing import Optional
from sqlalchemy.orm import sessionmaker, Session
from pydub import AudioSegment
from fastapi.responses import FileResponse, StreamingResponse
from fastapi import FastAPI, HTTPException, Response, Path, Depends
from src.database import get_verse_with_words
import io
import os
import sys
import uvicorn
import re
import json

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Initialize audio synthesis for path generation
audio_synthesis = AudioSynthesis()

app = FastAPI(title="Bible Audio API", version="1.0.0")

# Database session - use structured path
engine = init_database()  # Will use settings.get_database_path() by default
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/")
async def root():
    return {"message": "Bible Audio API", "version": "1.0.0"}


@app.get("/api/verses/{version}/{book}/{chapter}/{start_verse}-{end_verse}/info")
async def get_verse_info_with_version(
    version: str,
    book: str,
    chapter: int,
    start_verse: int,
    end_verse: int,
    include_words: bool = False,
    db: Session = Depends(get_db)
):
    """
    Get verse information with optional word-level timestamps for specific Bible version.

    Example: /api/verses/kjv/john/1/1-3/info?include_words=true
    """
    return await get_verse_info_impl(book, chapter, start_verse, end_verse, include_words, db, version)


@app.get("/api/verses/{book}/{chapter}/{start_verse}-{end_verse}/info")
async def get_verse_info(
    book: str,
    chapter: int,
    start_verse: int,
    end_verse: int,
    include_words: bool = False,
    db: Session = Depends(get_db)
):
    """
    Get verse information with optional word-level timestamps (default KJV version).

    Example: /api/verses/john/1/1-3/info?include_words=true
    """
    return await get_verse_info_impl(book, chapter, start_verse, end_verse, include_words, db, "kjv")


async def get_verse_info_impl(book: str, chapter: int, start_verse: int, end_verse: int, include_words: bool, db: Session, version: str):
    """Implementation for verse info endpoints - returns JSON data only"""
    # Convert book name to lowercase for database queries
    book_lower = book.lower()

    # Build verse references for the range
    verse_refs = []
    for verse_num in range(start_verse, end_verse + 1):
        verse_refs.append(f"{book_lower}.{chapter}.{verse_num}")

    # Query verses
    verses = db.query(VerseTimestamp).filter(
        VerseTimestamp.verse_ref.in_(verse_refs)
    ).order_by(VerseTimestamp.verse_ref).all()

    if not verses:
        raise HTTPException(
            status_code=404,
            detail=f"Verses {book} {chapter}:{start_verse}-{end_verse} not found for version {version}"
        )

    # Check if we found all requested verses
    found_verses = len(verses)
    expected_verses = end_verse - start_verse + 1
    missing_verses = expected_verses - found_verses

    if missing_verses > 0:
        raise HTTPException(
            status_code=404,
            detail=f"Only {found_verses} verses found. {missing_verses} verses missing in range {book} {chapter}:{start_verse}-{end_verse} for version {version}"
        )

    # Prepare verse data
    verse_data = []
    for verse in verses:
        verse_info = {
            "verse_ref": verse.verse_ref,
            "start_ms": verse.start_ms,
            "end_ms": verse.end_ms,
            "word_count": len(verse.words) if verse.words else 0
        }

        # Add word-level timestamps if requested
        if include_words:
            verse_info["words"] = get_verse_with_words(db, verse.verse_ref)

        verse_data.append(verse_info)

    # Return JSON data only (no audio)
    return {
        "book": book,
        "chapter": chapter,
        "version": version,
        "verse_range": f"{start_verse}-{end_verse}",
        "verses": verse_data,
        "total_verses": len(verse_data),
        "include_words": include_words
    }


@app.get("/api/chapters/{version}/{book}/{chapter}/audio")
async def get_chapter_audio_with_version(version: str, book: str, chapter: int):
    """
    Stream full chapter audio for specific Bible version.

    Example: /api/chapters/kjv/john/1/audio
    """
    return await get_chapter_audio_impl(book, chapter, version)


@app.get("/api/chapters/{book}/{chapter}/audio")
async def get_chapter_audio(book: str, chapter: int):
    """
    Stream full chapter audio (default KJV version).

    Example: /api/chapters/john/1/audio
    """
    return await get_chapter_audio_impl(book, chapter, "kjv")


async def get_chapter_audio_impl(book: str, chapter: int, version: str):
    """Implementation for chapter audio endpoints"""
    # Use structured audio path with version
    file_path = audio_synthesis.get_full_audio_path(
        book.lower(), int(chapter), "m4a", version)

    if not os.path.exists(file_path):
        # Fallback to MP3 if M4A doesn't exist
        file_path = audio_synthesis.get_full_audio_path(
            book.lower(), int(chapter), "mp3", version)
        if not os.path.exists(file_path):
            raise HTTPException(
                status_code=404, detail=f"Chapter audio not found for version {version}")
        media_type = "audio/mpeg"
        filename = f"{book}_{chapter}.mp3"
    else:
        media_type = "audio/x-m4a"  # M4A MIME type
        filename = f"{book}_{chapter}.m4a"

    return FileResponse(
        file_path,
        media_type=media_type,
        filename=filename
    )


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "database": "connected"}


@app.get("/api/verses/{version}/{book}/{chapter}/{verse_range}/audio")
async def get_verse_audio_with_version(
    version: str,
    book: str,
    chapter: int,
    verse_range: str,
    db: Session = Depends(get_db)
):
    """
    Stream audio for a specific verse or range of verses for specific Bible version.

    Example: /api/verses/kjv/john/1/1-5/audio (verses 1 through 5)
    Example: /api/verses/kjv/john/1/10-15/audio (verses 10 through 15)
    Example: /api/verses/kjv/john/1/1/audio (verse 1)
    """
    # Parse the verse range (e.g., "1-5" -> start_verse=1, end_verse=5)
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            # Handle single verse case
            start_verse = end_verse = int(verse_range)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid verse range format: {verse_range}. Use format like '1-5' or '1'"
        )

    if start_verse > end_verse:
        raise HTTPException(
            status_code=400, detail="Start verse cannot be greater than end verse"
        )

    # Use the audio implementation with specified version
    return await get_verse_audio_impl(book, chapter, start_verse, end_verse, db, version)


@app.get("/api/verses/{book}/{chapter}/{verse_range}/audio")
async def get_verse_audio(
    book: str,
    chapter: int,
    verse_range: str,
    db: Session = Depends(get_db)
):
    """
    Stream audio for a specific verse or range of verses (default KJV version).

    Example: /api/verses/john/1/1-5/audio (verses 1 through 5)
    Example: /api/verses/john/1/10-15/audio (verses 10 through 15)
    Example: /api/verses/john/1/1/audio (verse 1)
    """
    # Parse the verse range (e.g., "1-5" -> start_verse=1, end_verse=5)
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            # Handle single verse case
            start_verse = end_verse = int(verse_range)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid verse range format: {verse_range}. Use format like '1-5' or '1'"
        )

    if start_verse > end_verse:
        raise HTTPException(
            status_code=400, detail="Start verse cannot be greater than end verse"
        )

    # Use the audio implementation (not info implementation) with default KJV
    return await get_verse_audio_impl(book, chapter, start_verse, end_verse, db, "kjv")


async def get_verse_audio_impl(book: str, chapter: int, start_verse: int, end_verse: int, db: Session, version: str = "kjv"):
    """Implementation for verse audio endpoints - returns audio stream"""
    # Convert book name to lowercase for database queries
    book_lower = book.lower()

    # Build verse references for the range
    verse_refs = []
    for verse_num in range(start_verse, end_verse + 1):
        verse_refs.append(f"{book_lower}.{chapter}.{verse_num}")

    # Query verses
    verses = db.query(VerseTimestamp).filter(
        VerseTimestamp.verse_ref.in_(verse_refs)
    ).order_by(VerseTimestamp.verse_ref).all()

    if not verses:
        raise HTTPException(
            status_code=404,
            detail=f"Verses {book} {chapter}:{start_verse}-{end_verse} not found for version {version}"
        )

    # Get the first and last verses for the range
    first_verse = verses[0]
    last_verse = verses[-1]

    if not os.path.exists(first_verse.file_path):
        # Try to construct full path from relative path
        full_path = f"{settings.audio_storage_path}/{first_verse.file_path}"
        if not os.path.exists(full_path):
            raise HTTPException(status_code=404, detail="Audio file not found")
        first_verse.file_path = full_path

    # Load the full chapter audio (handle both MP3 and M4A)
    if first_verse.file_path.endswith('.m4a'):
        audio = AudioSegment.from_file(first_verse.file_path, format="mp4")
    else:
        audio = AudioSegment.from_mp3(first_verse.file_path)

    # Extract the range segment (from start of first verse to end of last verse)
    start_ms = first_verse.start_ms
    end_ms = last_verse.end_ms
    range_segment = audio[start_ms:end_ms]

    # Convert to bytes for streaming
    buffer = io.BytesIO()
    range_segment.export(buffer, format="mp3")
    buffer.seek(0)

    # Return audio stream only
    return StreamingResponse(
        io.BytesIO(buffer.getvalue()),
        media_type="audio/mpeg",
        headers={
            "Content-Disposition": f"inline; filename={book}_{chapter}_{start_verse}-{end_verse}.mp3"
        }
    )


@app.get("/api/chapters/{version}/{book}/{chapter}/verses")
async def get_chapter_verses_with_version(version: str, book: str, chapter: int, db: Session = Depends(get_db)):
    """
    Get all verses for a chapter with their timing info for specific Bible version.
    """
    # Convert book name to lowercase for database queries
    book_lower = book.lower()

    # Query all verses in the chapter
    verses = db.query(VerseTimestamp).filter(
        VerseTimestamp.verse_ref.like(f"{book_lower}.{chapter}.%")
    ).order_by(VerseTimestamp.verse_ref).all()

    if not verses:
        raise HTTPException(
            status_code=404,
            detail=f"Chapter {book} {chapter} not found for version {version}"
        )

    # Prepare verse data
    verse_data = []
    for verse in verses:
        verse_info = {
            "verse_ref": verse.verse_ref,
            "start_ms": verse.start_ms,
            "end_ms": verse.end_ms,
            "word_count": len(verse.words) if verse.words else 0
        }
        verse_data.append(verse_info)

    return {
        "book": book,
        "chapter": chapter,
        "version": version,
        "verses": verse_data,
        "total_verses": len(verse_data)
    }


@app.get("/api/chapters/{book}/{chapter}/verses")
async def get_chapter_verses(book: str, chapter: int, db: Session = Depends(get_db)):
    """
    Get all verses for a chapter with their timing info (default KJV version).
    """
    # Convert book name to lowercase for database queries
    book_lower = book.lower()

    # Query all verses in the chapter
    verses = db.query(VerseTimestamp).filter(
        VerseTimestamp.verse_ref.like(f"{book_lower}.{chapter}.%")
    ).order_by(VerseTimestamp.verse_ref).all()

    if not verses:
        raise HTTPException(
            status_code=404,
            detail=f"Chapter {book} {chapter} not found"
        )

    # Prepare verse data
    verse_data = []
    for verse in verses:
        verse_info = {
            "verse_ref": verse.verse_ref,
            "start_ms": verse.start_ms,
            "end_ms": verse.end_ms,
            "word_count": len(verse.words) if verse.words else 0
        }
        verse_data.append(verse_info)

    return {
        "book": book,
        "chapter": chapter,
        "version": "kjv",  # Default version
        "verses": verse_data,
        "total_verses": len(verse_data)
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
