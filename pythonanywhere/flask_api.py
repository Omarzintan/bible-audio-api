from flask import Flask, jsonify, send_file, Response, request
from pydub import AudioSegment
import sqlite3
import io
import os
import json

app = Flask(__name__)

# CORS headers


@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers',
                         'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods',
                         'GET,PUT,POST,DELETE,OPTIONS')
    return response


def get_db_connection():
    conn = sqlite3.connect('john1.db')
    conn.row_factory = sqlite3.Row
    return conn


@app.route('/')
def root():
    return jsonify({
        "message": "Bible Audio API - PythonAnywhere",
        "scope": "john-1",
        "status": "testing",
        "version": "0.1.0",
        "features": ["verse_audio", "word_timestamps", "search"]
    })


@app.route('/api/health')
def health_check():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Check verse timestamps
        cursor.execute("SELECT COUNT(*) FROM verse_timestamps")
        verse_count = cursor.fetchone()[0]

        # Check word timestamps
        cursor.execute("SELECT COUNT(*) FROM word_timestamps")
        word_count = cursor.fetchone()[0]

        conn.close()
        return jsonify({
            "status": "healthy",
            "database": "connected",
            "verses_count": verse_count,
            "words_count": word_count,
            "scope": "john-1"
        })
    except Exception as e:
        return jsonify({
            "status": "unhealthy",
            "database": "disconnected",
            "error": str(e),
            "scope": "john-1"
        })


@app.route('/api/verses/john/1/<verse_range>/audio')
def get_verse_audio(verse_range):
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
        cursor = conn.cursor()

        cursor.execute(
            "SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?", (f"john.1.{start_verse}",))
        first_verse = cursor.fetchone()

        cursor.execute(
            "SELECT start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?", (f"john.1.{end_verse}",))
        last_verse = cursor.fetchone()

        if not first_verse or not last_verse:
            return jsonify({"error": f"Verse {verse_range} not found"}), 404

        audio_file = "john_1.m4a"
        if not os.path.exists(audio_file):
            # Fallback to MP3 if M4A doesn't exist
            audio_file = "john_1.mp3"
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

        # ✅ FIX: Always export as AAC for consistency
        # pydub converts everything to WAV internally, so we need to encode to AAC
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


@app.route('/api/chapters/john/1/audio')
def get_chapter_audio():
    audio_file = "john_1.m4a"

    if not os.path.exists(audio_file):
        return jsonify({"error": "Chapter audio not found"}), 404

    return send_file(
        audio_file,
        mimetype="audio/x-m4a",
        download_name="john_1.m4a"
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
