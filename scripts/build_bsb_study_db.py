"""
Build a normalized BSB Study SQLite database (study_bsb.db) from:
  1. Berean Standard Bible Translation Tables (bsb_tables.tsv — Public Domain / CC0)
  2. Strong's Hebrew Dictionary XML (OpenScriptures — Public Domain)
  3. Strong's Greek Dictionary XML (OpenScriptures / Ulrik Petersen — Public Domain)

Optionally aligns each interlinear phrase to exact word_index spans
[start_word_idx, end_word_idx] from a BSB word_timestamps SQLite DB.

Usage:
    conda run -n bible-audio-api python scripts/build_bsb_study_db.py \
      --tsv /tmp/bsb_tables.tsv \
      --strongs-hebrew /tmp/strongshebrew.xml \
      --strongs-greek /tmp/strongsgreek.xml \
      --timestamps-db /tmp/bsb_souer_timestamps.db \
      --output /tmp/study_bsb.db
"""

from __future__ import annotations

import argparse
import difflib
import html
import os
import re
import sqlite3
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

BSB_TABLES_URL = "https://bereanbible.com/bsb_tables.tsv"
STRONGS_HEBREW_URL = (
    "https://raw.githubusercontent.com/openscriptures/strongs/master/hebrew/StrongHebrewG.xml"
)
STRONGS_GREEK_URL = (
    "https://raw.githubusercontent.com/openscriptures/strongs/master/greek/"
    "StrongsGreekDictionaryXML_1.4/strongsgreek.xml"
)

BOOK_NAME_TO_ID: Dict[str, str] = {
    "Genesis": "gen", "Exodus": "exo", "Leviticus": "lev", "Numbers": "num",
    "Deuteronomy": "deu", "Joshua": "jos", "Judges": "jdg", "Ruth": "rut",
    "1 Samuel": "1sa", "2 Samuel": "2sa", "1 Kings": "1ki", "2 Kings": "2ki",
    "1 Chronicles": "1ch", "2 Chronicles": "2ch", "Ezra": "ezr", "Nehemiah": "neh",
    "Esther": "est", "Job": "job", "Psalm": "psa", "Psalms": "psa",
    "Proverbs": "pro", "Ecclesiastes": "ecc", "Song of Solomon": "sng",
    "Isaiah": "isa", "Jeremiah": "jer", "Lamentations": "lam", "Ezekiel": "ezk",
    "Daniel": "dan", "Hosea": "hos", "Joel": "jol", "Amos": "amo",
    "Obadiah": "oba", "Jonah": "jon", "Micah": "mic", "Nahum": "nam",
    "Habakkuk": "hab", "Zephaniah": "zep", "Haggai": "hag", "Zechariah": "zec",
    "Malachi": "mal", "Matthew": "mat", "Mark": "mrk", "Luke": "luk",
    "John": "jhn", "Acts": "act", "Romans": "rom", "1 Corinthians": "1co",
    "2 Corinthians": "2co", "Galatians": "gal", "Ephesians": "eph",
    "Philippians": "php", "Colossians": "col", "1 Thessalonians": "1th",
    "2 Thessalonians": "2th", "1 Timothy": "1ti", "2 Timothy": "2ti",
    "Titus": "tit", "Philemon": "phm", "Hebrews": "heb", "James": "jas",
    "1 Peter": "1pe", "2 Peter": "2pe", "1 John": "1jn", "2 John": "2jn",
    "3 John": "3jn", "Jude": "jud", "Revelation": "rev",
}

HREF_BOOK_TO_ID: Dict[str, str] = {
    name.lower().replace(" ", "_"): bid for name, bid in BOOK_NAME_TO_ID.items()
}
HREF_BOOK_TO_ID.update({
    "psalms": "psa",
    "songs": "sng",
    "song_of_songs": "sng",
})

UNTRANSLATED_MARKERS = {"", "-", ". . .", "vvv", "( -", ". . . )"}

HEADING_TYPES = {"hdg", "subhdg", "suphdg", "pshdg", "acrostic", "ihdg"}

