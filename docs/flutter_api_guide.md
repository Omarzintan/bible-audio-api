# Bible Audio API — Flutter Integration Guide

**Base URL:** `https://bible-audio-worker.bible-audio-api.workers.dev`

---

## Available Endpoints

### 1. Chapter Audio Metadata
```
GET /api/chapters/{version}/{book}/{chapter}/audio?voice={voice}
```
Returns all verse timestamps for a chapter, plus the audio file URL.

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
  "verses": [
    { "verse_ref": "john.3.1", "start_ms": 0, "end_ms": 4200 },
    { "verse_ref": "john.3.2", "start_ms": 4200, "end_ms": 9100 }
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

### 4. Health Check
```
GET /api/health
```
```json
{ "status": "ok", "verse_count": 62205 }
```

---

## Versions & Book IDs

| Version | Voice | Book ID example (John) | Notes |
|---------|-------|------------------------|-------|
| `kjv`   | `default` | `john` | KJV book abbreviations |
| `web`   | `marcus`  | `jhn`  | USFM/WEB abbreviations |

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
