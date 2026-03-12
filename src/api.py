from src.database import VerseTimestamp, init_database
from src.config import settings
from typing import Optional
from sqlalchemy.orm import sessionmaker
from pydub import AudioSegment
from fastapi.responses import FileResponse, StreamingResponse
from fastapi import FastAPI, HTTPException, Response, Path
from src.database import get_verse_with_words
import io
import os
import sys
import uvicorn
import re

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


@app.get("/api/verses/{book}/{chapter}/{verse_range}/audio")
async def get_verse_audio(
    book: str,
    chapter: int,
    verse_range: str = Path(..., regex=r'^\d+(?:-\d+)?$')
):
    """
    Stream audio for a specific verse or range of verses.

    Returns audio from the start time of the first verse to the end time of the last verse.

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

    db = SessionLocal()
    try:
        # Query all verses in the range
        verse_refs = [f"{book}.{chapter}.{v}" for v in range(
            start_verse, end_verse + 1)]
        verses = db.query(VerseTimestamp).filter(
            VerseTimestamp.verse_ref.in_(verse_refs)
        ).order_by(VerseTimestamp.verse_ref).all()

        if not verses:
            raise HTTPException(
                status_code=404,
                detail=f"Verses {book} {chapter}:{start_verse}-{end_verse} not found"
            )

        # Check if we found all requested verses
        found_verses = len(verses)
        expected_verses = end_verse - start_verse + 1
        if found_verses != expected_verses:
            missing_verses = expected_verses - found_verses
            raise HTTPException(
                status_code=404,
                detail=f"Only {found_verses} verses found. {missing_verses} verses missing in range {book} {chapter}:{start_verse}-{end_verse}"
            )

        # Get the first and last verses for the range
        first_verse = verses[0]
        last_verse = verses[-1]

        if not os.path.exists(first_verse.file_path):
            raise HTTPException(status_code=404, detail="Audio file not found")

        # Load the full chapter audio (handle both MP3 and M4A)
        if first_verse.file_path.endswith('.m4a'):
            audio = AudioSegment.from_file(first_verse.file_path, format="mp4")
        else:
            audio = AudioSegment.from_mp3(first_verse.file_path)

        # Extract the range segment (from start of first verse to end of last verse)
        start_ms = first_verse.start_ms
        end_ms = last_verse.end_ms
        range_audio = audio[start_ms:end_ms]

        # Convert to M4A for better seeking support and universal compatibility
        buffer = io.BytesIO()

        # ✅ FIX: Always export as AAC for consistency
        # pydub converts everything to WAV internally, so we need to encode to AAC
        range_audio.export(buffer, format="mp4", codec="aac")

        buffer.seek(0)

        # Create a descriptive filename
        range_filename = f"{book}_{chapter}_{start_verse}-{end_verse}.m4a"

        return StreamingResponse(
            io.BytesIO(buffer.read()),
            media_type="audio/x-m4a",  # M4A uses audio/x-m4a MIME type
            headers={
                "Content-Disposition": f"inline; filename={range_filename}"
            }
        )
    finally:
        db.close()


@app.get("/api/verses/{book}/{chapter}/{verse_range}/info")
async def get_verse_info(
    book: str,
    chapter: int,
    verse_range: str = Path(..., regex=r'^\d+(?:-\d+)?$'),
    include_words: bool = False
):
    """
    Get timing information for a specific verse or range of verses.

    Query Parameters:
    - include_words: Set to True to include word-level timestamps

    Example: /api/verses/john/1/1-5/info
    Example: /api/verses/john/1/1/info?include_words=true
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

    db = SessionLocal()
    try:
        # Query all verses in the range
        verse_refs = [f"{book}.{chapter}.{v}" for v in range(
            start_verse, end_verse + 1)]

        if include_words:
            # Use get_verse_with_words to include word timestamps
            verses_with_words = []
            total_words = 0

            for verse_ref in verse_refs:
                verse = get_verse_with_words(db, verse_ref)
                if verse:
                    verses_with_words.append(verse)
                    total_words += len(verse.words)

            if not verses_with_words:
                raise HTTPException(
                    status_code=404,
                    detail=f"Verses {book} {chapter}:{start_verse}-{end_verse} not found"
                )

            # Check if we found all requested verses
            found_verses = len(verses_with_words)
            expected_verses = end_verse - start_verse + 1
            if found_verses != expected_verses:
                missing_verses = expected_verses - found_verses
                raise HTTPException(
                    status_code=404,
                    detail=f"Only {found_verses} verses found. {missing_verses} verses missing in range {book} {chapter}:{start_verse}-{end_verse}"
                )

            # Calculate range timing
            first_verse = verses_with_words[0]
            last_verse = verses_with_words[-1]
            total_duration = last_verse.end_ms - first_verse.start_ms

            # Build response with word data
            verses_data = []
            for verse in verses_with_words:
                verse_data = {
                    "verse_ref": verse.verse_ref,
                    "start_ms": verse.start_ms,
                    "end_ms": verse.end_ms,
                    "duration_ms": verse.end_ms - verse.start_ms,
                    # Handle String instead of Enum
                    "qa_status": verse.qa_status if verse.qa_status else None,
                    "word_count": len(verse.words)
                }

                # Add word timestamps if requested
                if include_words and verse.words:
                    verse_data["words"] = [
                        {
                            "word": word.word,
                            "start_ms": word.start_ms,
                            "end_ms": word.end_ms,
                            "word_index": word.word_index,
                            "confidence_score": word.confidence_score
                        }
                        for word in verse.words
                    ]

                verses_data.append(verse_data)

            return {
                "book": book,
                "chapter": chapter,
                "start_verse": start_verse,
                "end_verse": end_verse,
                "verse_count": found_verses,
                "total_words": total_words,
                "start_ms": first_verse.start_ms,
                "end_ms": last_verse.end_ms,
                "total_duration_ms": total_duration,
                "verses": verses_data
            }

        else:
            # Original logic without words (backward compatible)
            verses = db.query(VerseTimestamp).filter(
                VerseTimestamp.verse_ref.in_(verse_refs)
            ).order_by(VerseTimestamp.verse_ref).all()

            if not verses:
                raise HTTPException(
                    status_code=404,
                    detail=f"Verses {book} {chapter}:{start_verse}-{end_verse} not found"
                )

            # Check if we found all requested verses
            found_verses = len(verses)
            expected_verses = end_verse - start_verse + 1
            if found_verses != expected_verses:
                missing_verses = expected_verses - found_verses
                raise HTTPException(
                    status_code=404,
                    detail=f"Only {found_verses} verses found. {missing_verses} verses missing in range {book} {chapter}:{start_verse}-{end_verse}"
                )

            # Calculate range timing
            first_verse = verses[0]
            last_verse = verses[-1]
            total_duration = last_verse.end_ms - first_verse.start_ms

            return {
                "book": book,
                "chapter": chapter,
                "start_verse": start_verse,
                "end_verse": end_verse,
                "verse_count": found_verses,
                "start_ms": first_verse.start_ms,
                "end_ms": last_verse.end_ms,
                "total_duration_ms": total_duration,
                "verses": [
                    {
                        "verse_ref": verse.verse_ref,
                        "start_ms": verse.start_ms,
                        "end_ms": verse.end_ms,
                        "duration_ms": verse.end_ms - verse.start_ms,
                        # Handle String instead of Enum
                        "qa_status": verse.qa_status if verse.qa_status else None
                    }
                    for verse in verses
                ]
            }
    finally:
        db.close()


@app.get("/api/chapters/{book}/{chapter}/audio")
async def get_chapter_audio(book: str, chapter: int):
    """
    Stream full chapter audio.

    Example: /api/chapters/john/1/audio
    """
    file_path = f"{settings.audio_storage_path}/{book}_{chapter}.m4a"

    if not os.path.exists(file_path):
        # Fallback to MP3 if M4A doesn't exist
        file_path = f"{settings.audio_storage_path}/{book}_{chapter}.mp3"
        if not os.path.exists(file_path):
            raise HTTPException(
                status_code=404, detail="Chapter audio not found")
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
                # Handle String instead of Enum
                "qa_status": verse.qa_status if verse.qa_status else None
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
