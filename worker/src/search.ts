export const MAX_SEARCH_QUERY_LENGTH = 120;
export const MAX_SEARCH_TOKENS = 16;

export interface ParsedSearchParams {
  query: string;
  version: string;
  tokens: string[];
  limit: number;
  offset: number;
}

export type ParseSearchResult =
  | { ok: true; value: ParsedSearchParams }
  | { ok: false; status: number; error: string };

export function parseSearchParams(params: URLSearchParams): ParseSearchResult {
  const rawQuery = (params.get("q") ?? "").trim();
  if (rawQuery.length < 2) {
    return {
      ok: false,
      status: 400,
      error: "Query parameter 'q' is required and must be at least 2 characters",
    };
  }
  if (rawQuery.length > MAX_SEARCH_QUERY_LENGTH) {
    return {
      ok: false,
      status: 400,
      error: `Query parameter 'q' must be at most ${MAX_SEARCH_QUERY_LENGTH} characters`,
    };
  }

  const rawVersion = (params.get("version") ?? "").trim().toLowerCase();
  const version = rawVersion || "bsb";
  if (!/^[a-z0-9_-]{1,20}$/.test(version)) {
    return {
      ok: false,
      status: 404,
      error: `Unknown translation version '${version}'`,
    };
  }

  const rawTokens = rawQuery.match(/[\p{L}\p{N}]+/gu) ?? [];
  const seen = new Set<string>();
  const tokens: string[] = [];
  for (const tok of rawTokens) {
    const key = tok.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      tokens.push(tok);
      if (tokens.length >= MAX_SEARCH_TOKENS) break;
    }
  }
  if (!tokens.length) {
    return {
      ok: false,
      status: 400,
      error: "Query must contain at least one letter or number",
    };
  }

  const limitParam = params.get("limit");
  const parsedLimit = limitParam !== null ? parseInt(limitParam, 10) : NaN;
  const limit = Number.isFinite(parsedLimit) ? Math.min(50, Math.max(1, parsedLimit)) : 25;

  const offsetParam = params.get("offset");
  const parsedOffset = offsetParam !== null ? parseInt(offsetParam, 10) : NaN;
  const offset = Number.isFinite(parsedOffset) ? Math.max(0, parsedOffset) : 0;

  return { ok: true, value: { query: rawQuery, version, tokens, limit, offset } };
}

export function buildFtsMatch(version: string, tokens: string[]): string {
  const tokenClause = tokens.map((t) => `"${t}"`).join(" ");
  return `version : "${version}" AND text : (${tokenClause})`;
}

export function buildPhraseNeedle(query: string): string {
  return query
    .replace(/[’‘]/g, "'")
    .replace(/[^\p{L}\p{N}']+/gu, " ")
    .replace(/(^|\s)'+|'+(\s|$)/g, "$1$2")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

export function cleanSearchVerseText(text: string): string {
  return text
    .replace(/¶\s*/g, "")
    .replace(/\s*\[(?:[a-z]|\d{1,3})\]/gi, "")
    .trim();
}

export function formatVerseRef(bookId: string, bookTitle: string, chapter: number, verse: number): string {
  const displayBook = bookId === "psa" ? "Psalm" : bookTitle;
  return `${displayBook} ${chapter}:${verse}`;
}
