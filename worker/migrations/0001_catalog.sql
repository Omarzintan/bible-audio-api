-- Catalog tables for remotely configurable Bible translations and narrator voices.
-- Apply remotely with:
--   npx wrangler d1 execute bible-audio-timestamps --remote --file=migrations/0001_catalog.sql

CREATE TABLE IF NOT EXISTS versions (
  id TEXT PRIMARY KEY,
  short_label TEXT NOT NULL,
  full_name TEXT NOT NULL,
  language TEXT NOT NULL DEFAULT 'en',
  license TEXT NOT NULL DEFAULT 'Public Domain',
  is_default INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS voices (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  language TEXT NOT NULL DEFAULT 'en',
  is_ai INTEGER NOT NULL DEFAULT 1,
  is_default INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS version_voices (
  version_id TEXT NOT NULL,
  voice_id TEXT NOT NULL,
  is_default INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (version_id, voice_id),
  FOREIGN KEY (version_id) REFERENCES versions(id) ON DELETE CASCADE,
  FOREIGN KEY (voice_id) REFERENCES voices(id) ON DELETE CASCADE
);

INSERT OR IGNORE INTO versions (id, short_label, full_name, language, license, is_default, enabled, sort_order) VALUES
  ('web', 'WEB', 'World English Bible', 'en', 'Public Domain', 1, 1, 1),
  ('bsb', 'BSB', 'Berean Standard Bible', 'en', 'CC0 / Public Domain', 0, 1, 2),
  ('kjv', 'KJV', 'King James Version', 'en', 'Public Domain', 0, 1, 3);

INSERT OR IGNORE INTO voices (id, name, description, language, is_ai, is_default, enabled, sort_order) VALUES
  ('marcus', 'Marcus', 'Warm, classic audiobook narration', 'en', 1, 1, 1, 1);

INSERT OR IGNORE INTO version_voices (version_id, voice_id, is_default, enabled, sort_order) VALUES
  ('web', 'marcus', 1, 1, 1),
  ('bsb', 'marcus', 1, 1, 1),
  ('kjv', 'marcus', 1, 1, 1);
