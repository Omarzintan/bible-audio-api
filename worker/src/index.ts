import {
  buildFtsMatch,
  buildPhraseNeedle,
  cleanSearchVerseText,
  formatVerseRef,
  parseSearchParams,
} from "./search";

export interface Env {
  DB: D1Database;
  AUDIO_BUCKET: R2Bucket;
  RATE_LIMITER: RateLimit;
  ANALYTICS: AnalyticsEngineDataset;
}

interface RateLimit {
  limit(options: { key: string }): Promise<{ success: boolean }>;
}

const DEFAULT_VOICE = "marcus";

const CORS: HeadersInit = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Range, If-None-Match",
  "Access-Control-Expose-Headers": "Content-Range, Accept-Ranges, Content-Length, ETag",
};

const CACHE_DATA = "public, max-age=86400";
const CACHE_SHORT = "public, max-age=3600";
const CACHE_NONE = "no-store";

// ─── Helpers ─────────────────────────────────────────────────────────────────

function json(data: unknown, status = 200, cacheControl?: string): Response {
  const cc = cacheControl ?? (status === 200 ? CACHE_DATA : CACHE_NONE);
  return new Response(JSON.stringify(data, null, 2), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": cc, ...CORS },
  });
}

function r2Key(version: string, voice: string, book: string, chapter: string): string {
  return `audio/${version}/${voice}/${book}/${book}_${chapter}.m4a`;
}

function audioUrl(origin: string, version: string, voice: string, book: string, chapter: string): string {
  return `${origin}/audio/${version}/${voice}/${book}/${chapter}`;
}

const MAX_CHAPTER_VERSES = 176; // Psalm 119 — the largest chapter

function parseVerseRange(rangeStr: string, maxVerses = 98): number[] | null {
  const m = rangeStr.match(/^(\d+)(?:-(\d+))?$/);
  if (!m) return null;
  const start = parseInt(m[1], 10);
  const end = m[2] !== undefined ? parseInt(m[2], 10) : start;
  if (start < 1 || end < 1 || start > end || end - start + 1 > maxVerses) return null;
  return Array.from({ length: end - start + 1 }, (_, i) => start + i);
}

// ─── Route handlers ───────────────────────────────────────────────────────────

function handleRoot(): Response {
  return json({
    name: "Bible Audio API",
    version: "2.0",
    storage: "Cloudflare R2 + D1",
    endpoints: [
      "GET /api/health",
      "GET /api/catalog",
      "GET /api/verses/:version/:book/:chapter/:verse_range/audio[?voice=]",
      "GET /api/chapters[?version=&voice=]",
      "GET /api/chapters/:version/:book/:chapter/audio[?voice=]",
      "GET /audio/:version/:voice/:book/:chapter",
      "GET /api/text/:version/:book/:chapter",
      "GET /api/text/:version/:book/:chapter/:verse",
      "GET /api/text/:version/:book/:chapter/:start-:end",
      "GET /api/study/:version/:book/:chapter",
      "GET /api/study/:version/:book/:chapter/:verse/interlinear",
      "GET /api/study/strongs/:code[?version=&limit=&offset=]",
      "GET /api/search?q=&version=&limit=&offset=",
      "GET /api/journeys",
      "GET /api/journeys/:id/metadata",
      "GET /api/journeys/:id/day/:day",
    ],
  }, 200, CACHE_SHORT);
}

async function handleHealth(env: Env): Promise<Response> {
  try {
    const result = await env.DB
      .prepare("SELECT COUNT(*) as count FROM verse_timestamps")
      .first<{ count: number }>();
    return json({ status: "ok", verse_count: result?.count ?? 0 }, 200, CACHE_NONE);
  } catch (err) {
    return json({ status: "error", message: String(err) }, 500);
  }
}

interface CatalogVersion {
  id: string;
  short_label: string;
  full_name: string;
  language: string;
  license: string;
  is_default: boolean;
  default_voice: string;
  voices: string[];
}

interface CatalogVoice {
  id: string;
  name: string;
  description: string;
  language: string;
  is_ai: boolean;
  is_default: boolean;
}

interface CatalogPayload {
  versions: CatalogVersion[];
  voices: CatalogVoice[];
}

const DEFAULT_CATALOG: CatalogPayload = {
  versions: [
    {
      id: "bsb",
      short_label: "BSB",
      full_name: "Berean Standard Bible",
      language: "en",
      license: "CC0 / Public Domain",
      is_default: true,
      default_voice: "souer",
      voices: ["souer", "marcus"],
    },
    {
      id: "web",
      short_label: "WEB",
      full_name: "World English Bible",
      language: "en",
      license: "Public Domain",
      is_default: false,
      default_voice: "marcus",
      voices: ["marcus"],
    },
    {
      id: "kjv",
      short_label: "KJV",
      full_name: "King James Version",
      language: "en",
      license: "Public Domain",
      is_default: false,
      default_voice: "marcus",
      voices: ["marcus"],
    },
  ],
  voices: [
    {
      id: "souer",
      name: "Bob Souer",
      description: "Warm, expressive human narration",
      language: "en",
      is_ai: false,
      is_default: false,
    },
    {
      id: "marcus",
      name: "Marcus",
      description: "Warm, classic audiobook narration",
      language: "en",
      is_ai: true,
      is_default: true,
    },
  ],
};

async function computeEtag(body: string): Promise<string> {
  const bytes = new TextEncoder().encode(body);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const hex = Array.from(new Uint8Array(digest).slice(0, 8))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  return `"${hex}"`;
}

