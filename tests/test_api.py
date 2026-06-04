"""
Unit tests for the Bible Audio Flask API.
Uses Flask's test client and mocks the DB to avoid requiring live data.
"""
import pytest
import sqlite3
from unittest.mock import patch, MagicMock


@pytest.fixture
def client():
    from flask_api import app
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@pytest.fixture
def in_memory_db():
    """Minimal in-memory SQLite DB with the expected schema and one test verse."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE verse_timestamps (
            verse_ref TEXT, file_path TEXT,
            start_ms INTEGER, end_ms INTEGER, segment_index INTEGER DEFAULT 0
        );
        CREATE TABLE word_timestamps (
            verse_ref TEXT, word TEXT, start_ms INTEGER, end_ms INTEGER, word_index INTEGER
        );
        INSERT INTO verse_timestamps VALUES ('jhn.1.1', 'm4a/web/jhn/jhn_1.m4a', 0, 5000, 0);
        INSERT INTO verse_timestamps VALUES ('jhn.1.2', 'm4a/web/jhn/jhn_1.m4a', 5000, 9000, 0);
        INSERT INTO verse_timestamps VALUES ('jhn.1.3', 'm4a/web/jhn/jhn_1.m4a', 9000, 13000, 0);
        INSERT INTO word_timestamps VALUES ('jhn.1.1', 'In', 0, 300, 0);
        INSERT INTO word_timestamps VALUES ('jhn.1.1', 'the', 300, 500, 1);
        INSERT INTO word_timestamps VALUES ('jhn.1.1', 'beginning', 500, 1100, 2);
    """)
    return conn


# ---------------------------------------------------------------------------
# Root / health
# ---------------------------------------------------------------------------

def test_root(client):
    r = client.get("/")
    assert r.status_code == 200
    data = r.get_json()
    assert data["status"] == "testing"
    assert "features" in data


def test_health_check_healthy(client, in_memory_db):
    with patch("flask_api.get_db_connection", return_value=in_memory_db):
        r = client.get("/api/health")
    assert r.status_code == 200
    data = r.get_json()
    assert data["status"] == "healthy"
    assert data["verse_count"] >= 1


def test_health_check_db_error(client):
    with patch("flask_api.get_db_connection", side_effect=Exception("no db")):
        r = client.get("/api/health")
    assert r.status_code == 500
    assert r.get_json()["status"] == "unhealthy"


# ---------------------------------------------------------------------------
# Verse range validation (no DB needed — pure input parsing)
# ---------------------------------------------------------------------------

def test_invalid_verse_range_format(client):
    r = client.get("/api/verses/jhn/1/abc/info")
    assert r.status_code == 400


def test_invalid_verse_range_reversed(client):
    r = client.get("/api/verses/jhn/1/5-3/info")
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Verse info with mocked DB
# ---------------------------------------------------------------------------

def test_verse_info_single(client, in_memory_db):
    with patch("flask_api.get_db_connection", return_value=in_memory_db):
        r = client.get("/api/verses/web/jhn/1/1/info")
    assert r.status_code == 200
    data = r.get_json()
    assert data["verse_count"] == 1
    assert data["verses"][0]["verse_ref"] == "jhn.1.1"
    assert data["verses"][0]["start_ms"] == 0
    assert data["verses"][0]["end_ms"] == 5000


def test_verse_info_range(client, in_memory_db):
    with patch("flask_api.get_db_connection", return_value=in_memory_db):
        r = client.get("/api/verses/web/jhn/1/1-3/info")
    assert r.status_code == 200
    data = r.get_json()
    assert data["verse_count"] == 3
    assert data["verses"][0]["verse_ref"] == "jhn.1.1"
    assert data["verses"][-1]["verse_ref"] == "jhn.1.3"


def test_verse_info_not_found(client, in_memory_db):
    with patch("flask_api.get_db_connection", return_value=in_memory_db):
        r = client.get("/api/verses/web/jhn/1/100-105/info")
    assert r.status_code == 404


def test_verse_info_includes_word_timestamps(client, in_memory_db):
    with patch("flask_api.get_db_connection", return_value=in_memory_db):
        r = client.get("/api/verses/web/jhn/1/1/info?include_words=true")
    assert r.status_code == 200
    data = r.get_json()
    words = data["verses"][0].get("words", [])
    assert len(words) > 0
    assert words[0]["word"] == "In"
