from flask import Flask, jsonify, send_file, Response, request
from pydub import AudioSegment
from auth import require_auth
from journeys import get_all_journeys, get_journey_metadata, get_journey_day
import sqlite3
import io
import os
import json
import sys

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.audio_synthesis import AudioSynthesis
from src.config import settings

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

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


def get_db_connection(version="kjv", voice_alias=None):
    """Get database connection for specific version"""
    alias = voice_alias or settings.get_voice_alias()
    db_path = f"data/{version}/{alias}/audio_timestamps.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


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
    voice_id = request.args.get('voice_id', None)
    # Parse verse range (e.g., "1-5" -> start_verse=1, end_verse=5)
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        return jsonify({"error": f"Invalid verse range: {verse_range}"}), 400

    if start_verse < 1 or start_verse > end_verse:
        return jsonify({"error": f"Invalid range for {book} {chapter}: {verse_range}"}), 400

    # Get database connection for version
    conn = get_db_connection(version, voice_alias=voice_id)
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

        first_verse = verses[0]
        last_verse = verses[-1]

        audio_file = first_verse['file_path']
        if not os.path.exists(audio_file):
            full_path = f"{settings.audio_storage_path}/{audio_file}"
            if os.path.exists(full_path):
                audio_file = full_path
            else:
                return jsonify({"error": f"Audio file not found: {audio_file}"}), 404

        if audio_file.endswith('.m4a'):
            audio = AudioSegment.from_file(audio_file, format="mp4")
        else:
            audio = AudioSegment.from_mp3(audio_file)

        range_segment = audio[first_verse['start_ms']:last_verse['end_ms']]
        buffer = io.BytesIO()
        range_segment.export(buffer, format="mp4", codec="aac")
        buffer.seek(0)

        return Response(
            buffer.getvalue(),
            mimetype="audio/x-m4a",
            headers={
                "Content-Disposition": f"inline; filename={book}_{chapter}_{start_verse}-{end_verse}.m4a"
            }
        )

    finally:
        conn.close()


@app.route('/api/verses/<version>/<book>/<chapter>/<verse_range>/info')
@require_auth
def get_verse_info_with_version(version, book, chapter, verse_range):
    return get_verse_info_impl(version, book, chapter, verse_range)


@app.route('/api/verses/<book>/<chapter>/<verse_range>/info')
@require_auth
def get_verse_info(book, chapter, verse_range):
    return get_verse_info_impl("kjv", book, chapter, verse_range)


@app.route('/audio/<path:file_path>')
def serve_audio_file(file_path):
    """Serve static audio file with Range support for client-side seeking"""
    resolved = os.path.abspath(file_path)
    if not os.path.exists(resolved):
        resolved = os.path.abspath(
            f"{settings.audio_storage_path}/{file_path}")
        if not os.path.exists(resolved):
            return jsonify({"error": f"Audio file not found: {file_path}"}), 404
    return send_file(resolved, mimetype="audio/x-m4a", conditional=True)


@app.route('/api/verses/<version>/<book>/<chapter>/<verse_range>/stream')
@require_auth
def get_verse_stream_with_version(version, book, chapter, verse_range):
    return get_verse_stream_impl(version, book, chapter, verse_range)


@app.route('/api/verses/<book>/<chapter>/<verse_range>/stream')
@require_auth
def get_verse_stream(book, chapter, verse_range):
    return get_verse_stream_impl("kjv", book, chapter, verse_range)


def get_verse_stream_impl(version, book, chapter, verse_range):
    """Return audio URL(s) and timing info for client-side streaming.
    Single segment: returns one URL + verse seek positions.
    Multi-segment: returns per-segment URLs + timing offsets for ConcatenatingAudioSource.
    """
    voice_id = request.args.get('voice_id', None)
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        return jsonify({"error": f"Invalid verse range: {verse_range}"}), 400

    if start_verse < 1 or start_verse > end_verse:
        return jsonify({"error": f"Invalid range for {book} {chapter}: {verse_range}"}), 400

    conn = get_db_connection(version, voice_alias=voice_id)
    try:
        cursor = conn.cursor()

        verse_refs = [f"{book.lower()}.{chapter}.{v}" for v in range(
            start_verse, end_verse + 1)]
        placeholders = ','.join(['?' for _ in verse_refs])
        cursor.execute(
            f"SELECT verse_ref, start_ms, end_ms, file_path FROM verse_timestamps WHERE verse_ref IN ({placeholders})",
            verse_refs
        )
        verses = cursor.fetchall()
        verses.sort(key=lambda v: int(v['verse_ref'].split('.')[-1]))

        if not verses:
            return jsonify({"error": f"Verse {verse_range} not found for version {version}"}), 404

        return jsonify({
            "type": "single",
            "book": book,
            "chapter": int(chapter),
            "start_verse": start_verse,
            "end_verse": end_verse,
            "version": version,
            "url": f"/audio/{verses[0]['file_path'].removeprefix('audio/')}",
            "start_ms": verses[0]['start_ms'],
            "end_ms": verses[-1]['end_ms'],
            "verses": [
                {"verse_ref": v['verse_ref'],
                    "start_ms": v['start_ms'], "end_ms": v['end_ms']}
                for v in verses
            ]
        })

    finally:
        conn.close()