function etagMatches(ifNoneMatch: string | null, etag: string | null): boolean {
  if (!ifNoneMatch || !etag) return false;
  const clean = (tag: string) => tag.trim().replace(/^W\//, "");
  const target = clean(etag);
  return ifNoneMatch.split(",").some((part) => {
    const token = clean(part);
    return token === "*" || token === target;
  });
}

async function loadCatalogFromDb(env: Env): Promise<CatalogPayload> {
  try {
    const [versionRows, voiceRows, linkRows] = await Promise.all([
      env.DB
        .prepare(
          `SELECT id, short_label, full_name, language, license, is_default
           FROM versions
           WHERE enabled = 1
           ORDER BY sort_order, id`,
        )
        .all<{
          id: string;
          short_label: string;
          full_name: string;
          language: string;
          license: string;
          is_default: number;
        }>(),
      env.DB
        .prepare(
          `SELECT id, name, description, language, is_ai, is_default
           FROM voices
           WHERE enabled = 1
           ORDER BY sort_order, id`,
        )
        .all<{
          id: string;
          name: string;
          description: string;
          language: string;
          is_ai: number;
          is_default: number;
        }>(),
      env.DB
        .prepare(
          `SELECT vv.version_id, vv.voice_id, vv.is_default
           FROM version_voices vv
           JOIN voices v ON v.id = vv.voice_id
           WHERE vv.enabled = 1 AND v.enabled = 1
           ORDER BY vv.sort_order, vv.voice_id`,
        )
        .all<{ version_id: string; voice_id: string; is_default: number }>(),
    ]);

    if (!versionRows.results.length) {
      return DEFAULT_CATALOG;
    }

    const voicesByVersion = new Map<string, string[]>();
    const defaultVoiceByVersion = new Map<string, string>();
    for (const link of linkRows.results) {
      const list = voicesByVersion.get(link.version_id) ?? [];
      list.push(link.voice_id);
      voicesByVersion.set(link.version_id, list);
      if (link.is_default === 1 && !defaultVoiceByVersion.has(link.version_id)) {
        defaultVoiceByVersion.set(link.version_id, link.voice_id);
      }
    }

    return {
      versions: versionRows.results.map((row) => {
        const voices = voicesByVersion.get(row.id) ?? [DEFAULT_VOICE];
        return {
          id: row.id,
          short_label: row.short_label,
          full_name: row.full_name,
          language: row.language,
          license: row.license,
          is_default: row.is_default === 1,
          default_voice: defaultVoiceByVersion.get(row.id) ?? voices[0] ?? DEFAULT_VOICE,
          voices,
        };
      }),
      voices: voiceRows.results.map((row) => ({
        id: row.id,
        name: row.name,
        description: row.description,
        language: row.language,
        is_ai: row.is_ai === 1,
        is_default: row.is_default === 1,
      })),
    };
  } catch (err) {
    // Gracefully fall back if catalog tables have not been migrated yet
    console.warn("Catalog D1 lookup fell back to defaults:", err);
    return DEFAULT_CATALOG;
  }
}

async function handleCatalog(request: Request, env: Env): Promise<Response> {
  const payload = await loadCatalogFromDb(env);
  const body = JSON.stringify(payload, null, 2);
  const etag = await computeEtag(body);

  if (etagMatches(request.headers.get("If-None-Match"), etag)) {
    return new Response(null, {
      status: 304,
      headers: {
        ETag: etag,
        "Cache-Control": CACHE_SHORT,
        ...CORS,
      },
    });
  }

  return new Response(body, {
    status: 200,
    headers: {
      "Content-Type": "application/json",
      "Cache-Control": CACHE_SHORT,
      ETag: etag,
      ...CORS,
    },
  });
}

async function handleVerseAudio(
  env: Env,
  version: string,
  book: string,
  chapter: string,
  verseRangeStr: string,
  voice: string,
  origin: string,
): Promise<Response> {
  const verseNums = parseVerseRange(verseRangeStr);
  if (!verseNums) {
    return json({ error: `Invalid verse range (max 98): ${verseRangeStr}. Use /api/chapters/:version/:book/:chapter/audio for full chapters.` }, 400);
  }

  const verseRefs = verseNums.map(v => `${book}.${chapter}.${v}`);
  const placeholders = verseRefs.map(() => "?").join(", ");

  const [verseRows, wordRows] = await Promise.all([
    env.DB
      .prepare(
        `SELECT verse_ref, start_ms, end_ms
         FROM verse_timestamps
         WHERE version = ? AND voice = ? AND verse_ref IN (${placeholders})
         ORDER BY start_ms`,
      )
      .bind(version, voice, ...verseRefs)
      .all<{ verse_ref: string; start_ms: number; end_ms: number }>(),
    env.DB
      .prepare(
        `SELECT verse_ref, word, start_ms, end_ms, word_index
         FROM word_timestamps
         WHERE version = ? AND voice = ? AND verse_ref IN (${placeholders})
         ORDER BY start_ms, word_index`,
      )
      .bind(version, voice, ...verseRefs)
      .all<{ verse_ref: string; word: string; start_ms: number; end_ms: number; word_index: number }>(),
  ]);

  if (!verseRows.results.length) {
    return json({ error: `No timestamps found for ${book} ${chapter}:${verseRangeStr}` }, 404);
  }

  const startMs = Math.min(...verseRows.results.map(v => v.start_ms));
  const endMs = Math.max(...verseRows.results.map(v => v.end_ms));

  return json({
    audio_url: audioUrl(origin, version, voice, book, chapter),
    book,
    chapter: parseInt(chapter, 10),
    verse_range: verseRangeStr,
    start_ms: startMs,
    end_ms: endMs,
    verses: verseRows.results,
    words: wordRows.results,
  });
}

async function handleAllChapterDurations(
  env: Env,
  version: string,
  voice: string,
): Promise<Response> {
  const rows = await env.DB
    .prepare(
      `SELECT
         substr(verse_ref, 1, instr(verse_ref, '.') - 1) AS book,
         CAST(substr(verse_ref, instr(verse_ref, '.') + 1,
              instr(substr(verse_ref, instr(verse_ref, '.') + 1), '.') - 1
         ) AS INTEGER) AS chapter,
         ROUND((MAX(end_ms) - MIN(start_ms)) / 1000.0, 2) AS duration_s
       FROM verse_timestamps
       WHERE version = ? AND voice = ?
       GROUP BY book, chapter
       ORDER BY book, chapter`,
    )
    .bind(version, voice)
    .all<{ book: string; chapter: number; duration_s: number }>();
  return json(rows.results);
}

async function handleChapterAudio(
  env: Env,
  version: string,
  book: string,
  chapter: string,
  voice: string,
  origin: string,
): Promise<Response> {
  const [verseRows, wordRows] = await Promise.all([
    env.DB
      .prepare(
        `SELECT verse_ref, start_ms, end_ms
         FROM verse_timestamps
         WHERE version = ? AND voice = ? AND verse_ref LIKE ?
         ORDER BY start_ms`,
      )
      .bind(version, voice, `${book}.${chapter}.%`)
      .all<{ verse_ref: string; start_ms: number; end_ms: number }>(),
    env.DB
      .prepare(
        `SELECT verse_ref, word, start_ms, end_ms, word_index
         FROM word_timestamps
         WHERE version = ? AND voice = ? AND verse_ref LIKE ?
         ORDER BY start_ms, word_index`,
      )
      .bind(version, voice, `${book}.${chapter}.%`)
      .all<{ verse_ref: string; word: string; start_ms: number; end_ms: number; word_index: number }>(),
  ]);

  if (!verseRows.results.length) {
    return json({ error: `No timestamps found for ${book} chapter ${chapter}` }, 404);
  }

  const startMs = Math.min(...verseRows.results.map(v => v.start_ms));
  const endMs = Math.max(...verseRows.results.map(v => v.end_ms));

  return json({
    audio_url: audioUrl(origin, version, voice, book, chapter),
    book,
    chapter: parseInt(chapter, 10),
    verse_count: verseRows.results.length,
    start_ms: startMs,
    end_ms: endMs,
    verses: verseRows.results,
    words: wordRows.results,
  });
}

async function handleAudioProxy(
  request: Request,
  env: Env,
  version: string,
  voice: string,
  book: string,
  chapter: string,
): Promise<Response> {
  const key = r2Key(version, voice, book, chapter);
  const rangeHeader = request.headers.get("Range");

  type R2RangeOption =
    | { offset: number; length?: number }
    | { offset?: number; length: number }
    | { suffix: number };

  let rangeOpt: R2RangeOption | undefined;
  if (rangeHeader) {
    const m = rangeHeader.match(/^bytes=(\d*)-(\d*)$/);
    if (m) {
      const start = m[1] ? parseInt(m[1], 10) : undefined;
      const end = m[2] ? parseInt(m[2], 10) : undefined;
      if (start !== undefined && end !== undefined) {
        rangeOpt = { offset: start, length: end - start + 1 };
      } else if (start !== undefined) {
        rangeOpt = { offset: start };
      } else if (end !== undefined) {
        rangeOpt = { suffix: end };
      }
    }
  }

  const object = await env.AUDIO_BUCKET.get(key, rangeOpt ? { range: rangeOpt } : undefined);
  if (!object) {
    return new Response("Audio not found", { status: 404, headers: { ...CORS, "Cache-Control": CACHE_NONE } });
  }

  const headers = new Headers({
    "Content-Type": "audio/mp4",
    "Accept-Ranges": "bytes",
    "Cache-Control": CACHE_DATA,
    ...CORS,
  });

  if (rangeOpt && object.range) {
    const r = object.range as { offset?: number; length?: number; suffix?: number };
    const offset = r.offset ?? (object.size - (r.suffix ?? 0));
    const length = r.length ?? (object.size - offset);
    headers.set("Content-Range", `bytes ${offset}-${offset + length - 1}/${object.size}`);
    headers.set("Content-Length", String(length));
    return new Response(object.body, { status: 206, headers });
  }

  headers.set("Content-Length", String(object.size));
  return new Response(object.body, { status: 200, headers });
}

async function handleAudioHead(
  env: Env,
  version: string,
  voice: string,
  book: string,
  chapter: string,
): Promise<Response> {
  const key = r2Key(version, voice, book, chapter);
  const object = await env.AUDIO_BUCKET.head(key);
  if (!object) {
    return new Response(null, { status: 404, headers: { ...CORS, "Cache-Control": CACHE_NONE } });
  }
  return new Response(null, {
    status: 200,
    headers: {
      "Content-Type": "audio/mp4",
      "Accept-Ranges": "bytes",
      "Content-Length": String(object.size),
      "Cache-Control": CACHE_DATA,
      ...CORS,
    },
  });
}

// ─── Text handlers ───────────────────────────────────────────────────────────

interface VerseRow { verse_num: number; text: string }
interface SegmentRow { verse_num: number; segment_order: number; text: string; attributes: string | null }
interface FootnoteRow { verse_num: number; footnote_id: string; marker: string; content: string }

function buildSegment(seg: SegmentRow): Record<string, unknown> {
  let attrs: Record<string, unknown> | null = null;
  if (seg.attributes) {
    try {
      attrs = JSON.parse(seg.attributes) as Record<string, unknown>;
    } catch {
      // malformed attributes — serve the segment without them
    }
  }
  return {
    order: seg.segment_order,
    text: seg.text,
    ...(attrs ?? {}),
  };
}

function assembleVerses(
  verseRows: VerseRow[],
  segmentRows: SegmentRow[],
  footnoteRows: FootnoteRow[],
): Record<string, unknown>[] {
  const segsByVerse = new Map<number, ReturnType<typeof buildSegment>[]>();
  for (const seg of segmentRows) {
    if (!segsByVerse.has(seg.verse_num)) segsByVerse.set(seg.verse_num, []);
    segsByVerse.get(seg.verse_num)!.push(buildSegment(seg));
  }
  const fnsByVerse = new Map<number, Record<string, unknown>[]>();
  for (const fn of footnoteRows) {
    if (!fnsByVerse.has(fn.verse_num)) fnsByVerse.set(fn.verse_num, []);
    fnsByVerse.get(fn.verse_num)!.push({ id: fn.footnote_id, marker: fn.marker, content: fn.content });
  }
  return verseRows.map(v => ({
    verse: v.verse_num,
    text: v.text,
    segments: segsByVerse.get(v.verse_num) ?? [],
    ...(fnsByVerse.has(v.verse_num) ? { footnotes: fnsByVerse.get(v.verse_num) } : {}),
  }));
}

async function queryText(
  env: Env,
  version: string,
  book: string,
  chapterNum: number,
  verseFilter: string,
  bindings: unknown[],
): Promise<{ verseRows: VerseRow[]; segmentRows: SegmentRow[]; footnoteRows: FootnoteRow[] }> {
  const [verseRes, segRes, fnRes] = await Promise.all([
    env.DB.prepare(
      `SELECT verse_num, text FROM verses
       WHERE version = ? AND book_id = ? AND chapter_num = ?${verseFilter}
       ORDER BY verse_num`,
    ).bind(version, book, chapterNum, ...bindings)
     .all<VerseRow>(),
    env.DB.prepare(
      `SELECT verse_num, segment_order, text, attributes FROM verse_segments
       WHERE version = ? AND book_id = ? AND chapter_num = ?${verseFilter}
       ORDER BY verse_num, segment_order`,
    ).bind(version, book, chapterNum, ...bindings)
     .all<SegmentRow>(),
    env.DB.prepare(
      `SELECT verse_num, footnote_id, marker, content FROM verse_footnotes
       WHERE version = ? AND book_id = ? AND chapter_num = ?${verseFilter}
       ORDER BY verse_num, footnote_id`,
    ).bind(version, book, chapterNum, ...bindings)
     .all<FootnoteRow>(),
  ]);
  return {
    verseRows: verseRes.results,
    segmentRows: segRes.results,
    footnoteRows: fnRes.results,
  };
}

async function handleTextChapter(
  env: Env,
  version: string,
  book: string,
  chapter: string,
): Promise<Response> {
  const chapterNum = parseInt(chapter, 10);
  const { verseRows, segmentRows, footnoteRows } = await queryText(env, version, book, chapterNum, "", []);
  if (!verseRows.length) {
    return json({ error: `No text found for ${book} chapter ${chapter}` }, 404);
  }
  return json({
    version, book, chapter: chapterNum,
    verse_count: verseRows.length,
    verses: assembleVerses(verseRows, segmentRows, footnoteRows),
  });
}

async function handleTextVerse(
  env: Env,
  version: string,
  book: string,
  chapter: string,
  verseStr: string,
): Promise<Response> {
  const chapterNum = parseInt(chapter, 10);
  const verseNum = parseInt(verseStr, 10);
  if (isNaN(verseNum)) return json({ error: `Invalid verse: ${verseStr}` }, 400);
  const { verseRows, segmentRows, footnoteRows } = await queryText(
    env, version, book, chapterNum, " AND verse_num = ?", [verseNum],
  );
  if (!verseRows.length) {
    return json({ error: `No text found for ${book} ${chapter}:${verseStr}` }, 404);
  }
  const assembled = assembleVerses(verseRows, segmentRows, footnoteRows)[0];
  return json({ version, book, chapter: chapterNum, ...assembled });
}

async function handleTextVerseRange(
  env: Env,
  version: string,
  book: string,
  chapter: string,
  rangeStr: string,
): Promise<Response> {
  const chapterNum = parseInt(chapter, 10);
  const verseNums = parseVerseRange(rangeStr, MAX_CHAPTER_VERSES);
  if (!verseNums) {
    return json({ error: `Invalid verse range: ${rangeStr}` }, 400);
  }
  const start = verseNums[0];
  const end = verseNums[verseNums.length - 1];
  const { verseRows, segmentRows, footnoteRows } = await queryText(
    env, version, book, chapterNum, " AND verse_num BETWEEN ? AND ?", [start, end],
  );
  if (!verseRows.length) {
    return json({ error: `No text found for ${book} ${chapter}:${rangeStr}` }, 404);
  }
  return json({
    version, book, chapter: chapterNum,
    verse_range: rangeStr,
    verse_count: verseRows.length,
    verses: assembleVerses(verseRows, segmentRows, footnoteRows),
  });
}

// ─── Journey handlers ───────────────────────────────────────────────────────────

async function handleListJourneys(env: Env): Promise<Response> {
  const rows = await env.DB
    .prepare("SELECT id, title, description, icon FROM journeys ORDER BY rowid")
    .all<{ id: string; title: string; description: string; icon: string }>();
  return json(rows.results, 200, CACHE_SHORT);
}

async function handleJourneyMetadata(env: Env, journeyId: string): Promise<Response> {
  const row = await env.DB
    .prepare(
      `SELECT id, title, description, icon,
              total_days, total_chapters, total_listening_time
       FROM journeys WHERE id = ?`,
    )
    .bind(journeyId)
    .first<{ id: string; title: string; description: string; icon: string; total_days: number; total_chapters: number; total_listening_time: string }>();
  if (!row) return json({ error: `Journey '${journeyId}' not found` }, 404);
  return json(row, 200, CACHE_SHORT);
}

async function handleJourneyDay(env: Env, journeyId: string, day: number): Promise<Response> {
  const rows = await env.DB
    .prepare(
      `SELECT j.total_days, jd.session, jd.book, jd.chapter, jd.duration_s
       FROM journeys j
       LEFT JOIN journey_days jd ON jd.journey_id = j.id AND jd.day = ?
       WHERE j.id = ?
       ORDER BY jd.session, jd.sort_order`,
    )
    .bind(day, journeyId)
    .all<{ total_days: number; session: string | null; book: string | null; chapter: number | null; duration_s: number | null }>();

  if (!rows.results.length) return json({ error: `Journey '${journeyId}' not found` }, 404);

  const { total_days } = rows.results[0];
  const chapters = rows.results.filter(r => r.session !== null) as { total_days: number; session: string; book: string; chapter: number; duration_s: number }[];

  if (!chapters.length) {
    return json({ error: `Day ${day} out of range (1\u2013${total_days})` }, 404);
  }

  const dayChapters = chapters.filter(r => r.session === "day").map(r => ({ book: r.book, chapter: r.chapter, duration_s: r.duration_s }));
  const nightChapters = chapters.filter(r => r.session === "night").map(r => ({ book: r.book, chapter: r.chapter, duration_s: r.duration_s }));

  const sessionObj = (chs: typeof dayChapters) => {
    const total = Math.round(chs.reduce((s, c) => s + c.duration_s, 0) * 100) / 100;
    const m = Math.floor(total / 60), sec = Math.floor(total % 60);
    return { chapters: chs, total_duration: total, formatted_time: `${m}m ${sec}s` };
  };

  return json({ day, day_session: sessionObj(dayChapters), night_session: sessionObj(nightChapters) }, 200, CACHE_SHORT);
}

// ─── Study endpoints (headings, cross-references, interlinear, Strong's) ──────

async function handleStudyChapter(
  env: Env,
  version: string,
  book: string,
  chapter: string,
): Promise<Response> {
  const ver = version.toLowerCase();
  const bk = book.toLowerCase();
  const ch = parseInt(chapter, 10);

  const [headingsRes, xrefsRes] = await Promise.all([
    env.DB
      .prepare(
        `SELECT verse_num, heading_order, heading_type, text
         FROM study_headings
         WHERE version = ? AND book_id = ? AND chapter_num = ?
         ORDER BY verse_num, heading_order`,
      )
      .bind(ver, bk, ch)
      .all<{ verse_num: number; heading_order: number; heading_type: string; text: string }>(),
    env.DB
      .prepare(
        `SELECT verse_num, ref_order, display_ref, target_book_id,
                target_chapter, target_verse_start, target_verse_end
         FROM study_cross_references
         WHERE version = ? AND book_id = ? AND chapter_num = ?
         ORDER BY verse_num, ref_order`,
      )
      .bind(ver, bk, ch)
      .all<{
        verse_num: number;
        ref_order: number;
        display_ref: string;
        target_book_id: string;
        target_chapter: number;
        target_verse_start: number | null;
        target_verse_end: number | null;
      }>(),
  ]);

  return json({
    version: ver,
    book: bk,
    chapter: ch,
    headings: headingsRes.results.map((r) => ({
      verse: r.verse_num,
      order: r.heading_order,
      type: r.heading_type,
      text: r.text,
    })),
    cross_references: xrefsRes.results.map((r) => ({
      verse: r.verse_num,
      order: r.ref_order,
      display_ref: r.display_ref,
      target_book: r.target_book_id,
      target_chapter: r.target_chapter,
      target_verse_start: r.target_verse_start,
      target_verse_end: r.target_verse_end,
    })),
  });
}

async function handleStudyVerseInterlinear(
  env: Env,
  version: string,
  book: string,
  chapter: string,
  verse: string,
): Promise<Response> {
  const ver = version.toLowerCase();
  const bk = book.toLowerCase();
  const ch = parseInt(chapter, 10);
  const v = parseInt(verse, 10);

  const res = await env.DB
    .prepare(
      `SELECT t.token_order, t.start_word_idx, t.end_word_idx,
              t.bsb_text, t.orig_word, t.translit, t.strongs_code,
              m.code AS morph_code, m.description AS morph_desc,
              l.lemma, l.pronunciation, l.short_def
       FROM study_interlinear_tokens t
       LEFT JOIN study_morph_codes m ON m.id = t.morph_id
       LEFT JOIN study_strongs_lexicon l ON l.code = t.strongs_code
       WHERE t.version = ? AND t.book_id = ? AND t.chapter_num = ? AND t.verse_num = ?
       ORDER BY t.token_order`,
    )
    .bind(ver, bk, ch, v)
    .all<{
      token_order: number;
      start_word_idx: number | null;
      end_word_idx: number | null;
      bsb_text: string;
      orig_word: string;
      translit: string;
      strongs_code: string | null;
      morph_code: string | null;
      morph_desc: string | null;
      lemma: string | null;
      pronunciation: string | null;
      short_def: string | null;
    }>();

  if (!res.results.length) {
    return json({ error: `No interlinear study data for ${ver} ${bk} ${ch}:${v}` }, 404);
  }

  return json({
    version: ver,
    book: bk,
    chapter: ch,
    verse: v,
    tokens: res.results.map((r) => ({
      order: r.token_order,
      start_word_idx: r.start_word_idx,
      end_word_idx: r.end_word_idx,
      text: r.bsb_text,
      orig_word: r.orig_word,
      translit: r.translit,
      strongs: r.strongs_code,
      morph_code: r.morph_code,
      morph_desc: r.morph_desc,
      lemma: r.lemma,
      pronunciation: r.pronunciation,
      short_def: r.short_def,
    })),
  });
}

async function handleStudyStrongs(
  env: Env,
  rawCode: string,
  version: string,
  limitParam: string | null,
  offsetParam: string | null,
): Promise<Response> {
  const m = rawCode.trim().match(/^([HG])0*(\d+)$/i);
  if (!m) {
    return json({ error: `Invalid Strong's code '${rawCode}' (expected e.g. H7225 or G25)` }, 400);
  }
  const code = `${m[1].toUpperCase()}${parseInt(m[2], 10)}`;
  const ver = version.toLowerCase();
  const limit = Math.min(100, Math.max(1, parseInt(limitParam ?? "50", 10) || 50));
  const offset = Math.max(0, parseInt(offsetParam ?? "0", 10) || 0);

  const [lexRow, countRow, occRes] = await Promise.all([
    env.DB
      .prepare(
        `SELECT code, language, lemma, translit, pronunciation, short_def, derivation, kjv_usage
         FROM study_strongs_lexicon
         WHERE code = ?`,
      )
      .bind(code)
      .first<{
        code: string;
        language: string;
        lemma: string;
        translit: string;
        pronunciation: string;
        short_def: string;
        derivation: string;
        kjv_usage: string;
      }>(),
    env.DB
      .prepare(
        `SELECT COUNT(*) AS total
         FROM study_interlinear_tokens
         WHERE version = ? AND strongs_code = ?`,
      )
      .bind(ver, code)
      .first<{ total: number }>(),
    env.DB
      .prepare(
        `SELECT t.book_id, t.chapter_num, t.verse_num, t.bsb_text, t.orig_word,
                t.start_word_idx, t.end_word_idx, v.text AS verse_text
         FROM study_interlinear_tokens t
         LEFT JOIN books b ON b.version = t.version AND b.book_id = t.book_id
         LEFT JOIN verses v ON v.version = t.version
                           AND v.book_id = t.book_id
                           AND v.chapter_num = t.chapter_num
                           AND v.verse_num = t.verse_num
         WHERE t.version = ? AND t.strongs_code = ?
         ORDER BY b.num, t.chapter_num, t.verse_num, t.token_order
         LIMIT ? OFFSET ?`,
      )
      .bind(ver, code, limit, offset)
      .all<{
        book_id: string;
        chapter_num: number;
        verse_num: number;
        bsb_text: string;
        orig_word: string;
        start_word_idx: number | null;
        end_word_idx: number | null;
        verse_text: string | null;
      }>(),
  ]);

  if (!lexRow) {
    return json({ error: `Strong's entry '${code}' not found` }, 404);
  }

  return json({
    ...lexRow,
    version: ver,
    total_occurrences: countRow?.total ?? 0,
    limit,
    offset,
    occurrences: occRes.results.map((r) => ({
      book: r.book_id,
      chapter: r.chapter_num,
      verse: r.verse_num,
      verse_ref: `${r.book_id}.${r.chapter_num}.${r.verse_num}`,
      text: r.bsb_text,
      orig_word: r.orig_word,
      start_word_idx: r.start_word_idx,
      end_word_idx: r.end_word_idx,
      verse_text: r.verse_text,
    })),
  });
}

// ─── Full-text Scripture search (FTS5) ───────────────────────────────────────

async function isValidVersion(env: Env, version: string): Promise<boolean> {
  try {
    const row = await env.DB
      .prepare("SELECT id FROM versions WHERE id = ? AND enabled = 1")
      .bind(version)
      .first<{ id: string }>();
    if (row) return true;
    const anyVersion = await env.DB
      .prepare("SELECT id FROM versions LIMIT 1")
      .first<{ id: string }>();
    if (anyVersion) return false;
  } catch {
    // Fall back to DEFAULT_CATALOG if versions table isn't initialized yet
  }
  return DEFAULT_CATALOG.versions.some((v) => v.id === version);
}

async function handleSearch(env: Env, url: URL): Promise<Response> {
  const parsed = parseSearchParams(url.searchParams);
  if (!parsed.ok) {
    return json({ error: parsed.error }, parsed.status);
  }
  const { query, version, tokens, limit, offset } = parsed.value;

  if (!(await isValidVersion(env, version))) {
    return json({ error: `Unknown translation version '${version}'` }, 404);
  }

  const ftsMatch = buildFtsMatch(version, tokens);
  const phraseNeedle = buildPhraseNeedle(query);
  const usePhraseBoost = tokens.length > 1 && phraseNeedle.includes(" ");

  const [countRow, rowsRes] = await Promise.all([
    env.DB
      .prepare("SELECT COUNT(*) AS total FROM verses_fts WHERE verses_fts MATCH ? AND version = ?")
      .bind(ftsMatch, version)
      .first<{ total: number }>(),
    usePhraseBoost
      ? env.DB
          .prepare(
            `SELECT book_id, book_title, chapter_num, verse_num, text
             FROM verses_fts
             WHERE verses_fts MATCH ? AND version = ?
             ORDER BY
               CASE WHEN INSTR(LOWER(REPLACE(text, '’', '''')), ?) > 0 THEN 0 ELSE 1 END,
               book_num, chapter_num, verse_num
             LIMIT ? OFFSET ?`,
          )
          .bind(ftsMatch, version, phraseNeedle, limit, offset)
          .all<{
            book_id: string;
            book_title: string;
            chapter_num: number;
            verse_num: number;
            text: string;
          }>()
      : env.DB
          .prepare(
            `SELECT book_id, book_title, chapter_num, verse_num, text
             FROM verses_fts
             WHERE verses_fts MATCH ? AND version = ?
             ORDER BY book_num, chapter_num, verse_num
             LIMIT ? OFFSET ?`,
          )
          .bind(ftsMatch, version, limit, offset)
          .all<{
            book_id: string;
            book_title: string;
            chapter_num: number;
            verse_num: number;
            text: string;
          }>(),
  ]);

  return json(
    {
      query,
      version,
      total: countRow?.total ?? 0,
      limit,
      offset,
      results: rowsRes.results.map((r) => ({
        book: r.book_id,
        chapter: r.chapter_num,
        verse: r.verse_num,
        verse_ref: formatVerseRef(r.book_id, r.book_title, r.chapter_num, r.verse_num),
        text: cleanSearchVerseText(r.text),
      })),
    },
    200,
    CACHE_SHORT,
  );
}

// ─── Analytics helpers ────────────────────────────────────────────────────────

function routeLabel(path: string): string {
  if (path === "/") return "root";
  if (path === "/api/health") return "api/health";
  if (path === "/api/search") return "api/search";
  if (path === "/api/chapters") return "api/chapters";
  if (path === "/api/journeys") return "api/journeys";
  if (/^\/api\/journeys\/[^/]+\/metadata$/.test(path)) return "api/journeys/metadata";
  if (/^\/api\/journeys\/[^/]+\/day\/\d+$/.test(path)) return "api/journeys/day";
  if (/^\/api\/verses\/[^/]+\/[^/]+\/\d+\/[^/]+\/audio$/.test(path)) return "api/verses/audio";
  if (/^\/api\/chapters\/[^/]+\/[^/]+\/\d+\/audio$/.test(path)) return "api/chapters/audio";
  if (/^\/audio\/[^/]+\/[^/]+\/[^/]+\/\d+$/.test(path)) return "audio/proxy";
  if (/^\/api\/text\/[^/]+\/[^/]+\/\d+\/\d+-\d+$/.test(path)) return "api/text/range";
  if (/^\/api\/text\/[^/]+\/[^/]+\/\d+\/\d+$/.test(path)) return "api/text/verse";
  if (/^\/api\/text\/[^/]+\/[^/]+\/\d+$/.test(path)) return "api/text/chapter";
  if (/^\/api\/study\/strongs\/[^/]+$/.test(path)) return "api/study/strongs";
  if (/^\/api\/study\/[^/]+\/[^/]+\/\d+\/\d+\/interlinear$/.test(path)) return "api/study/interlinear";
  if (/^\/api\/study\/[^/]+\/[^/]+\/\d+$/.test(path)) return "api/study/chapter";
  return "other";
}

function parseDims(path: string): { version: string; book: string } {
  const seg = path.split("/").filter(Boolean);
  // /audio/:version/:voice/:book/:chapter
  if (seg[0] === "audio" && seg.length === 5) return { version: seg[1], book: seg[3] };
  // /api/{verses,chapters,text,study}/:version/:book/...
  if (seg[0] === "api" && ["verses", "chapters", "text", "study"].includes(seg[1] ?? "") && seg[2] !== "strongs" && seg.length >= 4)
    return { version: seg[2], book: seg[3] };
  return { version: "-", book: "-" };
}

// ─── Main fetch handler ───────────────────────────────────────────────────────

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const start = Date.now();
    let response: Response;
    try {
      response = await handleRequest(request, env, ctx);
    } catch (err) {
      console.error("Unhandled error:", err);
      response = json({ error: "Internal server error" }, 500);
    }
    try {
      const path = new URL(request.url).pathname;
      const route = routeLabel(path);
      const dims = parseDims(path);
      env.ANALYTICS.writeDataPoint({
        blobs: [request.method, route, dims.version, dims.book],
        doubles: [response.status, Date.now() - start],
        indexes: [route],
      });
    } catch {
      // analytics must never break request handling
    }
    return response;
  },
};