SCHEMA_SQL = """
CREATE TABLE section_headings (
    book_id       TEXT    NOT NULL,
    chapter_num   INTEGER NOT NULL,
    verse_num     INTEGER NOT NULL,
    heading_order INTEGER NOT NULL,
    heading_type  TEXT    NOT NULL,
    text          TEXT    NOT NULL,
    PRIMARY KEY (book_id, chapter_num, verse_num, heading_order)
);

CREATE TABLE cross_references (
    book_id            TEXT    NOT NULL,
    chapter_num        INTEGER NOT NULL,
    verse_num          INTEGER NOT NULL,
    ref_order          INTEGER NOT NULL,
    display_ref        TEXT    NOT NULL,
    target_book_id     TEXT    NOT NULL,
    target_chapter     INTEGER NOT NULL,
    target_verse_start INTEGER,
    target_verse_end   INTEGER,
    PRIMARY KEY (book_id, chapter_num, verse_num, ref_order)
);

CREATE TABLE morph_codes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT    NOT NULL UNIQUE,
    description TEXT    NOT NULL
);

CREATE TABLE strongs_lexicon (
    code          TEXT PRIMARY KEY,
    language      TEXT NOT NULL,
    lemma         TEXT NOT NULL,
    translit      TEXT NOT NULL,
    pronunciation TEXT NOT NULL,
    short_def     TEXT NOT NULL,
    derivation    TEXT NOT NULL,
    kjv_usage     TEXT NOT NULL
);

CREATE TABLE interlinear_tokens (
    book_id        TEXT    NOT NULL,
    chapter_num    INTEGER NOT NULL,
    verse_num      INTEGER NOT NULL,
    token_order    INTEGER NOT NULL,
    start_word_idx INTEGER,
    end_word_idx   INTEGER,
    bsb_text       TEXT    NOT NULL,
    orig_word      TEXT    NOT NULL,
    translit       TEXT    NOT NULL,
    strongs_code   TEXT,
    morph_id       INTEGER,
    PRIMARY KEY (book_id, chapter_num, verse_num, token_order)
);

CREATE INDEX idx_headings_chapter ON section_headings (book_id, chapter_num);
CREATE INDEX idx_xrefs_chapter ON cross_references (book_id, chapter_num);
CREATE INDEX idx_interlinear_chapter ON interlinear_tokens (book_id, chapter_num);
CREATE INDEX idx_interlinear_strongs ON interlinear_tokens (strongs_code);
"""


@dataclass
class RawInterlinearRow:
    orig_word: str
    translit: str
    strongs_code: Optional[str]
    morph_code: str
    morph_desc: str
    bsb_text: str


