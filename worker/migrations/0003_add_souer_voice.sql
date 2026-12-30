-- Add Bob Souer human narration voice and make it the default voice for BSB.
-- Apply remotely with:
--   npx wrangler d1 execute bible-audio-timestamps --remote --file=migrations/0003_add_souer_voice.sql

INSERT OR REPLACE INTO voices (id, name, description, language, is_ai, is_default, enabled, sort_order) VALUES
  ('souer', 'Bob Souer', 'Warm, expressive human narration', 'en', 0, 0, 1, 1);

UPDATE voices SET sort_order = 2 WHERE id = 'marcus';

INSERT OR REPLACE INTO version_voices (version_id, voice_id, is_default, enabled, sort_order) VALUES
  ('bsb', 'souer', 1, 1, 1);

UPDATE version_voices SET is_default = 0, sort_order = 2 WHERE version_id = 'bsb' AND voice_id = 'marcus';
