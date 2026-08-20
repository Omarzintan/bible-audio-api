export interface Env {
  DB: D1Database;
  AUDIO_BUCKET: R2Bucket;
}

const DEFAULT_VOICE = "marcus";

const CORS: HeadersInit = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Range",
  "Access-Control-Expose-Headers": "Content-Range, Accept-Ranges, Content-Length",
};

// ─── Helpers ─────────────────────────────────────────────────────────────────

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data, null, 2), {
    status,
    headers: { "Content-Type": "application/json", ...CORS },
  });
}

function r2Key(version: string, voice: string, book: string, chapter: string): string {
  return `audio/${version}/${voice}/${book}/${book}_${chapter}.m4a`;
}

function audioUrl(origin: string, version: string, voice: string, book: string, chapter: string): string {
  return `${origin}/audio/${version}/${voice}/${book}/${chapter}`;
}

function parseVerseRange(rangeStr: string): number[] | null {
  const parts = rangeStr.split("-").map(Number);
  if (parts.some(isNaN)) return null;
  if (parts.length === 1) return [parts[0]];
  if (parts.length === 2 && parts[0] <= parts[1]) {
    return Array.from({ length: parts[1] - parts[0] + 1 }, (_, i) => parts[0] + i);
  }
  return null;
}

// ─── Route handlers ───────────────────────────────────────────────────────────

function handleRoot(): Response {
  return json({
    name: "Bible Audio API",
    version: "2.0",
    storage: "Cloudflare R2 + D1",
    endpoints: [
      "GET /api/health",
      "GET /api/verses/:version/:book/:chapter/:verse_range/audio[?voice=]",
      "GET /api/chapters/:version/:book/:chapter/audio[?voice=]",
      "GET /audio/:version/:voice/:book/:chapter",
    ],
  });
}

async function handleHealth(env: Env): Promise<Response> {
  try {
    const result = await env.DB
      .prepare("SELECT COUNT(*) as count FROM verse_timestamps")
      .first<{ count: number }>();
    return json({ status: "ok", verse_count: result?.count ?? 0 });
  } catch (err) {
    return json({ status: "error", message: String(err) }, 500);
  }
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
    return json({ error: `Invalid verse range: ${verseRangeStr}` }, 400);
  }
  if (verseNums.length > 98) {
    return json({ error: "Verse range too large (max 98). Use /api/chapters/:version/:book/:chapter/audio for full chapters." }, 400);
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
    chapter: parseInt(chapter),
    verse_range: verseRangeStr,
    start_ms: startMs,
    end_ms: endMs,
    verses: verseRows.results,
    words: wordRows.results,
  });
}

async function handleChapterAudio(
  env: Env,
  version: string,
  book: string,
  chapter: string,
  voice: string,
  origin: string,
): Promise<Response> {
  const verseRows = await env.DB
    .prepare(
      `SELECT verse_ref, start_ms, end_ms
       FROM verse_timestamps
       WHERE version = ? AND voice = ? AND verse_ref LIKE ?
       ORDER BY start_ms`,
    )
    .bind(version, voice, `${book}.${chapter}.%`)
    .all<{ verse_ref: string; start_ms: number; end_ms: number }>();

  if (!verseRows.results.length) {
    return json({ error: `No timestamps found for ${book} chapter ${chapter}` }, 404);
  }

  return json({
    audio_url: audioUrl(origin, version, voice, book, chapter),
    book,
    chapter: parseInt(chapter),
    verse_count: verseRows.results.length,
    verses: verseRows.results,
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
      const start = m[1] ? parseInt(m[1]) : undefined;
      const end = m[2] ? parseInt(m[2]) : undefined;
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
    return new Response("Audio not found", { status: 404, headers: CORS });
  }

  const headers = new Headers({
    "Content-Type": "audio/mp4",
    "Accept-Ranges": "bytes",
    "Cache-Control": "public, max-age=86400",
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
    return new Response(null, { status: 404, headers: CORS });
  }
  return new Response(null, {
    status: 200,
    headers: {
      "Content-Type": "audio/mp4",
      "Accept-Ranges": "bytes",
      "Content-Length": String(object.size),
      "Cache-Control": "public, max-age=86400",
      ...CORS,
    },
  });
}

// ─── Main fetch handler ───────────────────────────────────────────────────────

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS });
    }

    const url = new URL(request.url);
    const path = url.pathname;

    if (request.method === "HEAD") {
      const m = path.match(/^\/audio\/([^/]+)\/([^/]+)\/([^/]+)\/(\d+)$/);
      if (m) return handleAudioHead(env, m[1], m[2], m[3], m[4]);
      return new Response(null, { status: 405, headers: CORS });
    }

    if (request.method !== "GET") {
      return json({ error: "Method not allowed" }, 405);
    }

    if (path === "/") return handleRoot();
    if (path === "/api/health") return handleHealth(env);

    // GET /api/verses/:version/:book/:chapter/:verse_range/audio
    const verseMatch = path.match(/^\/api\/verses\/([^/]+)\/([^/]+)\/(\d+)\/([^/]+)\/audio$/);
    if (verseMatch) {
      const [, version, book, chapter, verseRange] = verseMatch;
      const voice = url.searchParams.get("voice") ?? DEFAULT_VOICE;
      return handleVerseAudio(env, version, book, chapter, verseRange, voice, url.origin);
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

    return json({ error: "Not found" }, 404);
  },
};
