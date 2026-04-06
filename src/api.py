from src.database import get_verse_with_words
from src.audio_synthesis import AudioSynthesis
from src.config import settings
from src.database import VerseTimestamp, init_database
from typing import Optional, List
from sqlalchemy.orm import sessionmaker, Session
from pydub import AudioSegment
from fastapi.responses import FileResponse, StreamingResponse
from fastapi import FastAPI, HTTPException, Response, Path, Depends
from src.auth import require_auth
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


@app.get("/api/verses/{version}/{book}/{chapter}/{verse_range}/info")
async def get_verse_info_range_with_version(
    version: str,
    book: str,
    chapter: int,
    verse_range: str,
    include_words: bool = False,
    db: Session = Depends(get_db),
    _: None = Depends(require_auth)
):
    """
    Get verse information with optional word-level timestamps for specific Bible version.
    Supports both single verse ("1") and range ("1-3") formats.

    Example: /api/verses/kjv/john/1/1/info?include_words=true
    Example: /api/verses/kjv/john/1/1-3/info?include_words=true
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

    return await get_verse_info_impl(book, chapter, start_verse, end_verse, include_words, db, version)


@app.get("/api/verses/{book}/{chapter}/{verse_range}/info")
async def get_verse_info_range(
    book: str,
    chapter: int,
    verse_range: str,
    include_words: bool = False,
    db: Session = Depends(get_db),
    _: None = Depends(require_auth)
):
    """
    Get verse information with optional word-level timestamps (default KJV version).
    Supports both single verse ("1") and range ("1-3") formats.

    Example: /api/verses/john/1/1/info?include_words=true
    Example: /api/verses/john/1/1-3/info?include_words=true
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

    return await get_verse_info_impl(book, chapter, start_verse, end_verse, include_words, db, "kjv")