async function handleRequest(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: { ...CORS, "Access-Control-Max-Age": "86400" } });
  }

  // Rate limit: 100 requests per minute per IP
  const ip = request.headers.get("CF-Connecting-IP") ?? "unknown";
  const { success } = await env.RATE_LIMITER.limit({ key: ip });
  if (!success) {
    return new Response(JSON.stringify({ error: "Too many requests. Please slow down." }), {
      status: 429,
      headers: { "Content-Type": "application/json", "Cache-Control": CACHE_NONE, "Retry-After": "60", ...CORS },
    });
  }

  const url = new URL(request.url);
  const path = url.pathname;

  if (request.method === "HEAD") {
    const m = path.match(/^\/audio\/([^/]+)\/([^/]+)\/([^/]+)\/(\d+)$/);
    if (m) return handleAudioHead(env, m[1], m[2], m[3], m[4]);
    return new Response(null, { status: 405, headers: { ...CORS, "Cache-Control": CACHE_NONE } });
  }

  if (request.method !== "GET") {
    return json({ error: "Method not allowed" }, 405);
  }

  const useCache = path === "/" || (path.startsWith("/api/") && path !== "/api/health");
  const cache = caches.default;
  let cacheKey: Request | null = null;
  if (useCache) {
    const sorted = new URLSearchParams([...url.searchParams].sort((a, b) => a[0].localeCompare(b[0])));
    const qs = sorted.toString();
    cacheKey = new Request(`${url.origin}${path}${qs ? `?${qs}` : ""}`, { method: "GET" });
  }

  if (cacheKey) {
    let cached: Response | undefined;
    try {
      cached = await cache.match(cacheKey);
    } catch (err) {
      console.error("Cache lookup error:", err);
    }
    if (cached) {
      const cachedEtag = cached.headers.get("ETag");
      if (etagMatches(request.headers.get("If-None-Match"), cachedEtag)) {
        return new Response(null, {
          status: 304,
          headers: {
            ETag: cachedEtag!,
            "Cache-Control": cached.headers.get("Cache-Control") ?? CACHE_SHORT,
            "X-Cache": "HIT",
            ...CORS,
          },
        });
      }
      const headers = new Headers(cached.headers);
      headers.set("X-Cache", "HIT");
      return new Response(cached.body, { status: cached.status, statusText: cached.statusText, headers });
    }
  }

  const response = await routeGet(request, env, url, path);

  if (cacheKey && response.status === 200 && response.headers.get("Cache-Control")?.includes("public")) {
    ctx.waitUntil(cache.put(cacheKey, response.clone()).catch(() => {}));
    response.headers.set("X-Cache", "MISS");
  }

  return response;
}

