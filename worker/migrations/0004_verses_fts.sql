-- Full-text search index (FTS5) over canonical Bible verses (books 1-66) across all translations.
-- Apply remotely with:
--   npx wrangler d1 execute bible-audio-timestamps --remote --file=migrations/0004_verses_fts.sql

DROP TABLE IF EXISTS verses_fts;

CREATE VIRTUAL TABLE verses_fts USING fts5(
  version,
  book_id UNINDEXED,
  book_num UNINDEXED,
  book_title UNINDEXED,
  chapter_num UNINDEXED,
  verse_num UNINDEXED,
  text,
  tokenize = 'porter unicode61 remove_diacritics 2'
);

INSERT INTO verses_fts (version, book_id, book_num, book_title, chapter_num, verse_num, text)
SELECT
  v.version,
  v.book_id,
  b.num,
  b.title,
  v.chapter_num,
  v.verse_num,
  TRIM(REPLACE(v.text, '¶', ''))
FROM verses v
JOIN books b ON b.version = v.version AND b.book_id = v.book_id
WHERE v.version = 'bsb' AND b.num BETWEEN 1 AND 66
ORDER BY b.num, v.chapter_num, v.verse_num;

INSERT INTO verses_fts (version, book_id, book_num, book_title, chapter_num, verse_num, text)
SELECT
  v.version,
  v.book_id,
  b.num,
  b.title,
  v.chapter_num,
  v.verse_num,
  TRIM(REPLACE(v.text, '¶', ''))
FROM verses v
JOIN books b ON b.version = v.version AND b.book_id = v.book_id
WHERE v.version = 'web' AND b.num BETWEEN 1 AND 66
ORDER BY b.num, v.chapter_num, v.verse_num;

INSERT INTO verses_fts (version, book_id, book_num, book_title, chapter_num, verse_num, text)
SELECT
  v.version,
  v.book_id,
  b.num,
  b.title,
  v.chapter_num,
  v.verse_num,
  TRIM(REPLACE(v.text, '¶', ''))
FROM verses v
JOIN books b ON b.version = v.version AND b.book_id = v.book_id
WHERE v.version = 'kjv' AND b.num BETWEEN 1 AND 66
ORDER BY b.num, v.chapter_num, v.verse_num;
