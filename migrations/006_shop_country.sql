-- Explicit additive migration before starting this application version.
-- No backfill: existing shops retain their timezone and an unknown country.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
ALTER TABLE public.shops ADD COLUMN IF NOT EXISTS country_code VARCHAR(2) NULL;
COMMIT;