def _clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _norm_word(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def parse_verse_id(verse_id: str) -> Optional[Tuple[str, int, int]]:
    m = re.match(r"^(.+?)\s+(\d+):(\d+)$", verse_id.strip())
    if not m:
        return None
    book_id = BOOK_NAME_TO_ID.get(m.group(1).strip())
    if not book_id:
        return None
    return book_id, int(m.group(2)), int(m.group(3))


def parse_headings(hdg_cell: str) -> List[Tuple[str, str]]:
    """Extract ordered (heading_type, text) tuples from a BSB Hdg cell."""
    raw = hdg_cell.strip()
    if not raw:
        return []

    parts = re.split(r"(<p\s+class=\|[^|]+\|>)", raw)
    results: List[Tuple[str, str]] = []
    current_type: Optional[str] = None

    for part in parts:
        m = re.match(r"<p\s+class=\|([^|]+)\|>", part)
        if m:
            current_type = m.group(1).strip().lower()
            continue
        if current_type in HEADING_TYPES:
            cleaned = re.sub(r"<br\s*/?>", " ", part, flags=re.IGNORECASE)
            cleaned = re.sub(r"<[^>]+>", "", cleaned)
            cleaned = _clean_whitespace(html.unescape(cleaned))
            if cleaned:
                results.append((current_type, cleaned))

    return results


def parse_cross_references(
    xref_cell: str,
) -> List[Tuple[str, str, int, Optional[int], Optional[int]]]:
    """
    Extract (display_ref, target_book_id, target_chapter, target_verse_start, target_verse_end)
    from a BSB Crossref cell.
    """
    raw = xref_cell.strip()
    if not raw:
        return []

    results: List[Tuple[str, str, int, Optional[int], Optional[int]]] = []
    for href, label in re.findall(r"<a\s+href\s*=\|([^|]+)\|>([^<]+)</a>", raw):
        display_ref = _clean_whitespace(html.unescape(label))
        if not display_ref:
            continue

        target_book: Optional[str] = None
        target_ch: Optional[int] = None
        v_start: Optional[int] = None
        v_end: Optional[int] = None

        # Parse display_ref first (e.g. "John 1:1–5", "1 Chronicles 1:4–27", "Psalm 23", "Jude 1:14")
        m_ref = re.match(
            r"^(.+?)\s+(\d+)(?::(\d+)(?:[–-](\d+))?)?$",
            display_ref,
        )
        if m_ref:
            book_name = m_ref.group(1).strip()
            target_book = BOOK_NAME_TO_ID.get(book_name)
            target_ch = int(m_ref.group(2))
            if m_ref.group(3):
                v_start = int(m_ref.group(3))
                v_end = int(m_ref.group(4)) if m_ref.group(4) else v_start

        # Fallback to href path (e.g. "../1_chronicles/1.htm#4")
        if not target_book or target_ch is None:
            m_href = re.search(r"([a-z0-9_]+)/(\d+)\.htm(?:#(\d+))?$", href.lower())
            if m_href:
                target_book = target_book or HREF_BOOK_TO_ID.get(m_href.group(1))
                if target_ch is None:
                    target_ch = int(m_href.group(2))
                if v_start is None and m_href.group(3):
                    v_start = int(m_href.group(3))
                    v_end = v_start

        if target_book and target_ch is not None:
            results.append((display_ref, target_book, target_ch, v_start, v_end))

    return results


def clean_bsb_phrase(bsb_cell: str) -> str:
    """Clean a BSB version cell for display (strips translator brackets & markers)."""
    s = bsb_cell.strip()
    if s in UNTRANSLATED_MARKERS:
        return ""
    s = re.sub(r"[\[\]]", " ", s)
    return _clean_whitespace(s)


def _tokenize_for_alignment(text: str) -> List[str]:
    """Split text on whitespace and em-dashes, returning normalized word tokens."""
    parts = re.split(r"[\s—–]+", text)
    return [nw for nw in (_norm_word(p) for p in parts) if nw]


def align_verse_tokens(
    rows: Sequence[RawInterlinearRow],
    db_words: Optional[Sequence[str]],
) -> Tuple[List[Tuple[Optional[int], Optional[int]]], str]:
    """
    Compute (start_word_idx, end_word_idx) for each RawInterlinearRow relative to
    word_timestamps' `word_index` (0-based indices into `db_words`).

    Returns (spans, match_kind) where match_kind is one of:
      "exact", "suffix", "fuzzy", "no_db"
    """
    if db_words is None:
        return [(None, None)] * len(rows), "no_db"

    # Build flat (subword_norm, db_word_index) list from db_words
    # (splitting on em-dashes preserves exact db_word_index for joined tokens like "Eliezer—the")
    db_flat: List[Tuple[str, int]] = []
    for widx, raw_word in enumerate(db_words):
        subwords = _tokenize_for_alignment(raw_word)
        for sw in subwords:
            db_flat.append((sw, widx))

    # Build flat (subword_norm, row_index) list from rows
    tsv_flat: List[Tuple[str, int]] = []
    for ridx, row in enumerate(rows):
        if not row.bsb_text:
            continue
        for sw in _tokenize_for_alignment(row.bsb_text):
            tsv_flat.append((sw, ridx))

    tsv_seq = [sw for sw, _ in tsv_flat]
    db_seq = [sw for sw, _ in db_flat]

    row_to_widxs: Dict[int, List[int]] = {}
    match_kind = "exact"

    if tsv_seq == db_seq:
        for (_, ridx), (_, widx) in zip(tsv_flat, db_flat):
            row_to_widxs.setdefault(ridx, []).append(widx)
    elif len(tsv_seq) > len(db_seq) and db_seq and tsv_seq[-len(db_seq):] == db_seq:
        # Psalm superscription prefix present in bsb_tables.tsv but excluded from verse 1 text
        match_kind = "suffix"
        offset = len(tsv_seq) - len(db_seq)
        for (_, ridx), (_, widx) in zip(tsv_flat[offset:], db_flat):
            row_to_widxs.setdefault(ridx, []).append(widx)
    else:
        match_kind = "fuzzy"
        # If there's a long unmatched prefix (e.g. Psalm superscription + minor text diff),
        # find best suffix alignment via SequenceMatcher
        sm = difflib.SequenceMatcher(None, tsv_seq, db_seq, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    ridx = tsv_flat[i1 + k][1]
                    widx = db_flat[j1 + k][1]
                    row_to_widxs.setdefault(ridx, []).append(widx)
            elif tag == "replace":
                # Map small local wording substitutions (e.g. "struck down" <-> "killed",
                # "associates" <-> "brothers") onto the corresponding db word span
                tsv_len = i2 - i1
                db_len = j2 - j1
                if tsv_len <= 6 and db_len <= 6:
                    span_widxs = [db_flat[j][1] for j in range(j1, j2)]
                    for k in range(tsv_len):
                        ridx = tsv_flat[i1 + k][1]
                        if tsv_len == db_len:
                            row_to_widxs.setdefault(ridx, []).append(span_widxs[k])
                        else:
                            row_to_widxs.setdefault(ridx, []).extend(span_widxs)

    spans: List[Tuple[Optional[int], Optional[int]]] = []
    for ridx in range(len(rows)):
        widxs = row_to_widxs.get(ridx)
        if widxs:
            spans.append((min(widxs), max(widxs)))
        else:
            spans.append((None, None))
    return spans, match_kind


def _extract_xml_text(elem: Optional[ET.Element]) -> str:
    if elem is None:
        return ""
    parts: List[str] = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        tag = child.tag.split("}")[-1]
        if tag == "strongsref":
            lang = child.attrib.get("language", "")
            num = child.attrib.get("strongs", "").lstrip("0") or "0"
            prefix = "H" if lang.upper().startswith("HEB") else "G"
            parts.append(f"{prefix}{num}")
        elif tag == "w" and child.attrib.get("src"):
            src = child.attrib["src"].lstrip("0") or "0"
            lemma = child.attrib.get("lemma", "")
            xlit = child.attrib.get("xlit", "")
            label = " ".join(p for p in (lemma, f"({xlit})" if xlit else "", f"H{src}") if p)
            parts.append(label)
        elif tag == "greek" and child.attrib.get("unicode"):
            uni = child.attrib.get("unicode", "")
            xlit = child.attrib.get("translit", "")
            parts.append(f"{uni} ({xlit})" if xlit else uni)
        else:
            parts.append(_extract_xml_text(child))
        if child.tail:
            parts.append(child.tail)
    return _clean_whitespace("".join(parts))


def parse_strongs_hebrew_xml(xml_path: str) -> List[Tuple[str, str, str, str, str, str, str, str]]:
    """Parse OpenScriptures StrongHebrewG.xml (Public Domain) into lexicon rows."""
    ns = {"o": "http://www.bibletechnologies.net/2003/OSIS/namespace"}
    tree = ET.parse(xml_path)
    root = tree.getroot()
    rows: List[Tuple[str, str, str, str, str, str, str, str]] = []

    for div in root.findall(".//o:div[@type='entry']", ns):
        num = (div.attrib.get("n") or "").strip().lstrip("0")
        if not num:
            continue
        code = f"H{num}"
        w_el = div.find("o:w", ns)
        lemma = (w_el.attrib.get("lemma", "") if w_el is not None else "").strip()
        translit = (w_el.attrib.get("xlit", "") if w_el is not None else "").strip()
        pron = (w_el.attrib.get("POS", "") if w_el is not None else "").strip()
        xml_lang = (w_el.attrib.get("{http://www.w3.org/XML/1998/namespace}lang", "heb") if w_el is not None else "heb")
        language = "Aramaic" if xml_lang == "arc" else "Hebrew"

        items = [
            _extract_xml_text(it)
            for it in div.findall("o:list/o:item", ns)
            if _extract_xml_text(it)
        ]
        explanation = ""
        derivation = ""
        kjv_usage = ""
        for note in div.findall("o:note", ns):
            ntype = note.attrib.get("type", "")
            text = _extract_xml_text(note)
            if ntype == "explanation":
                explanation = text
            elif ntype == "exegesis":
                derivation = text
            elif ntype == "translation":
                kjv_usage = text

        if explanation:
            short_def = explanation
        elif items:
            short_def = re.sub(r"^\d+[a-z]?\)\s*", "", items[0])
        else:
            short_def = kjv_usage

        rows.append((code, language, lemma, translit, pron, short_def, derivation, kjv_usage))

    return rows


def _split_top_level_semicolon(text: str) -> Tuple[str, str]:
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            return text[:i].strip(), text[i + 1 :].strip(" ;")
    return text.strip(" ;"), ""


_DERIVATION_PREFIX_RE = re.compile(
    r"^(?:\(?from\b|perhaps\b|probably\b|adverb\b|a prolonged\b|\([HG]\d+\)$)",
    re.IGNORECASE,
)


def _normalize_greek_def_and_derivation(derivation: str, short_def: str) -> Tuple[str, str]:
    """Repair strongsgreek.xml entries where part of the definition spilled into <strongs_derivation>."""
    head, tail = _split_top_level_semicolon(derivation)
    if tail and (not short_def or not _DERIVATION_PREFIX_RE.match(tail)):
        combined = f"{tail}; {short_def}" if short_def else tail
        return head, combined
    return derivation, short_def


def parse_strongs_greek_xml(xml_path: str) -> List[Tuple[str, str, str, str, str, str, str, str]]:
    """Parse OpenScriptures / Ulrik Petersen strongsgreek.xml (Public Domain) into lexicon rows."""
    tree = ET.parse(xml_path)
    root = tree.getroot()
    rows: List[Tuple[str, str, str, str, str, str, str, str]] = []

    for entry in root.findall(".//entry"):
        raw_num = (entry.attrib.get("strongs") or "").strip().lstrip("0")
        if not raw_num:
            continue
        code = f"G{raw_num}"
        grk_el = entry.find("greek")
        lemma = (grk_el.attrib.get("unicode", "") if grk_el is not None else "").strip()
        translit = (grk_el.attrib.get("translit", "") if grk_el is not None else "").strip()
        pron_el = entry.find("pronunciation")
        pron = (pron_el.attrib.get("strongs", "") if pron_el is not None else "").strip()

        short_def = _extract_xml_text(entry.find("strongs_def")).strip(" :")
        derivation = _extract_xml_text(entry.find("strongs_derivation")).strip(" ;")
        derivation, short_def = _normalize_greek_def_and_derivation(derivation, short_def)
        kjv_usage = re.sub(r"^:?--\s*", "", _extract_xml_text(entry.find("kjv_def"))).strip()

        rows.append((code, "Greek", lemma, translit, pron, short_def, derivation, kjv_usage))

    return rows


def _ensure_file(path: str, url: str) -> str:
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    print(f"Downloading {url} -> {path} ...")
    req = urllib.request.Request(url, headers={"User-Agent": "bible-audio-api-study-etl/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(path, "wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)
    return path


def load_timestamps_words(timestamps_db_path: str) -> Dict[str, List[str]]:
    conn = sqlite3.connect(timestamps_db_path)
    ts_words: Dict[str, List[str]] = {}
    for vref, _widx, word in conn.execute(
        "SELECT verse_ref, word_index, word FROM word_timestamps ORDER BY verse_ref, word_index"
    ):
        ts_words.setdefault(vref, []).append(word)
    conn.close()
    return ts_words


def build_study_db(
    tsv_path: str,
    hebrew_xml_path: str,
    greek_xml_path: str,
    output_db_path: str,
    timestamps_db_path: Optional[str] = None,
) -> Dict[str, int]:
    """Run the full ETL and write a clean, indexed SQLite study DB."""
    ts_words = load_timestamps_words(timestamps_db_path) if timestamps_db_path else None

    if os.path.exists(output_db_path):
        os.remove(output_db_path)

    conn = sqlite3.connect(output_db_path)
    conn.executescript(SCHEMA_SQL)

    # 1. Load Strong's Hebrew & Greek lexicons
    heb_lex = parse_strongs_hebrew_xml(hebrew_xml_path)
    grk_lex = parse_strongs_greek_xml(greek_xml_path)
    conn.executemany(
        """INSERT OR REPLACE INTO strongs_lexicon
           (code, language, lemma, translit, pronunciation, short_def, derivation, kjv_usage)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        heb_lex + grk_lex,
    )

    # 2. Stream bsb_tables.tsv grouped by verse
    headings_rows: List[Tuple[str, int, int, int, str, str]] = []
    xrefs_rows: List[Tuple[str, int, int, int, str, str, int, Optional[int], Optional[int]]] = []
    verse_raw_rows: Dict[Tuple[str, int, int], List[RawInterlinearRow]] = {}
    verse_order: List[Tuple[str, int, int]] = []
    heading_counters: Dict[Tuple[str, int, int], int] = {}
    xref_counters: Dict[Tuple[str, int, int], int] = {}
    morph_map: Dict[str, Tuple[int, str]] = {}

    cur_key: Optional[Tuple[str, int, int]] = None

    with open(tsv_path, "r", encoding="utf-8", errors="replace") as f:
        header = f.readline()
        if not header:
            raise ValueError(f"Empty TSV file: {tsv_path}")

        for line in f:
            cols = line.rstrip("\r\n").split("\t")
            if len(cols) < 23:
                cols += [""] * (23 - len(cols))

            vid = cols[12].strip()
            if vid:
                parsed = parse_verse_id(vid)
                if parsed:
                    cur_key = parsed
                    if cur_key not in verse_raw_rows:
                        verse_raw_rows[cur_key] = []
                        verse_order.append(cur_key)

            if cur_key is None:
                continue

            book_id, ch_num, v_num = cur_key

            hdg_cell = cols[13].strip()
            if hdg_cell:
                for htype, htext in parse_headings(hdg_cell):
                    idx = heading_counters.get(cur_key, 0)
                    heading_counters[cur_key] = idx + 1
                    headings_rows.append((book_id, ch_num, v_num, idx, htype, htext))

            xref_cell = cols[14].strip()
            if xref_cell:
                for disp, tbook, tch, tvs, tve in parse_cross_references(xref_cell):
                    idx = xref_counters.get(cur_key, 0)
                    xref_counters[cur_key] = idx + 1
                    xrefs_rows.append((book_id, ch_num, v_num, idx, disp, tbook, tch, tvs, tve))

            orig = cols[5].strip()
            bsb_clean = clean_bsb_phrase(cols[18])
            if not orig and not bsb_clean:
                continue

            translit = cols[7].strip()
            morph_code = cols[8].strip()
            morph_desc = cols[9].strip()
            str_heb = cols[10].strip()
            str_grk = cols[11].strip()

            strongs_code: Optional[str] = None
            if str_heb and str_heb.isdigit():
                strongs_code = f"H{int(str_heb)}"
            elif str_grk and str_grk.isdigit():
                strongs_code = f"G{int(str_grk)}"

            if morph_code and morph_code not in morph_map:
                morph_map[morph_code] = (len(morph_map) + 1, morph_desc or morph_code)

            verse_raw_rows[cur_key].append(
                RawInterlinearRow(
                    orig_word=orig,
                    translit=translit,
                    strongs_code=strongs_code,
                    morph_code=morph_code,
                    morph_desc=morph_desc,
                    bsb_text=bsb_clean,
                )
            )

    conn.executemany(
        "INSERT INTO morph_codes (id, code, description) VALUES (?, ?, ?)",
        [(mid, code, desc) for code, (mid, desc) in morph_map.items()],
    )
    conn.executemany(
        """INSERT INTO section_headings
           (book_id, chapter_num, verse_num, heading_order, heading_type, text)
           VALUES (?, ?, ?, ?, ?, ?)""",
        headings_rows,
    )
    conn.executemany(
        """INSERT INTO cross_references
           (book_id, chapter_num, verse_num, ref_order, display_ref,
            target_book_id, target_chapter, target_verse_start, target_verse_end)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        xrefs_rows,
    )

    # 3. Align per-verse tokens to word_timestamps word_index spans
    interlinear_rows: List[Tuple] = []
    stats = {
        "verses": len(verse_order),
        "headings": len(headings_rows),
        "cross_references": len(xrefs_rows),
        "morph_codes": len(morph_map),
        "strongs_hebrew": len(heb_lex),
        "strongs_greek": len(grk_lex),
        "interlinear_tokens": 0,
        "aligned_tokens": 0,
        "english_tokens": 0,
        "verses_exact": 0,
        "verses_suffix": 0,
        "verses_fuzzy": 0,
    }

    for key in verse_order:
        book_id, ch_num, v_num = key
        vref = f"{book_id}.{ch_num}.{v_num}"
        rows = verse_raw_rows[key]
        db_words = ts_words.get(vref) if ts_words is not None else None
        spans, match_kind = align_verse_tokens(rows, db_words)
        if match_kind == "exact":
            stats["verses_exact"] += 1
        elif match_kind == "suffix":
            stats["verses_suffix"] += 1
        elif match_kind == "fuzzy":
            stats["verses_fuzzy"] += 1

        for tok_idx, (row, (s_idx, e_idx)) in enumerate(zip(rows, spans)):
            morph_id = morph_map[row.morph_code][0] if row.morph_code else None
            if row.bsb_text:
                stats["english_tokens"] += 1
                if s_idx is not None:
                    stats["aligned_tokens"] += 1
            interlinear_rows.append(
                (
                    book_id,
                    ch_num,
                    v_num,
                    tok_idx,
                    s_idx,
                    e_idx,
                    row.bsb_text,
                    row.orig_word,
                    row.translit,
                    row.strongs_code,
                    morph_id,
                )
            )

    conn.executemany(
        """INSERT INTO interlinear_tokens
           (book_id, chapter_num, verse_num, token_order, start_word_idx, end_word_idx,
            bsb_text, orig_word, translit, strongs_code, morph_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        interlinear_rows,
    )
    stats["interlinear_tokens"] = len(interlinear_rows)

    conn.commit()
    conn.execute("VACUUM")
    conn.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Build normalized BSB Study SQLite DB")
    parser.add_argument("--tsv", default="/tmp/bsb_tables.tsv", help="Path to bsb_tables.tsv")
    parser.add_argument("--strongs-hebrew", default="/tmp/strongshebrew.xml", help="Path to StrongHebrewG.xml")
    parser.add_argument("--strongs-greek", default="/tmp/strongsgreek.xml", help="Path to strongsgreek.xml")
    parser.add_argument("--timestamps-db", default=None, help="Optional BSB audio_timestamps.db for word_index alignment")
    parser.add_argument("--output", default="/tmp/study_bsb.db", help="Output SQLite DB path")
    parser.add_argument("--download", action="store_true", help="Download missing input files automatically")
    args = parser.parse_args()

    if args.download:
        _ensure_file(args.tsv, BSB_TABLES_URL)
        _ensure_file(args.strongs_hebrew, STRONGS_HEBREW_URL)
        _ensure_file(args.strongs_greek, STRONGS_GREEK_URL)

    stats = build_study_db(
        tsv_path=args.tsv,
        hebrew_xml_path=args.strongs_hebrew,
        greek_xml_path=args.strongs_greek,
        output_db_path=args.output,
        timestamps_db_path=args.timestamps_db,
    )

    size_mb = os.path.getsize(args.output) / (1024 * 1024)
    print(f"\nBuilt {args.output} ({size_mb:.2f} MB)")
    for k, v in stats.items():
        print(f"  {k:<20}: {v:,}")
    if stats["english_tokens"]:
        pct = 100.0 * stats["aligned_tokens"] / stats["english_tokens"]
        print(f"  {'alignment_coverage':<20}: {pct:.3f}%")


if __name__ == "__main__":
    main()
