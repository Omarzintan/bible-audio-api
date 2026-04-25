"""
Tests for generate_journeys.py

All tests use synthetic chapter data to avoid any DB dependency.
"""

import pytest
from generate_journeys import (
    SplitMode,
    _drain_pool,
    _schedule_independent,
    _schedule_sequential,
    _schedule_interleaved,
    build_ordered_pool,
    fmt,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_chapters(book, count, duration_s=300.0):
    """Create a list of synthetic chapter dicts for a given book."""
    return [{"book": book, "chapter": i + 1, "duration_s": duration_s} for i in range(count)]


def all_chapters(schedule, session):
    """Flatten all chapters from a session across every day."""
    return [ch for entry in schedule for ch in entry[f"{session}_chapters"]]


# ---------------------------------------------------------------------------
# SplitMode enum
# ---------------------------------------------------------------------------

class TestSplitMode:
    def test_values_match_strings(self):
        assert SplitMode.INDEPENDENT == "independent"
        assert SplitMode.SEQUENTIAL  == "sequential"
        assert SplitMode.INTERLEAVED == "interleaved"

    def test_construction_from_string(self):
        assert SplitMode("sequential") is SplitMode.SEQUENTIAL

    def test_invalid_mode_raises(self):
        with pytest.raises(ValueError):
            SplitMode("unknown_mode")


# ---------------------------------------------------------------------------
# _drain_pool
# ---------------------------------------------------------------------------

class TestDrainPool:
    def test_empty_pool_returns_empty(self):
        assert _drain_pool([], 300) == []

    def test_drains_until_target_reached(self):
        pool = make_chapters("gen", 5, duration_s=100.0)
        result = _drain_pool(pool, 250.0)
        assert len(result) == 3             # 100+100+100 = 300 > 250, stops after 3rd
        assert len(pool) == 2               # 2 remaining

    def test_drains_all_if_pool_shorter_than_target(self):
        pool = make_chapters("gen", 3, duration_s=100.0)
        result = _drain_pool(pool, 9999.0)
        assert len(result) == 3
        assert pool == []

    def test_pool_is_mutated_in_place(self):
        pool = make_chapters("gen", 4, duration_s=100.0)
        _drain_pool(pool, 200.0)
        assert len(pool) == 2

    def test_zero_target_returns_empty(self):
        pool = make_chapters("gen", 3, duration_s=100.0)
        result = _drain_pool(pool, 0)
        assert result == []
        assert len(pool) == 3


# ---------------------------------------------------------------------------
# build_ordered_pool
# ---------------------------------------------------------------------------

class TestBuildOrderedPool:
    def test_orders_by_book_list(self):
        chapters = make_chapters("matt", 2) + make_chapters("gen", 2)
        pool = build_ordered_pool(chapters, ["gen", "matt"])
        books = [ch["book"] for ch in pool]
        assert books == ["gen", "gen", "matt", "matt"]

    def test_chapters_within_book_are_sorted(self):
        chapters = [
            {"book": "gen", "chapter": 3, "duration_s": 100},
            {"book": "gen", "chapter": 1, "duration_s": 100},
            {"book": "gen", "chapter": 2, "duration_s": 100},
        ]
        pool = build_ordered_pool(chapters, ["gen"])
        assert [ch["chapter"] for ch in pool] == [1, 2, 3]

    def test_missing_books_are_skipped(self):
        chapters = make_chapters("gen", 2)
        pool = build_ordered_pool(chapters, ["gen", "rev"])
        assert len(pool) == 2
        assert all(ch["book"] == "gen" for ch in pool)

    def test_empty_book_list_returns_empty(self):
        chapters = make_chapters("gen", 3)
        assert build_ordered_pool(chapters, []) == []


# ---------------------------------------------------------------------------
# _schedule_independent
# ---------------------------------------------------------------------------

class TestScheduleIndependent:
    def _config(self, day_books, night_books, day_target=600, night_target=300):
        return {
            "day_books": day_books,
            "night_books": night_books,
            "day_target_s": day_target,
            "night_target_s": night_target,
        }

    def test_day_chapters_come_from_day_books(self):
        chapters = make_chapters("gen", 5) + make_chapters("matt", 5)
        config = self._config(["gen"], ["matt"])
        schedule = _schedule_independent(chapters, config)
        for entry in schedule:
            assert all(ch["book"] == "gen" for ch in entry["day_chapters"])
            assert all(ch["book"] == "matt" for ch in entry["night_chapters"])

    def test_all_chapters_are_covered(self):
        chapters = make_chapters("gen", 10, 100) + make_chapters("matt", 6, 100)
        config = self._config(["gen"], ["matt"], day_target=300, night_target=300)
        schedule = _schedule_independent(chapters, config)
        assert len(all_chapters(schedule, "day")) == 10
        assert len(all_chapters(schedule, "night")) == 6

    def test_days_are_numbered_sequentially(self):
        chapters = make_chapters("gen", 4, 100) + make_chapters("matt", 2, 100)
        schedule = _schedule_independent(chapters, self._config(["gen"], ["matt"]))
        assert [e["day"] for e in schedule] == list(range(1, len(schedule) + 1))


# ---------------------------------------------------------------------------
# _schedule_sequential
# ---------------------------------------------------------------------------

class TestScheduleSequential:
    def _config(self, books, day_target=300, night_target=300):
        return {"books": books, "day_target_s": day_target, "night_target_s": night_target}

    def test_chapters_flow_day_then_night(self):
        chapters = make_chapters("ps", 6, 100.0)
        schedule = _schedule_sequential(chapters, self._config(["ps"], 200, 200))
        day1 = schedule[0]
        assert day1["day_chapters"][0]["chapter"] == 1
        assert day1["night_chapters"][0]["chapter"] == 3  # picks up after day

    def test_all_chapters_covered_exactly_once(self):
        chapters = make_chapters("ps", 10, 100.0)
        schedule = _schedule_sequential(chapters, self._config(["ps"], 300, 300))
        covered = all_chapters(schedule, "day") + all_chapters(schedule, "night")
        assert len(covered) == 10
        assert sorted(ch["chapter"] for ch in covered) == list(range(1, 11))

    def test_pool_exhausted_mid_night_leaves_empty_night(self):
        """If pool runs out during the day session, night session is empty."""
        chapters = make_chapters("ps", 2, 100.0)
        schedule = _schedule_sequential(chapters, self._config(["ps"], 300, 300))
        assert len(schedule) == 1
        assert len(schedule[0]["day_chapters"]) == 2
        assert schedule[0]["night_chapters"] == []


# ---------------------------------------------------------------------------
# _schedule_interleaved
# ---------------------------------------------------------------------------

class TestScheduleInterleaved:
    def _config(self, group_a, group_b, a_target=300, b_target=300):
        return {
            "group_a": group_a,
            "group_b": group_b,
            "a_per_session_s": a_target,
            "b_per_session_s": b_target,
        }

    def test_both_sessions_contain_both_groups(self):
        chapters = make_chapters("gen", 10, 100) + make_chapters("matt", 10, 100)
        config = self._config(["gen"], ["matt"], 300, 300)
        schedule = _schedule_interleaved(chapters, config)
        for entry in schedule:
            for session in ("day", "night"):
                books = {ch["book"] for ch in entry[f"{session}_chapters"]}
                assert "gen" in books
                assert "matt" in books

    def test_group_a_and_b_consumed_independently(self):
        chapters = make_chapters("gen", 6, 100) + make_chapters("matt", 3, 100)
        config = self._config(["gen"], ["matt"], 300, 300)
        schedule = _schedule_interleaved(chapters, config)
        total_gen  = sum(1 for ch in all_chapters(schedule, "day") + all_chapters(schedule, "night") if ch["book"] == "gen")
        total_matt = sum(1 for ch in all_chapters(schedule, "day") + all_chapters(schedule, "night") if ch["book"] == "matt")
        assert total_gen == 6
        assert total_matt == 3

    def test_chapters_not_repeated(self):
        chapters = make_chapters("gen", 6, 100) + make_chapters("matt", 6, 100)
        schedule = _schedule_interleaved(chapters, self._config(["gen"], ["matt"]))
        all_ch = all_chapters(schedule, "day") + all_chapters(schedule, "night")
        gen_chapters  = sorted(ch["chapter"] for ch in all_ch if ch["book"] == "gen")
        matt_chapters = sorted(ch["chapter"] for ch in all_ch if ch["book"] == "matt")
        assert gen_chapters  == list(range(1, 7))
        assert matt_chapters == list(range(1, 7))


# ---------------------------------------------------------------------------
# fmt
# ---------------------------------------------------------------------------

class TestFmt:
    def test_seconds_only(self):
        assert fmt(45) == "0m 45s"

    def test_minutes_and_seconds(self):
        assert fmt(90) == "1m 30s"

    def test_hours_minutes_seconds(self):
        assert fmt(3661) == "1h 1m 1s"

    def test_exact_hour(self):
        assert fmt(3600) == "1h 0m 0s"
