from flask import Flask, jsonify, send_file, Response, request
from pydub import AudioSegment
from typing import List, Tuple
import sqlite3
import io
import os
import json
import sys

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.audio_synthesis import AudioSynthesis
from src.config import settings

app = Flask(__name__)

# Initialize audio synthesis for path generation
audio_synthesis = AudioSynthesis()

# CORS headers


@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers',
                         'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods',
                         'GET,PUT,POST,DELETE,OPTIONS')
    return response


def get_db_connection(version="kjv"):
    """Get database connection for specific version"""
    db_path = f"data/{version}/{settings.get_voice_alias()}/audio_timestamps.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def detect_segments_needed(verses: List[sqlite3.Row]) -> List[str]:
    """Detect if verses span multiple segments by checking file paths"""
    file_paths = set(verse['file_path'] for verse in verses)
    return list(file_paths)  # Different file paths = multiple segments


def group_verses_by_segment(verses: List[sqlite3.Row]) -> List[Tuple[str, List[sqlite3.Row]]]:
    """Group verses by their audio file path (segment)"""
    segments = {}
    for verse in verses:
        file_path = verse['file_path']
        if file_path not in segments:
            segments[file_path] = []
        segments[file_path].append(verse)

    return [(file_path, verse_list) for file_path, verse_list in segments.items()]


def apply_timing_offsets_to_segments(segment_groups: List[Tuple[str, List[sqlite3.Row]]]) -> List[dict]:
    """Apply timing offsets to verses in segments 2+ to match merged audio timing"""
    PAUSE_MS = 650  # Same pause as in audio merging
    adjusted_verses = []
    cumulative_offset = 0

    for i, (file_path, verses) in enumerate(segment_groups):
        if i == 0:
            # First segment: no offset needed
            for verse in verses:
                adjusted_verses.append({
                    'verse_ref': verse['verse_ref'],
                    'start_ms': verse['start_ms'],
                    'end_ms': verse['end_ms'],
                    'file_path': verse['file_path']
                })
            # Calculate duration of this segment for next segment's offset
            if verses:
                segment_duration = verses[-1]['end_ms']
                cumulative_offset += segment_duration + PAUSE_MS
        else:
            # Subsequent segments: apply cumulative offset
            for verse in verses:
                adjusted_verses.append({
                    'verse_ref': verse['verse_ref'],
                    'start_ms': verse['start_ms'] + cumulative_offset,
                    'end_ms': verse['end_ms'] + cumulative_offset,
                    'file_path': verse['file_path']
                })

            # Update cumulative offset for next segment
            if verses:
                segment_duration = verses[-1]['end_ms'] - verses[0]['start_ms']
                cumulative_offset += segment_duration + PAUSE_MS

    return adjusted_verses


def merge_and_serve_segments(segment_groups: List[Tuple[str, List[sqlite3.Row]]], start_verse: int, end_verse: int, book: str, chapter: int) -> Response:
    """Merge audio from multiple segments with pause between them"""
    PAUSE_MS = 650  # 650ms pause between segments
    merged_audio = AudioSegment.empty()

    for i, (file_path, verses) in enumerate(segment_groups):
        # Load the segment audio file
        if not os.path.exists(file_path):
            full_path = f"{settings.audio_storage_path}/{file_path}"
            if not os.path.exists(full_path):
                return jsonify({"error": f"Audio file not found: {file_path}"}), 404
            file_path = full_path

        if file_path.endswith('.m4a'):
            segment_audio = AudioSegment.from_file(file_path, format="mp4")
        else:
            segment_audio = AudioSegment.from_mp3(file_path)

        # Find the first and last verses we need from this segment
        first_needed = verses[0]
        last_needed = verses[-1]

        # Extract the relevant portion
        segment_portion = segment_audio[first_needed['start_ms']
            :last_needed['end_ms']]

        # Add pause between segments (but not after the last segment)
        if i < len(segment_groups) - 1:
            segment_portion += AudioSegment.silent(duration=PAUSE_MS)

        # Merge into final audio
        merged_audio += segment_portion

    # Convert to bytes for streaming (use M4A format for consistency)
    buffer = io.BytesIO()
    merged_audio.export(buffer, format="mp4", codec="aac")
    buffer.seek(0)

    return Response(
        buffer.getvalue(),
        mimetype="audio/x-m4a",
        headers={
            "Content-Disposition": f"inline; filename={book}_{chapter}_{start_verse}-{end_verse}.m4a"
        }
    )


@app.route('/')
def root():
    return jsonify({
        "message": "Bible Audio API - PythonAnywhere",
        "scope": "all books",
        "status": "testing",
        "version": "0.1.0",
        "features": ["verse_audio", "word_timestamps", "search"]
    })


