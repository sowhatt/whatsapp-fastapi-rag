-- 014 : trace des prix modifiés à la vente.
-- Idempotent. Colonnes facultatives : les anciennes lignes restent valides (NULL = non tracé).
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.sale_items ADD COLUMN IF NOT EXISTS catalog_price_snapshot INTEGER;
ALTER TABLE public.sale_items ADD COLUMN IF NOT EXISTS price_changed_by_user_id INTEGER;
ALTER TABLE public.sale_items ADD COLUMN IF NOT EXISTS price_change_reason VARCHAR(160);
COMMIT;