async function routeGet(request: Request, env: Env, url: URL, path: string): Promise<Response> {

  if (path === "/") return handleRoot();
  if (path === "/robots.txt") {
    const body = [
      "# Disallow crawling audio files across all bots",
      "User-agent: *",
      "Disallow: /audio/",
      "",
      "# Disallow AI model training crawlers across the entire API",
      "User-agent: GPTBot",
      "Disallow: /",
      "",
      "User-agent: ClaudeBot",
      "Disallow: /",
      "",
      "User-agent: CCBot",
      "Disallow: /",
      "",
      "User-agent: Bytespider",
      "Disallow: /",
      "",
      "User-agent: Google-Extended",
      "Disallow: /",
      "",
      "User-agent: Applebot-Extended",
      "Disallow: /",
      "",
      "User-agent: Meta-ExternalAgent",
      "Disallow: /",
      "",
      "User-agent: Amazonbot",
      "Disallow: /",
      "",
    ].join("\n");
    return new Response(body, {
      headers: {
        "Content-Type": "text/plain; charset=utf-8",
        "Cache-Control": "public, max-age=86400",
      },
    });
  }
  if (path === "/api/health") return handleHealth(env);
  if (path === "/api/catalog") return handleCatalog(request, env);
  if (path === "/api/search") return handleSearch(env, url);

  // GET /api/journeys
  if (path === "/api/journeys") return handleListJourneys(env);

  // GET /api/journeys/:id/metadata
  const journeyMetaMatch = path.match(/^\/api\/journeys\/([^/]+)\/metadata$/);
  if (journeyMetaMatch) return handleJourneyMetadata(env, journeyMetaMatch[1]);

  // GET /api/journeys/:id/day/:day
  const journeyDayMatch = path.match(/^\/api\/journeys\/([^/]+)\/day\/(\d+)$/);
  if (journeyDayMatch) return handleJourneyDay(env, journeyDayMatch[1], parseInt(journeyDayMatch[2], 10));

  // GET /api/verses/:version/:book/:chapter/:verse_range/audio
  const verseMatch = path.match(/^\/api\/verses\/([^/]+)\/([^/]+)\/(\d+)\/([^/]+)\/audio$/);
  if (verseMatch) {
    const [, version, book, chapter, verseRange] = verseMatch;
    const voice = url.searchParams.get("voice") ?? DEFAULT_VOICE;
    return handleVerseAudio(env, version, book, chapter, verseRange, voice, url.origin);
  }

  // GET /api/chapters?version=&voice=  (all chapter durations)
  if (path === "/api/chapters") {
    const version = url.searchParams.get("version") ?? "kjv";
    const voice = url.searchParams.get("voice") ?? DEFAULT_VOICE;
    return handleAllChapterDurations(env, version, voice);
  }

  // GET /api/chapters/:version/:book/:chapter/audio
  const chapterMatch = path.match(/^\/api\/chapters\/([^/]+)\/([^/]+)\/(\d+)\/audio$/);
  if (chapterMatch) {
    const [, version, book, chapter] = chapterMatch;
    const voice = url.searchParams.get("voice") ?? DEFAULT_VOICE;
    return handleChapterAudio(env, version, book, chapter, voice, url.origin);
  }

  // GET /audio/:version/:voice/:book/:chapter  (R2 proxy)
  const audioMatch = path.match(/^\/audio\/([^/]+)\/([^/]+)\/([^/]+)\/(\d+)$/);
  if (audioMatch) {
    const [, version, voice, book, chapter] = audioMatch;
    return handleAudioProxy(request, env, version, voice, book, chapter);
  }

  // GET /api/text/:version/:book/:chapter/:start-:end  (verse range — must come before single verse)
  const textRangeMatch = path.match(/^\/api\/text\/([^/]+)\/([^/]+)\/(\d+)\/(\d+-\d+)$/);
  if (textRangeMatch) {
    const [, version, book, chapter, range] = textRangeMatch;
    return handleTextVerseRange(env, version, book, chapter, range);
  }

  // GET /api/text/:version/:book/:chapter/:verse
  const textVerseMatch = path.match(/^\/api\/text\/([^/]+)\/([^/]+)\/(\d+)\/(\d+)$/);
  if (textVerseMatch) {
    const [, version, book, chapter, verse] = textVerseMatch;
    return handleTextVerse(env, version, book, chapter, verse);
  }

  // GET /api/text/:version/:book/:chapter
  const textChapterMatch = path.match(/^\/api\/text\/([^/]+)\/([^/]+)\/(\d+)$/);
  if (textChapterMatch) {
    const [, version, book, chapter] = textChapterMatch;
    return handleTextChapter(env, version, book, chapter);
  }

  // GET /api/study/strongs/:code[?version=&limit=&offset=]
  const studyStrongsMatch = path.match(/^\/api\/study\/strongs\/([^/]+)$/);
  if (studyStrongsMatch) {
    const version = url.searchParams.get("version") ?? "bsb";
    return handleStudyStrongs(
      env,
      studyStrongsMatch[1],
      version,
      url.searchParams.get("limit"),
      url.searchParams.get("offset"),
    );
  }

  // GET /api/study/:version/:book/:chapter/:verse/interlinear
  const studyInterlinearMatch = path.match(/^\/api\/study\/([^/]+)\/([^/]+)\/(\d+)\/(\d+)\/interlinear$/);
  if (studyInterlinearMatch) {
    const [, version, book, chapter, verse] = studyInterlinearMatch;
    return handleStudyVerseInterlinear(env, version, book, chapter, verse);
  }

  // GET /api/study/:version/:book/:chapter
  const studyChapterMatch = path.match(/^\/api\/study\/([^/]+)\/([^/]+)\/(\d+)$/);
  if (studyChapterMatch) {
    const [, version, book, chapter] = studyChapterMatch;
    return handleStudyChapter(env, version, book, chapter);
  }

  return json({ error: "Not found" }, 404);
}
