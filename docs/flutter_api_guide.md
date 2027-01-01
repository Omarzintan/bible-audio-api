# Bible Audio API — Flutter Integration Guide

**Base URL:** `https://api.cadencebible.org`

---

## Available Endpoints

### 1. Chapter Audio Metadata
```
GET /api/chapters/{version}/{book}/{chapter}/audio?voice={voice}
```
Returns all verse and word-level timestamps for a chapter, plus the audio file URL and chapter `start_ms`/`end_ms`.

**Query params:**
- `voice` — optional, defaults to `marcus`

**Example:**
```
GET /api/chapters/kjv/john/3/audio?voice=default
GET /api/chapters/web/jhn/3/audio
```

**Response:**
```json
{
  "audio_url": "https://.../audio/kjv/default/john/3",
  "book": "john",
  "chapter": 3,
  "verse_count": 36,
  "start_ms": 0,
  "end_ms": 212120,
  "verses": [
    { "verse_ref": "john.3.1", "start_ms": 0, "end_ms": 4200 },
    { "verse_ref": "john.3.2", "start_ms": 4200, "end_ms": 9100 }
  ],
  "words": [
    { "verse_ref": "john.3.1", "word": "Now", "start_ms": 2060, "end_ms": 2380, "word_index": 0 },
    { "verse_ref": "john.3.1", "word": "there", "start_ms": 2380, "end_ms": 2590, "word_index": 1 }
  ]
}
```

---

### 2. Verse Range Audio Metadata
```
GET /api/verses/{version}/{book}/{chapter}/{verse_range}/audio?voice={voice}
```
Returns verse + word-level timestamps for a single verse or range, plus `start_ms`/`end_ms` offsets to seek to within the chapter audio file.

**Verse range formats:** `1`, `1-5`, `16`

**Max range:** 98 verses

**Example:**
```
GET /api/verses/kjv/john/3/16/audio?voice=default
GET /api/verses/web/jhn/3/1-5/audio
```

**Response:**
```json
{
  "audio_url": "https://.../audio/kjv/default/john/3",
  "book": "john",
  "chapter": 3,
  "verse_range": "16",
  "start_ms": 52400,
  "end_ms": 58100,
  "verses": [
    { "verse_ref": "john.3.16", "start_ms": 52400, "end_ms": 58100 }
  ],
  "words": [
    { "verse_ref": "john.3.16", "word": "For", "start_ms": 52400, "end_ms": 52600, "word_index": 0 },
    { "verse_ref": "john.3.16", "word": "God", "start_ms": 52600, "end_ms": 52900, "word_index": 1 }
  ]
}
```

---

### 3. Audio Stream
```
GET  /audio/{version}/{voice}/{book}/{chapter}
HEAD /audio/{version}/{voice}/{book}/{chapter}
```
Streams the M4A audio file directly from R2. Supports HTTP `Range` requests for seeking.

**Example:**
```
GET /audio/kjv/default/john/3
GET /audio/web/marcus/jhn/3
```

**Headers returned:**
- `Content-Type: audio/mp4`
- `Accept-Ranges: bytes`
- `Cache-Control: public, max-age=86400`

Use `HEAD` to get file size before streaming.

---

### 4. All Chapter Durations
```
GET /api/chapters?version={version}&voice={voice}
```
Returns a flat list of `{book, chapter, duration_s}` for every chapter in a version. Used to build journey schedules or display reading time estimates.

**Query params:**
- `version` — optional, defaults to `kjv`
- `voice` — optional, defaults to `marcus` (**must pass `voice=default` for KJV**)

**Example:**
```
GET /api/chapters?version=kjv&voice=default
GET /api/chapters?version=web
```

**Response:**
```json
[
  { "book": "1chr", "chapter": 1, "duration_s": 312.44 },
  { "book": "1chr", "chapter": 2, "duration_s": 289.12 },
  ...
  { "book": "zeph", "chapter": 3, "duration_s": 231.06 }
]
```

Books are ordered alphabetically, chapters numerically within each book. Returns `[]` if the version/voice combination has no data.

---

### 5. Health Check
```
GET /api/health
```
```json
{ "status": "ok", "verse_count": 62205 }
```

---

### 6. List Journeys
```
GET /api/journeys
```
Returns the catalog of all available journeys.

**Response:**
```json
[
  { "id": "psalms", "title": "The Psalms", "description": "A journey through the Psalms, morning and evening", "icon": "auto_stories" },
  { "id": "whole_bible_balanced", "title": "The Whole Bible", "description": "A balanced journey through the entire Bible", "icon": "menu_book" }
]
```