@app.route('/api/health')
def health_check():
    try:
        # Test database connection
        conn = get_db_connection()
        cursor = conn.cursor()

        # Check if verse_timestamps table exists and has data
        cursor.execute("SELECT COUNT(*) FROM verse_timestamps")
        verse_count = cursor.fetchone()[0]

        # Check if word_timestamps table exists and has data
        cursor.execute("SELECT COUNT(*) FROM word_timestamps")
        word_count = cursor.fetchone()[0]

        conn.close()

        return jsonify({
            "status": "healthy",
            "database": "connected",
            "verse_count": verse_count,
            "word_count": word_count,
            "database_path": f"data/{settings.get_voice_alias()}/audio_timestamps.db"
        })
    except Exception as e:
        return jsonify({
            "status": "unhealthy",
            "database": "disconnected",
            "error": str(e),
            "database_path": f"data/{settings.get_voice_alias()}/audio_timestamps.db"
        }), 500


@app.route('/api/diagnose')
def diagnose():
    """Diagnostic endpoint to check database files and paths"""
    import os

    diagnostics = {
        "current_working_directory": os.getcwd(),
        "files_in_directory": os.listdir('.'),
        "voice_alias": settings.get_voice_alias(),
        "expected_db_path": f"data/kjv/{settings.get_voice_alias()}/audio_timestamps.db",
        "fallback_db_exists": os.path.exists("john1.db"),
        "structured_db_exists": os.path.exists(f"data/kjv/{settings.get_voice_alias()}/audio_timestamps.db"),
        "data_directory_exists": os.path.exists("data"),
        "kjv_directory_exists": os.path.exists("data/kjv"),
        "voice_directory_exists": os.path.exists(f"data/kjv/{settings.get_voice_alias()}")
    }

    return jsonify(diagnostics)


@app.route('/api/verses/<version>/<book>/<chapter>/<verse_range>/audio')
def get_verse_audio_with_version(version, book, chapter, verse_range):
    return get_verse_audio_impl(version, book, chapter, verse_range)


@app.route('/api/verses/<book>/<chapter>/<verse_range>/audio')
def get_verse_audio(book, chapter, verse_range):
    return get_verse_audio_impl("kjv", book, chapter, verse_range)


def get_verse_audio_impl(version, book, chapter, verse_range):
    """Implementation for verse audio endpoints with segment support"""
    # Parse verse range (e.g., "1-5" -> start_verse=1, end_verse=5)
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        return jsonify({"error": f"Invalid verse range: {verse_range}"}), 400

    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        return jsonify({"error": f"Invalid range for {book} {chapter}: {verse_range}"}), 400

    # Get database connection for version
    conn = get_db_connection(version)
    try:
        cursor = conn.cursor()

        # Build verse references for the range
        verse_refs = []
        for verse_num in range(start_verse, end_verse + 1):
            verse_refs.append(f"{book.lower()}.{chapter}.{verse_num}")

        # Query all verses in the range
        placeholders = ','.join(['?' for _ in verse_refs])
        cursor.execute(
            f"SELECT verse_ref, start_ms, end_ms, file_path FROM verse_timestamps WHERE verse_ref IN ({placeholders})",
            verse_refs
        )
        verses = cursor.fetchall()

        # Sort verses numerically by verse number instead of alphabetically
        verses.sort(key=lambda v: int(v['verse_ref'].split('.')[-1]))

        if not verses:
            return jsonify({"error": f"Verse {verse_range} not found for version {version}"}), 404

        # Check if verses span multiple segments
        segment_paths = detect_segments_needed(verses)

        if len(segment_paths) == 1:
            # Single segment - use existing logic
            first_verse = verses[0]
            last_verse = verses[-1]

            # Use structured audio path with version
            audio_file = audio_synthesis.get_full_audio_path(
                book.lower(), int(chapter), "m4a", version)
            if not os.path.exists(audio_file):
                # Fallback to MP3 if M4A doesn't exist
                audio_file = audio_synthesis.get_full_audio_path(
                    book.lower(), int(chapter), "mp3", version)
                if not os.path.exists(audio_file):
                    return jsonify({"error": "Audio file not found"}), 404

            # Load the audio file
            if audio_file.endswith('.m4a'):
                audio = AudioSegment.from_file(audio_file, format="mp4")
            else:
                audio = AudioSegment.from_mp3(audio_file)

            # Extract the range segment
            range_segment = audio[first_verse['start_ms']:last_verse['end_ms']]

            # Convert to bytes for streaming
            buffer = io.BytesIO()

            # Export as AAC for consistency
            range_segment.export(buffer, format="mp4", codec="aac")

            buffer.seek(0)

            return Response(
                buffer.getvalue(),
                mimetype="audio/x-m4a",  # M4A MIMIE type
                headers={
                    "Content-Disposition": f"inline; filename={book}_{chapter}_{start_verse}-{end_verse}.m4a"
                }
            )
        else:
            # Multiple segments - merge them
            segment_groups = group_verses_by_segment(verses)
            return merge_and_serve_segments(segment_groups, start_verse, end_verse, book, int(chapter))

    finally:
        conn.close()


@app.route('/api/verses/<version>/<book>/<chapter>/<verse_range>/info')
def get_verse_info_with_version(version, book, chapter, verse_range):
    return get_verse_info_impl(version, book, chapter, verse_range)


@app.route('/api/verses/<book>/<chapter>/<verse_range>/info')
def get_verse_info(book, chapter, verse_range):
    return get_verse_info_impl("kjv", book, chapter, verse_range)


