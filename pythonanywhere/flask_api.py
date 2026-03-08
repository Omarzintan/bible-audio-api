from flask import Flask, jsonify, send_file, Response
from pydub import AudioSegment
import sqlite3
import io
import os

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
        "version": "0.1.0"
    })


@app.route('/api/health')
def health_check():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM verse_timestamps")
        count = cursor.fetchone()[0]
        conn.close()
        return jsonify({
            "status": "healthy",
            "database": "connected",
            "verses_count": count,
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

        audio_file = "john_1.mp3"
        if not os.path.exists(audio_file):
            return jsonify({"error": "Audio file not found"}), 404

        # Load and process audio
        audio = AudioSegment.from_mp3(audio_file)
        start_ms = first_verse["start_ms"]
        end_ms = last_verse["end_ms"]
        range_audio = audio[start_ms:end_ms]

        buffer = io.BytesIO()
        range_audio.export(buffer, format="mp3")
        buffer.seek(0)

        return Response(
            buffer.read(),
            mimetype="audio/mpeg",
            headers={
                "Content-Disposition": f"inline; filename=john_1_{start_verse}-{end_verse}.mp3"}
        )
    finally:
        conn.close()


@app.route('/api/verses/john/1/<verse_range>/info')
def get_verse_info(verse_range):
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
        verses = []

        for verse_num in range(start_verse, end_verse + 1):
            cursor.execute(
                "SELECT verse_ref, start_ms, end_ms FROM verse_timestamps WHERE verse_ref = ?", (f"john.1.{verse_num}",))
            result = cursor.fetchone()
            if result:
                verses.append({
                    "verse_ref": result["verse_ref"],
                    "start_ms": result["start_ms"],
                    "end_ms": result["end_ms"],
                    "duration_ms": result["end_ms"] - result["start_ms"]
                })

        if not verses:
            return jsonify({"error": f"Verses {verse_range} not found"}), 404

        return {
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
    finally:
        conn.close()


@app.route('/api/chapters/john/1/audio')
def get_chapter_audio():
    audio_file = "john_1.mp3"

    if not os.path.exists(audio_file):
        return jsonify({"error": "Chapter audio not found"}), 404

    return send_file(
        audio_file,
        mimetype="audio/mpeg",
        download_name="john_1.mp3"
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


@app.route('/audio/john_1.mp3')
def serve_audio():
    audio_file = "john_1.mp3"

    if not os.path.exists(audio_file):
        return jsonify({"error": "Audio file not found"}), 404

    return send_file(
        audio_file,
        mimetype="audio/mpeg",
        download_name="john_1.mp3"
    )


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