---

### 7. Journey Metadata
```
GET /api/journeys/{id}/metadata
```
Returns full metadata for a single journey.

**Example:**
```
GET /api/journeys/psalms/metadata
```

**Response:**
```json
{
  "id": "psalms",
  "title": "The Psalms",
  "description": "A journey through the Psalms, morning and evening",
  "icon": "auto_stories",
  "total_days": 13,
  "total_chapters": 150,
  "total_listening_time": "2h 17m 4s"
}
```

---

### 8. Journey Day
```
GET /api/journeys/{id}/day/{day}
```
Returns the day and night reading sessions for a specific day of a journey.

**Example:**
```
GET /api/journeys/psalms/day/1
```

**Response:**
```json
{
  "day": 1,
  "day_session": {
    "chapters": [
      { "book": "ps", "chapter": 1, "duration_s": 62.5 },
      { "book": "ps", "chapter": 2, "duration_s": 55.1 }
    ],
    "total_duration": 612.3,
    "formatted_time": "10m 12s"
  },
  "night_session": {
    "chapters": [
      { "book": "ps", "chapter": 12, "duration_s": 48.9 }
    ],
    "total_duration": 598.7,
    "formatted_time": "9m 58s"
  }
}
```

**Error responses:**
- `404` — journey ID not found
- `404` — day out of range (includes valid range in message)

---

### 9. Chapter Study Metadata (Headings & Cross-References)
```
GET /api/study/{version}/{book}/{chapter}
```
Returns section headings and structured cross-references for a chapter (currently populated for `bsb`). Designed to be fetched in parallel with `/api/text/{version}/{book}/{chapter}` without altering the text response schema.

**Example:**
```
GET /api/study/bsb/gen/1
```

**Response:**
```json
{
  "version": "bsb",
  "book": "gen",
  "chapter": 1,
  "headings": [
    { "verse": 1, "order": 0, "type": "hdg", "text": "The Creation" },
    { "verse": 3, "order": 0, "type": "subhdg", "text": "The First Day" }
  ],
  "cross_references": [
    {
      "verse": 1,
      "order": 0,
      "display_ref": "John 1:1–5",
      "target_book": "jhn",
      "target_chapter": 1,
      "target_verse_start": 1,
      "target_verse_end": 5
    }
  ]
}
```
Heading `type` values: `hdg` (main section), `subhdg` (sub-section), `suphdg`/`pshdg` (Psalms Book I–V headers), `acrostic` (Psalm 119 Hebrew letter stanzas), `ihdg` (Song of Solomon speaker labels).

---

### 10. Verse Interlinear (Word-Span Study)
```
GET /api/study/{version}/{book}/{chapter}/{verse}/interlinear
```
Returns Hebrew/Aramaic/Greek interlinear tokens mapped to exact `start_word_idx`..`end_word_idx` spans matching `word_timestamps.word_index` (voice-independent across `souer`, `marcus`, etc.). Lazy-load on long-press of any word.

**Example:**
```
GET /api/study/bsb/jhn/3/16/interlinear
```

**Response:**
```json
{
  "version": "bsb",
  "book": "jhn",
  "chapter": 3,
  "verse": 16,
  "tokens": [
    {
      "order": 4,
      "start_word_idx": 3,
      "end_word_idx": 3,
      "text": "loved",
      "orig_word": "ἠγάπησεν",
      "translit": "ēgapēsen",
      "strongs": "G25",
      "morph_code": "V-AIA-3S",
      "morph_desc": "Verb - Aorist Indicative Active - 3rd Person Singular",
      "lemma": "ἀγαπάω",
      "pronunciation": "ag-ap-ah'-o",
      "short_def": "to love (in a social or moral sense)"
    }
  ]
}
```
Tokens with `start_word_idx: null` represent untranslated original-language particles (such as Hebrew direct object markers or Greek articles). Multi-word English phrases (e.g. `"one and only"` → `10..12`) map cleanly to a single original word.

---

### 11. Strong's Lexicon & Concordance
```
GET /api/study/strongs/{code}?version=bsb&limit=50&offset=0
```
Returns the Public Domain Strong's Hebrew/Greek dictionary entry plus total count and paginated canonical-order occurrences with full `verse_text` and word-index spans.

**Query params:**
- `version` — optional, defaults to `bsb`
- `limit` — optional, `1–100` (default `50`)
- `offset` — optional, `>= 0` (default `0`)