async def get_verse_info_impl(book: str, chapter: int, start_verse: int, end_verse: int, include_words: bool, db: Session, version: str):
    """Implementation for verse info endpoints - returns JSON data with segment-aware timing"""
    # Convert book name to lowercase for database queries
    book_lower = book.lower()

    # Build verse references for the range
    verse_refs = []
    for verse_num in range(start_verse, end_verse + 1):
        verse_refs.append(f"{book_lower}.{chapter}.{verse_num}")

    # Query verses and sort numerically by verse number
    verses = db.query(VerseTimestamp).filter(
        VerseTimestamp.verse_ref.in_(verse_refs)
    ).all()

    # Sort verses numerically by verse number instead of alphabetically
    verses.sort(key=lambda v: int(v.verse_ref.split('.')[-1]))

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

    # Check if verses span multiple segments and apply timing offsets if needed
    segment_paths = detect_segments_needed(verses)

    if len(segment_paths) > 1:
        # Multiple segments - apply timing offsets to match merged audio
        segment_groups = group_verses_by_segment(verses)
        adjusted_verses = apply_timing_offsets_to_segments(segment_groups)
        verses_to_process = adjusted_verses
    else:
        # Single segment - use original verses
        verses_to_process = verses

    # Prepare verse data with potentially adjusted timing
    verse_data = []
    for verse in verses_to_process:
        verse_info = {
            "verse_ref": verse.verse_ref,
            "start_ms": verse.start_ms,
            "end_ms": verse.end_ms,
            "word_count": len(verse.words) if verse.words else 0
        }

        # Add word-level timestamps if requested
        if include_words:
            if len(segment_paths) > 1:
                # Apply offset to word timestamps for cross-segment requests
                original_verse = next(
                    v for v in verses if v.verse_ref == verse.verse_ref)
                timing_offset = verse.start_ms - original_verse.start_ms

                # Get original word timestamps
                verse_with_words = get_verse_with_words(db, verse.verse_ref)
                if verse_with_words and verse_with_words.words:
                    # Apply timing offset to each word
                    adjusted_words = []
                    for word in verse_with_words.words:
                        adjusted_word = {
                            "word": word.word,
                            "start_ms": word.start_ms + timing_offset,
                            "end_ms": word.end_ms + timing_offset
                        }
                        adjusted_words.append(adjusted_word)
                    verse_info["words"] = adjusted_words
                else:
                    verse_info["words"] = []
            else:
                # Single segment - use original word timestamps
                verse_with_words = get_verse_with_words(db, verse.verse_ref)
                if verse_with_words and verse_with_words.words:
                    verse_info["words"] = [
                        {
                            "word": word.word,
                            "start_ms": word.start_ms,
                            "end_ms": word.end_ms
                        }
                        for word in verse_with_words.words
                    ]
                else:
                    verse_info["words"] = []

        verse_data.append(verse_info)

    # Return JSON data only (no audio)
    return {
        "book": book,
        "chapter": chapter,
        "start_verse": start_verse,
        "end_verse": end_verse,
        "version": version,
        "segments": len(segment_paths),
        "verse_count": len(verse_data),
        "verses": verse_data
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


@app.get("/api/verses/{version}/{book}/{chapter}/{verse_range}/stream")
async def get_verse_stream_with_version(
    version: str,
    book: str,
    chapter: int,
    verse_range: str,
    db: Session = Depends(get_db),
    _: None = Depends(require_auth)
):
    """
    Return audio URL(s) and timing info for client-side streaming for specific Bible version.
    Single segment: returns one URL + verse seek positions.
    Multi-segment: returns per-segment URLs + timing offsets for ConcatenatingAudioSource.

    Example: /api/verses/kjv/john/1/1-5/stream
    """
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        raise HTTPException(
            status_code=400, detail=f"Invalid verse range format: {verse_range}")

    if start_verse > end_verse:
        raise HTTPException(
            status_code=400, detail="Start verse cannot be greater than end verse")

    return await get_verse_stream_impl(book, chapter, start_verse, end_verse, db, version)


@app.get("/api/verses/{book}/{chapter}/{verse_range}/stream")
async def get_verse_stream(
    book: str,
    chapter: int,
    verse_range: str,
    db: Session = Depends(get_db),
    _: None = Depends(require_auth)
):
    """
    Return audio URL(s) and timing info for client-side streaming (default KJV version).
    Single segment: returns one URL + verse seek positions.
    Multi-segment: returns per-segment URLs + timing offsets for ConcatenatingAudioSource.

    Example: /api/verses/john/1/1-5/stream
    """
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        raise HTTPException(
            status_code=400, detail=f"Invalid verse range format: {verse_range}")

    if start_verse > end_verse:
        raise HTTPException(
            status_code=400, detail="Start verse cannot be greater than end verse")

    return await get_verse_stream_impl(book, chapter, start_verse, end_verse, db, "kjv")


async def get_verse_stream_impl(book: str, chapter: int, start_verse: int, end_verse: int, db: Session, version: str):
    """Return audio URL(s) and timing info for client-side streaming.
    Single segment: returns one URL + verse seek positions.
    Multi-segment: returns per-segment URLs + timing offsets for ConcatenatingAudioSource.
    """
    book_lower = book.lower()

    verse_refs = [f"{book_lower}.{chapter}.{v}" for v in range(
        start_verse, end_verse + 1)]

    verses = db.query(VerseTimestamp).filter(
        VerseTimestamp.verse_ref.in_(verse_refs)
    ).all()
    verses.sort(key=lambda v: int(v.verse_ref.split('.')[-1]))

    if not verses:
        raise HTTPException(
            status_code=404,
            detail=f"Verses {book} {chapter}:{start_verse}-{end_verse} not found for version {version}"
        )

    audio_url = f"/audio/{verses[0].file_path.removeprefix('audio/')}"

    return {
        "type": "single",
        "book": book,
        "chapter": chapter,
        "start_verse": start_verse,
        "end_verse": end_verse,
        "version": version,
        "url": audio_url,
        "start_ms": verses[0].start_ms,
        "end_ms": verses[-1].end_ms,
        "verses": [
            {"verse_ref": v.verse_ref, "start_ms": v.start_ms, "end_ms": v.end_ms}
            for v in verses
        ]
    }


@app.get("/audio/{file_path:path}")
async def serve_audio_file(file_path: str):
    """Serve static audio file with Range support for client-side seeking"""
    resolved = file_path
    if not os.path.exists(resolved):
        resolved = f"{settings.audio_storage_path}/{file_path}"
        if not os.path.exists(resolved):
            raise HTTPException(
                status_code=404, detail=f"Audio file not found: {file_path}")
    return FileResponse(resolved, media_type="audio/x-m4a")


async def get_verse_audio_impl(book: str, chapter: int, start_verse: int, end_verse: int, db: Session, version: str = "kjv"):
    """Implementation for verse audio endpoints - returns audio stream with segment support"""
    # Convert book name to lowercase for database queries
    book_lower = book.lower()

    # Build verse references for the range
    verse_refs = []
    for verse_num in range(start_verse, end_verse + 1):
        verse_refs.append(f"{book_lower}.{chapter}.{verse_num}")

    # Query verses and sort numerically by verse number
    verses = db.query(VerseTimestamp).filter(
        VerseTimestamp.verse_ref.in_(verse_refs)
    ).all()

    # Sort verses numerically by verse number instead of alphabetically
    verses.sort(key=lambda v: int(v.verse_ref.split('.')[-1]))

    if not verses:
        raise HTTPException(
            status_code=404,
            detail=f"Verses {book} {chapter}:{start_verse}-{end_verse} not found for version {version}"
        )

    first_verse = verses[0]
    last_verse = verses[-1]

    audio_file = first_verse.file_path
    if not os.path.exists(audio_file):
        full_path = f"{settings.audio_storage_path}/{audio_file}"
        if os.path.exists(full_path):
            audio_file = full_path
        else:
            raise HTTPException(
                status_code=404, detail=f"Audio file not found: {audio_file}")

    if audio_file.endswith('.m4a'):
        audio = AudioSegment.from_file(audio_file, format="mp4")
    else:
        audio = AudioSegment.from_mp3(audio_file)

    range_segment = audio[first_verse.start_ms:last_verse.end_ms]
    buffer = io.BytesIO()
    range_segment.export(buffer, format="mp4", codec="aac")
    buffer.seek(0)

    return StreamingResponse(
        io.BytesIO(buffer.getvalue()),
        media_type="audio/x-m4a",
        headers={
            "Content-Disposition": f"inline; filename={book}_{chapter}_{start_verse}-{end_verse}.m4a"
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
