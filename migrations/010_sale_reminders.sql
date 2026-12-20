-- 010 : relance manuelle des créances (date et nombre de relances par vente).
-- Idempotent. Sans cette migration, le contrôle de schéma bloque le démarrage.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.sales ADD COLUMN IF NOT EXISTS last_reminder_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.sales ADD COLUMN IF NOT EXISTS reminder_count INTEGER;
UPDATE public.sales SET reminder_count = 0 WHERE reminder_count IS NULL;
ALTER TABLE public.sales ALTER COLUMN reminder_count SET DEFAULT 0;
ALTER TABLE public.sales ALTER COLUMN reminder_count SET NOT NULL;
COMMIT;
