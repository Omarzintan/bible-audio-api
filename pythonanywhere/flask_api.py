from src.audio_synthesis import AudioSynthesis
from src.config import settings
from flask import Flask, jsonify, send_file, Response, request
from pydub import AudioSegment
import sqlite3
import io
import os
import json
import sys

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


@app.route('/')
def root():
    return jsonify({
        "message": "Bible Audio API - PythonAnywhere",
        "scope": "john-1-5",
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
    """Implementation for verse audio endpoints"""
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

        cursor.execute(
            "SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?", (f"{book.lower()}.{chapter}.{start_verse}",))
        first_verse = cursor.fetchone()

        cursor.execute(
            "SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?", (f"{book.lower()}.{chapter}.{end_verse}",))
        last_verse = cursor.fetchone()

        if not first_verse or not last_verse:
            return jsonify({"error": f"Verse {verse_range} not found for version {version}"}), 404

        # Use structured audio path with version
        audio_file = audio_synthesis.get_full_audio_path(
            book.lower(), int(chapter), "m4a", version)
        if not os.path.exists(audio_file):
            # Fallback to MP3 if M4A doesn't exist
            audio_file = audio_synthesis.get_full_audio_path(
                book.lower(), int(chapter), "mp3", version)
            if not os.path.exists(audio_file):
                return jsonify({"error": "Audio file not found"}), 404

        # Load and process audio (handle both MP3 and M4A)
        if audio_file.endswith('.m4a'):
            audio = AudioSegment.from_file(audio_file, format="mp4")
        else:
            audio = AudioSegment.from_mp3(audio_file)
        start_ms = first_verse["start_ms"]
        end_ms = last_verse["end_ms"]
        range_audio = audio[start_ms:end_ms]

        buffer = io.BytesIO()

        # Export as AAC for consistency
        range_audio.export(buffer, format="mp4", codec="aac")

        buffer.seek(0)

        return Response(
            buffer.read(),
            mimetype="audio/x-m4a",  # M4A MIME type
            headers={
                "Content-Disposition": f"inline; filename=john_1_{start_verse}-{end_verse}.m4a"}
        )
    finally:
        conn.close()


@app.route('/api/verses/john/1/<verse_range>/info')
def get_verse_info(verse_range):
    """Get verse info with optional word-level timestamps

    Query Parameters:
    - include_words: Set to 'true' to include word-level timestamps
    """
    # Parse verse range
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        return jsonify({"error": f"Invalid verse range: {verse_range}"}), 400

    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        return jsonify({"error": f"Invalid range for John 1: {verse_range}"}), 400

    # Get query parameter
    include_words = request.args.get(
        'include_words', 'false').lower() == 'true'

    conn = get_db_connection()
    try:
        verses = []
        total_words = 0

        for verse_num in range(start_verse, end_verse + 1):
            verse_ref = f"john.1.{verse_num}"

            # Get verse-level timing
            cursor = conn.cursor()
            cursor.execute(
                "SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?", (verse_ref,))
            verse_timing = cursor.fetchone()

            if not verse_timing:
                continue

            verse_data = {
                "verse_ref": verse_ref,
                "start_ms": verse_timing["start_ms"],
                "end_ms": verse_timing["end_ms"],
                "duration_ms": verse_timing["end_ms"] - verse_timing["start_ms"]
            }

            # Add word timestamps if requested
            if include_words:
                cursor.execute("""
                    SELECT word, start_ms, end_ms, word_index, confidence_score
                    FROM word_timestamps 
                    WHERE verse_ref = ? 
                    ORDER BY word_index
                """, (verse_ref,))
                word_rows = cursor.fetchall()

                # Build word array
                words = []
                for word_row in word_rows:
                    words.append({
                        "word": word_row["word"],
                        "start_ms": word_row["start_ms"],
                        "end_ms": word_row["end_ms"],
                        "word_index": word_row["word_index"],
                        "confidence_score": word_row["confidence_score"]
                    })

                verse_data["words"] = words
                verse_data["word_count"] = len(words)
                total_words += len(words)

            verses.append(verse_data)

        if not verses:
            return jsonify({"error": f"Verses {verse_range} not found"}), 404

        response = {
            "book": "john",
            "chapter": 1,
            "start_verse": start_verse,
            "end_verse": end_verse,
            "verse_count": len(verses),
            "start_ms": verses[0]["start_ms"],
            "end_ms": verses[-1]["end_ms"],
            "total_duration_ms": verses[-1]["end_ms"] - verses[0]["start_ms"],
            "verses": verses
        }

        # Add word count and total words if words were included
        if include_words:
            response["total_words"] = total_words

        return response

    finally:
        conn.close()


@app.route('/api/verses/john/1/<verse_range>/words')
def get_verse_words(verse_range):
    """Get just the word timestamps (lighter response)"""
    # Parse verse range
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        return jsonify({"error": f"Invalid verse range: {verse_range}"}), 400

    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        return jsonify({"error": f"Invalid range for John 1: {verse_range}"}), 400

    conn = get_db_connection()
    try:
        all_words = []

        for verse_num in range(start_verse, end_verse + 1):
            verse_ref = f"john.1.{verse_num}"

            cursor = conn.cursor()
            cursor.execute("""
                SELECT word, start_ms, end_ms, word_index
                FROM word_timestamps 
                WHERE verse_ref = ? 
                ORDER BY word_index
            """, (verse_ref,))

            verse_words = [
                {
                    "text": row["word"],
                    "start_ms": row["start_ms"],
                    "end_ms": row["end_ms"],
                    "index": row["word_index"],
                    "verse_ref": verse_ref
                }
                for row in cursor.fetchall()
            ]

            all_words.extend(verse_words)

        return {
            "verse_range": verse_range,
            "total_words": len(all_words),
            "words": all_words
        }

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


@app.route('/api/chapters/john/1/verses')
def get_chapter_verses():
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT verse_ref, start_ms, end_ms FROM verse_timestamps WHERE verse_ref LIKE 'john.1.%' ORDER BY verse_ref")
        results = cursor.fetchall()

        if not results:
            return jsonify({"error": "Chapter verses not found"}), 404

        verses = []
        for result in results:
            verses.append({
                "verse_ref": result["verse_ref"],
                "start_ms": result["start_ms"],
                "end_ms": result["end_ms"],
                "duration_ms": result["end_ms"] - result["start_ms"]
            })

        return verses
    finally:
        conn.close()


@app.route('/audio/john_1.m4a')
def serve_audio():
    audio_file = "john_1.m4a"

    if not os.path.exists(audio_file):
        return jsonify({"error": "Audio file not found"}), 404

    return send_file(
        audio_file,
        mimetype="audio/x-m4a",
        download_name="john_1.m4a"
    )


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
