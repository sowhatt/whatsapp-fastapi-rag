-- 022 : Whatzabi Bar B2 — poste de préparation (bar / cuisine) et statut de chaque ligne.
-- Additive et idempotente. À appliquer AVANT le déploiement, après la 021.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.products ADD COLUMN IF NOT EXISTS station VARCHAR(10);
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS station VARCHAR(10) NOT NULL DEFAULT 'bar';
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS prep_status VARCHAR(10) NOT NULL DEFAULT 'ordered';
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS prep_started_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS ready_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS served_at TIMESTAMP WITHOUT TIME ZONE;
CREATE INDEX IF NOT EXISTS ix_open_tab_items_prep_status ON public.open_tab_items (prep_status);
COMMIT;
