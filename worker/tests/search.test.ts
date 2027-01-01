import test from "node:test";
import assert from "node:assert/strict";
import {
  buildFtsMatch,
  buildPhraseNeedle,
  cleanSearchVerseText,
  formatVerseRef,
  MAX_SEARCH_QUERY_LENGTH,
  MAX_SEARCH_TOKENS,
  parseSearchParams,
} from "../src/search.ts";

test("parseSearchParams rejects missing, short, oversized, and punctuation-only queries", () => {
  for (const q of [null, "", "   ", "a", " a ", "---", '""*:', "a".repeat(MAX_SEARCH_QUERY_LENGTH + 1)]) {
    const params = new URLSearchParams();
    if (q !== null) params.set("q", q);
    const res = parseSearchParams(params);
    assert.equal(res.ok, false);
    if (!res.ok) assert.equal(res.status, 400);
  }
});

test("parseSearchParams applies defaults, empty version fallback, and clamps limit/offset", () => {
  const defaults = parseSearchParams(new URLSearchParams({ q: "  living water  ", version: "" }));
  assert.equal(defaults.ok, true);
  if (defaults.ok) {
    assert.equal(defaults.value.query, "living water");
    assert.equal(defaults.value.version, "bsb");
    assert.deepEqual(defaults.value.tokens, ["living", "water"]);
    assert.equal(defaults.value.limit, 25);
    assert.equal(defaults.value.offset, 0);
  }

  const low = parseSearchParams(new URLSearchParams({ q: "grace", limit: "0", offset: "-10" }));
  assert.equal(low.ok, true);
  if (low.ok) {
    assert.equal(low.value.limit, 1);
    assert.equal(low.value.offset, 0);
  }

  const high = parseSearchParams(new URLSearchParams({ q: "grace", version: "KJV", limit: "500", offset: "40" }));
  assert.equal(high.ok, true);
  if (high.ok) {
    assert.equal(high.value.version, "kjv");
    assert.equal(high.value.limit, 50);
    assert.equal(high.value.offset, 40);
  }
});

test("parseSearchParams rejects invalid version characters", () => {
  const res = parseSearchParams(new URLSearchParams({ q: "grace", version: 'bsb" OR 1=1' }));
  assert.equal(res.ok, false);
  if (!res.ok) assert.equal(res.status, 404);
});

test("buildFtsMatch sanitizes FTS5 operators and deduplicates tokens case-insensitively", () => {
  const parsed = parseSearchParams(
    new URLSearchParams({ q: 'love LOVE -hate : "peace" * AND OR NOT NEAR (joy)' }),
  );
  assert.equal(parsed.ok, true);
  if (parsed.ok) {
    assert.equal(
      buildFtsMatch(parsed.value.version, parsed.value.tokens),
      'version : "bsb" AND text : ("love" "hate" "peace" "AND" "OR" "NOT" "NEAR" "joy")',
    );
  }
});

test("parseSearchParams caps unique token count at MAX_SEARCH_TOKENS", () => {
  const manyWords = Array.from({ length: 25 }, (_, i) => `w${i}`).join(" ");
  const res = parseSearchParams(new URLSearchParams({ q: manyWords }));
  assert.equal(res.ok, true);
  if (res.ok) {
    assert.equal(res.value.tokens.length, MAX_SEARCH_TOKENS);
  }
});

test("buildPhraseNeedle strips quotes/punctuation while keeping internal apostrophes", () => {
  assert.equal(buildPhraseNeedle('"living water"'), "living water");
  assert.equal(buildPhraseNeedle("  ‘God’s   love!’ "), "god's love");
  assert.equal(
    buildPhraseNeedle("For God so loved the world that He gave His one and only Son"),
    "for god so loved the world that he gave his one and only son",
  );
});

test("cleanSearchVerseText strips pilcrows and footnote markers while preserving bracketed words", () => {
  assert.equal(
    cleanSearchVerseText("¶ In the beginning[a] God created [the] heavens[12]."),
    "In the beginning God created [the] heavens.",
  );
  assert.equal(
    cleanSearchVerseText("He that hath not [is] here."),
    "He that hath not [is] here.",
  );
});

test("formatVerseRef uses singular Psalm and standard titles elsewhere", () => {
  assert.equal(formatVerseRef("psa", "Psalms", 23, 1), "Psalm 23:1");
  assert.equal(formatVerseRef("jhn", "John", 4, 10), "John 4:10");
  assert.equal(formatVerseRef("1co", "1 Corinthians", 13, 4), "1 Corinthians 13:4");
});