def get_verse_info_impl(version, book, chapter, verse_range):
    """Implementation for verse info endpoints with segment-aware timing"""
    # Parse verse range (e.g., "1-5" -> start_verse=1, end_verse=5)
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        return jsonify({"error": f"Invalid verse range: {verse_range}"}), 400

    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        return jsonify({"error": f"Invalid range for {book} {chapter}: {verse_range}"}), 400

    # Get query parameter
    include_words = request.args.get(
        'include_words', 'false').lower() == 'true'

    # Get database connection for version
    conn = get_db_connection(version)
    try:
        cursor = conn.cursor()

        # Build verse references for the range
        verse_refs = []
        for verse_num in range(start_verse, end_verse + 1):
            verse_refs.append(f"{book.lower()}.{chapter}.{verse_num}")

        # Query all verses in the range
        placeholders = ','.join(['?' for _ in verse_refs])
        cursor.execute(
            f"SELECT verse_ref, start_ms, end_ms, file_path FROM verse_timestamps WHERE verse_ref IN ({placeholders})",
            verse_refs
        )
        verses = cursor.fetchall()

        # Sort verses numerically by verse number instead of alphabetically
        verses.sort(key=lambda v: int(v['verse_ref'].split('.')[-1]))

        if not verses:
            return jsonify({"error": f"Verse {verse_range} not found for version {version}"}), 404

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
                "verse_ref": verse['verse_ref'],
                "start_ms": verse['start_ms'],
                "end_ms": verse['end_ms'],
                "word_count": 0  # Will be calculated if needed
            }

            # Add word-level timestamps if requested
            if include_words:
                # Get word timestamps for this verse
                cursor.execute(
                    "SELECT word, start_ms, end_ms FROM word_timestamps WHERE verse_ref = ? ORDER BY start_ms",
                    (verse['verse_ref'],)
                )
                word_rows = cursor.fetchall()

                if len(segment_paths) > 1:
                    # Apply timing offset for cross-segment requests
                    original_verse = next(
                        v for v in verses if v['verse_ref'] == verse['verse_ref'])
                    timing_offset = verse['start_ms'] - \
                        original_verse['start_ms']

                    adjusted_words = []
                    for word_row in word_rows:
                        adjusted_words.append({
                            "word": word_row['word'],
                            "start_ms": word_row['start_ms'] + timing_offset,
                            "end_ms": word_row['end_ms'] + timing_offset
                        })
                    verse_info["words"] = adjusted_words
                    verse_info["word_count"] = len(adjusted_words)
                else:
                    # Single segment - use original word timestamps
                    verse_info["words"] = [
                        {
                            "word": word_row['word'],
                            "start_ms": word_row['start_ms'],
                            "end_ms": word_row['end_ms']
                        }
                        for word_row in word_rows
                    ]
                    verse_info["word_count"] = len(word_rows)

            verse_data.append(verse_info)

        # Return JSON data
        return jsonify({
            "book": book,
            "chapter": int(chapter),
            "start_verse": start_verse,
            "end_verse": end_verse,
            "version": version,
            "segments": len(segment_paths),
            "verse_count": len(verse_data),
            "verses": verse_data
        })

    finally:
        conn.close()


@app.route('/api/words/search/<search_term>')
def search_words(search_term):
    """Search for specific words and their locations"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT verse_ref, word, start_ms, end_ms, word_index
            FROM word_timestamps 
            WHERE word LIKE ? 
            ORDER BY verse_ref, word_index
        """, (f"%{search_term}%",))

        results = cursor.fetchall()

        return {
            "search_term": search_term,
            "total_matches": len(results),
            "matches": [
                {
                    "verse_ref": row["verse_ref"],
                    "word": row["word"],
                    "start_ms": row["start_ms"],
                    "end_ms": row["end_ms"],
                    "index": row["word_index"]
                }
                for row in results
            ]
        }

    finally:
        conn.close()


@app.route('/api/chapters/<version>/<book>/<chapter>/audio')
def get_chapter_audio_with_version(version, book, chapter):
    return get_chapter_audio_impl(version, book, chapter)


@app.route('/api/chapters/<book>/<chapter>/audio')
def get_chapter_audio(book, chapter):
    return get_chapter_audio_impl("kjv", book, chapter)


def get_chapter_audio_impl(version, book, chapter):
    """Implementation for chapter audio endpoints"""
    # Use structured audio path with version
    audio_file = audio_synthesis.get_full_audio_path(
        book.lower(), int(chapter), "m4a", version)

    if not os.path.exists(audio_file):
        # Fallback to MP3 if M4A doesn't exist
        audio_file = audio_synthesis.get_full_audio_path(
            book.lower(), int(chapter), "mp3", version)
        if not os.path.exists(audio_file):
            return jsonify({"error": f"Chapter audio not found for version {version}"}), 404
        media_type = "audio/mpeg"
        filename = f"{book}_{chapter}.mp3"
    else:
        media_type = "audio/x-m4a"
        filename = f"{book}_{chapter}.m4a"

    return send_file(
        audio_file,
        mimetype=media_type,
        as_attachment=False,
        download_name=filename
    )


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000)