**Example:**
```
GET /api/study/strongs/G25?limit=20&offset=0
GET /api/study/strongs/H7225?limit=20&offset=0
```

**Response:**
```json
{
  "code": "G25",
  "language": "Greek",
  "lemma": "ἀγαπάω",
  "translit": "agapáō",
  "pronunciation": "ag-ap-ah'-o",
  "short_def": "to love (in a social or moral sense)",
  "derivation": "perhaps from ἄγαν (ágan) (much) (or compare G5689)",
  "kjv_usage": "(be-)love(-ed).",
  "version": "bsb",
  "total_occurrences": 143,
  "limit": 20,
  "offset": 0,
  "occurrences": [
    {
      "book": "mat",
      "chapter": 5,
      "verse": 43,
      "verse_ref": "mat.5.43",
      "text": "Love",
      "orig_word": "Ἀγαπήσεις",
      "start_word_idx": 7,
      "end_word_idx": 7,
      "verse_text": "You have heard that it was said, ‘Love your neighbor’ and ‘Hate your enemy.’"
    }
  ]
}
```

---

### 10. Full-Text Scripture Search
```
GET /api/search?q={query}&version={version}&limit={limit}&offset={offset}
```
Fast, translation-aware full-text verse search backed by SQLite FTS5 (`porter unicode61`). Matches all query tokens with exact-phrase matches ranked first, then deterministic canonical Bible order (Genesis → Revelation). Cached with `Cache-Control: public, max-age=3600`.

**Query params:**
- `q` — required, trimmed, 2–120 characters (punctuation and FTS operators like `-`, `:`, `"`, `*`, `AND`, `OR` are safely sanitized; returns `400` if empty, `< 2` chars, `> 120` chars, or punctuation-only)
- `version` — optional, defaults to `bsb` (`bsb`, `web`, `kjv`; returns `404` if unknown)
- `limit` — optional, defaults to `25`, clamped `1..50`
- `offset` — optional, defaults to `0`, `>= 0`

**Example:**
```
GET /api/search?q=living+water&version=bsb&limit=25&offset=0
```

**Response:**
```json
{
  "query": "living water",
  "version": "bsb",
  "total": 23,
  "limit": 25,
  "offset": 0,
  "results": [
    {
      "book": "jer",
      "chapter": 2,
      "verse": 13,
      "verse_ref": "Jeremiah 2:13",
      "text": "“For My people have committed two evils: They have forsaken Me, the fountain of living water, and they have dug their own cisterns—broken cisterns that cannot hold water."
    },
    {
      "book": "jhn",
      "chapter": 4,
      "verse": 10,
      "verse_ref": "John 4:10",
      "text": "Jesus answered, “If you knew the gift of God and who is asking you for a drink, you would have asked Him, and He would have given you living water.”"
    }
  ]
}
```

---

## Versions & Book IDs

| Version | Voice | Book ID example (John) | Notes |
|---------|-------|------------------------|-------|
| `kjv`   | `default` | `john` | KJV book abbreviations |
| `web`   | `marcus`  | `jhn`  | USFM/WEB abbreviations |
| `bsb`   | `marcus`  | `jhn`  | USFM abbreviations; omits 16 traditional verses (e.g. no `jhn.5.4`), so verse lists may have gaps |

> The `voice` query param defaults to `marcus` if omitted. Always pass `voice=default` explicitly for KJV.

---

## Recommended Flutter Usage Pattern

### Playing a full chapter
1. Call `/api/chapters/{version}/{book}/{chapter}/audio?voice={voice}`
2. Store the `verses` array (verse → ms offsets)
3. Play `audio_url` using `just_audio` or similar
4. Track playback position to highlight the current verse using `start_ms`/`end_ms`

### Jumping to a specific verse
1. Call `/api/verses/{version}/{book}/{chapter}/{verse}/audio?voice={voice}`
2. Get `start_ms` from the response
3. Seek the already-loaded chapter audio player to `start_ms`
4. Optionally use `words` array for word-level karaoke highlighting

### Efficient loading
- Fetch chapter metadata once on chapter load — do **not** call the verse endpoint per verse
- Use `HEAD /audio/{version}/{voice}/{book}/{chapter}` to check file availability before initiating playback
- Audio files are cached by Cloudflare for 24 hours (`max-age=86400`)

---

## CORS

All endpoints return:
```
Access-Control-Allow-Origin: *
Access-Control-Allow-Methods: GET, OPTIONS
Access-Control-Expose-Headers: Content-Range, Accept-Ranges, Content-Length
```
Flutter HTTP clients work with no extra headers required.
