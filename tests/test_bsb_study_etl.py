"""Unit tests for the BSB study ETL (scripts/build_bsb_study_db.py)."""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from scripts.build_bsb_study_db import (
    RawInterlinearRow,
    _normalize_greek_def_and_derivation,
    align_verse_tokens,
    clean_bsb_phrase,
    parse_cross_references,
    parse_headings,
    parse_verse_id,
)


def test_parse_headings_multiple_and_acrostic():
    assert parse_headings("<p class=|hdg|>The Creation") == [("hdg", "The Creation")]
    assert parse_headings(
        "<p class=|suphdg|>BOOK I <p class=|pshdg|>Psalms 1–41 <p class=|hdg|>The Two Paths"
    ) == [
        ("suphdg", "BOOK I"),
        ("pshdg", "Psalms 1–41"),
        ("hdg", "The Two Paths"),
    ]
    assert parse_headings("<p class=|acrostic|>&#1489;<br> BETH") == [
        ("acrostic", "ב BETH")
    ]
    assert parse_headings("<p class=|list2|>") == []
    assert parse_headings("<span class=|red|>") == []


def test_parse_cross_references_ranges_and_single_verses():
    cell = (
        "<br /><span class=|cross|>("
        "<a href =|../john/1.htm|>John 1:1–5</a>; "
        "<a href =|../hebrews/11.htm#4|>Hebrews 11:4</a>; "
        "<a href =|../1_chronicles/1.htm#4|>1 Chronicles 1:4–27</a>)"
        "</span>"
    )
    assert parse_cross_references(cell) == [
        ("John 1:1–5", "jhn", 1, 1, 5),
        ("Hebrews 11:4", "heb", 11, 4, 4),
        ("1 Chronicles 1:4–27", "1ch", 1, 4, 27),
    ]
    assert parse_cross_references("<p class=|indent1|>") == []


def test_parse_verse_id_and_clean_phrase():
    assert parse_verse_id("Genesis 1:1") == ("gen", 1, 1)
    assert parse_verse_id("Song of Solomon 2:4") == ("sng", 2, 4)
    assert parse_verse_id("1 Corinthians 13:4") == ("1co", 13, 4)
    assert clean_bsb_phrase("these [ walkways ]") == "these walkways"
    assert clean_bsb_phrase("[His]") == "His"
    assert clean_bsb_phrase("-") == ""
    assert clean_bsb_phrase("vvv") == ""
    assert clean_bsb_phrase(". . .") == ""


def test_align_verse_tokens_exact_suffix_and_fuzzy():
    # Exact many-to-one mapping (Genesis 1:1)
    rows = [
        RawInterlinearRow("בְּרֵאשִׁ֖ית", "bə·rê·šîṯ", "H7225", "Prep-b | N-fs", "", "In the beginning"),
        RawInterlinearRow("אֱלֹהִ֑ים", "’ĕ·lō·hîm", "H430", "N-mp", "", "God"),
        RawInterlinearRow("אֵ֥ת", "’êṯ", "H853", "DirObjM", "", ""),
        RawInterlinearRow("בָּרָ֣א", "bā·rā", "H1254", "V-Qal-Perf-3ms", "", "created"),
        RawInterlinearRow("הַשָּׁמַ֖יִם", "haš·šā·ma·yim", "H8064", "Art | N-mp", "", "the heavens"),
    ]
    db_words = ["In", "the", "beginning", "God", "created", "the", "heavens"]
    spans, kind = align_verse_tokens(rows, db_words)
    assert kind == "exact"
    assert spans == [(0, 2), (3, 3), (None, None), (4, 4), (5, 6)]

    # Suffix match (Psalm superscription prefix in TSV, omitted from verse 1 timestamps)
    psa_rows = [
        RawInterlinearRow("מִזְמ֥וֹר", "miz·mō·wr", "H4210", "N-ms", "", "A Psalm of David"),
        RawInterlinearRow("יְהוָ֥ה", "Yah·weh", "H3068", "N-proper-ms", "", "The LORD"),
        RawInterlinearRow("רֹ֝עִ֗י", "rō·‘î", "H7462", "V-Qal-Prtcpl-msc", "", "is my shepherd"),
    ]
    spans, kind = align_verse_tokens(psa_rows, ["The", "LORD", "is", "my", "shepherd"])
    assert kind == "suffix"
    assert spans == [(None, None), (0, 1), (2, 4)]

    # Fuzzy match (minor edition wording difference: "struck down" vs "killed")
    fuzzy_rows = [
        RawInterlinearRow("וַיַּךְ", "way·yaḵ", "H5221", "V", "", "He struck down"),
        RawInterlinearRow("אִישׁ", "’îš", "H376", "N", "", "an Egyptian"),
    ]
    spans, kind = align_verse_tokens(fuzzy_rows, ["He", "killed", "an", "Egyptian"])
    assert kind == "fuzzy"
    assert spans == [(0, 1), (2, 3)]


def test_normalize_greek_def_and_derivation_repairs_theos_and_kalos():
    deriv, sdef = _normalize_greek_def_and_derivation(
        "of uncertain affinity; a deity, especially (with G3588) the supreme Divinity",
        "figuratively, a magistrate; by Hebraism, very",
    )
    assert deriv == "of uncertain affinity"
    assert sdef.startswith("a deity, especially (with G3588) the supreme Divinity;")

    deriv2, sdef2 = _normalize_greek_def_and_derivation(
        "of uncertain affinity; properly, beautiful, but chiefly (figuratively) good",
        "",
    )
    assert deriv2 == "of uncertain affinity"
    assert sdef2.startswith("properly, beautiful")