def get_verse_info_impl(version, book, chapter, verse_range):
    """Implementation for verse info endpoints with segment-aware timing"""
    voice_id = request.args.get('voice_id', None)
    # Parse verse range (e.g., "1-5" -> start_verse=1, end_verse=5)
    try:
        if '-' in verse_range:
            start_verse, end_verse = map(int, verse_range.split('-'))
        else:
            start_verse = end_verse = int(verse_range)
    except ValueError:
        return jsonify({"error": f"Invalid verse range: {verse_range}"}), 400

    if start_verse < 1 or start_verse > end_verse:
        return jsonify({"error": f"Invalid range for {book} {chapter}: {verse_range}"}), 400

    # Get query parameters
    include_words = request.args.get(
        'include_words', 'false').lower() == 'true'

    # Get database connection for version
    conn = get_db_connection(version, voice_alias=voice_id)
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

        verse_data = []
        for verse in verses:
            verse_info = {
                "verse_ref": verse['verse_ref'],
                "start_ms": verse['start_ms'],
                "end_ms": verse['end_ms'],
                "word_count": 0
            }

            if include_words:
                cursor.execute(
                    "SELECT word, start_ms, end_ms FROM word_timestamps WHERE verse_ref = ? ORDER BY start_ms",
                    (verse['verse_ref'],)
                )
                word_rows = cursor.fetchall()
                verse_info["words"] = [
                    {"word": w['word'], "start_ms": w['start_ms'],
                        "end_ms": w['end_ms']}
                    for w in word_rows
                ]
                verse_info["word_count"] = len(word_rows)

            verse_data.append(verse_info)

        return jsonify({
            "book": book,
            "chapter": int(chapter),
            "start_verse": start_verse,
            "end_verse": end_verse,
            "version": version,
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
    voice_id = request.args.get('voice_id', None)
    synth = AudioSynthesis(
        voice_alias=voice_id) if voice_id else audio_synthesis
    # Use structured audio path with version
    audio_file = synth.get_full_audio_path(
        book.lower(), int(chapter), "m4a", version=version)

    if not os.path.exists(audio_file):
        # Fallback to MP3 if M4A doesn't exist
        audio_file = synth.get_full_audio_path(
            book.lower(), int(chapter), "mp3", version=version)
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


PLAN_DIR = os.path.dirname(os.path.abspath(__file__))
VALID_COMMITMENTS = {"commuter", "deep_dive", "sprint"}

_plan_cache = {}


def _load_plan(commitment):
    if commitment not in _plan_cache:
        path = os.path.join(PLAN_DIR, f"bible_plan_{commitment}.json")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            _plan_cache[commitment] = json.load(f)
    return _plan_cache[commitment]


@app.route('/api/v1/schedule/<commitment>')
@require_auth
def get_schedule(commitment):
    if commitment not in VALID_COMMITMENTS:
        return jsonify({"error": f"Unknown commitment. Choose from: {sorted(VALID_COMMITMENTS)}"}), 400
    plan = _load_plan(commitment)
    if plan is None:
        return jsonify({"error": f"Plan file for '{commitment}' not found on server"}), 404
    return jsonify(plan)


@app.route('/api/v1/schedule/<commitment>/metadata')
@require_auth
def get_schedule_metadata(commitment):
    if commitment not in VALID_COMMITMENTS:
        return jsonify({"error": f"Unknown commitment. Choose from: {sorted(VALID_COMMITMENTS)}"}), 400
    plan = _load_plan(commitment)
    if plan is None:
        return jsonify({"error": f"Plan file for '{commitment}' not found on server"}), 404
    return jsonify(plan["metadata"])


@app.route('/api/v1/schedule/<commitment>/<int:day>')
@require_auth
def get_schedule_day(commitment, day):
    if commitment not in VALID_COMMITMENTS:
        return jsonify({"error": f"Unknown commitment. Choose from: {sorted(VALID_COMMITMENTS)}"}), 400
    plan = _load_plan(commitment)
    if plan is None:
        return jsonify({"error": f"Plan file for '{commitment}' not found on server"}), 404
    total_days = plan["metadata"]["total_days"]
    if day < 1 or day > total_days:
        return jsonify({"error": f"Day {day} out of range (1-{total_days})"}), 404
    return jsonify(plan["schedule"][day - 1])


@app.route('/api/v1/journeys')
@require_auth
def list_journeys():
    return jsonify(get_all_journeys())


@app.route('/api/v1/journeys/<journey_id>/metadata')
@require_auth
def journey_metadata(journey_id):
    data = get_journey_metadata(journey_id)
    if data is None:
        return jsonify({"error": f"Journey '{journey_id}' not found"}), 404
    return jsonify(data)


@app.route('/api/v1/journeys/<journey_id>/day/<int:day>')
@require_auth
def journey_day(journey_id, day):
    data = get_journey_day(journey_id, day)
    if data is None:
        journey = get_journey_metadata(journey_id)
        if journey is None:
            return jsonify({"error": f"Journey '{journey_id}' not found"}), 404
        return jsonify({"error": f"Day {day} out of range (1–{journey['total_days']})"}), 404
    return jsonify(data)


@app.route('/api/v1/chapters')
@require_auth
def get_all_chapter_durations():
    """Return a flat list of {book, chapter, duration_s} for all chapters in a version."""
    version = request.args.get('version', 'kjv')
    voice_id = request.args.get('voice_id', None)
    conn = get_db_connection(version, voice_alias=voice_id)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT book, chapter,
                   ROUND((MAX(end_ms) - MIN(start_ms)) / 1000.0, 2) AS duration_s
            FROM (
                SELECT
                    substr(verse_ref, 1, instr(verse_ref, '.') - 1) AS book,
                    CAST(substr(verse_ref, instr(verse_ref, '.') + 1,
                        instr(substr(verse_ref, instr(verse_ref, '.') + 1), '.') - 1)
                    AS INTEGER) AS chapter,
                    start_ms, end_ms
                FROM verse_timestamps
            ) t
            GROUP BY book, chapter
        """)
        rows = cursor.fetchall()
        return jsonify([{"book": r["book"], "chapter": r["chapter"], "duration_s": r["duration_s"]} for r in rows])
    finally:
        conn.close()


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000)
