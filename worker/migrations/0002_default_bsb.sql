-- Make BSB the default translation in the catalog.
-- Apply remotely with:
--   npx wrangler d1 execute bible-audio-timestamps --remote --file=migrations/0002_default_bsb.sql

UPDATE versions SET is_default = 0 WHERE id != 'bsb';
UPDATE versions SET is_default = 1, sort_order = 1 WHERE id = 'bsb';
UPDATE versions SET sort_order = 2 WHERE id = 'web';
UPDATE versions SET sort_order = 3 WHERE id = 'kjv';
