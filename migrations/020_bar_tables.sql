-- 020 : Whatzabi Bar B0 — plan de salle, serveur et boutique sur les notes, annulation tracée.
-- Additive et idempotente : aucune donnée existante n'est modifiée. L'ancien code l'ignore.
-- À appliquer AVANT le déploiement (la production ne crée pas de table au démarrage).
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.shops ADD COLUMN IF NOT EXISTS tables_enabled BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE public.open_tabs ADD COLUMN IF NOT EXISTS shop_id INTEGER REFERENCES public.shops (id);
ALTER TABLE public.open_tabs ADD COLUMN IF NOT EXISTS server_user_id INTEGER REFERENCES public.merchant_users (id);
ALTER TABLE public.open_tabs ADD COLUMN IF NOT EXISTS closed_by_user_id INTEGER REFERENCES public.merchant_users (id);
ALTER TABLE public.open_tabs ADD COLUMN IF NOT EXISTS covers INTEGER;
ALTER TABLE public.open_tabs ADD COLUMN IF NOT EXISTS sale_key VARCHAR(80);
CREATE INDEX IF NOT EXISTS ix_open_tabs_shop_id ON public.open_tabs (shop_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_open_tabs_shop_table_open
    ON public.open_tabs (shop_id, lower(table_name)) WHERE status = 'open' AND shop_id IS NOT NULL;

ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(80);
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS created_by_user_id INTEGER REFERENCES public.merchant_users (id);
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS note VARCHAR(120);
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS voided_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS voided_by_user_id INTEGER REFERENCES public.merchant_users (id);
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS void_reason VARCHAR(160);
CREATE UNIQUE INDEX IF NOT EXISTS uq_open_tab_items_idem ON public.open_tab_items (tab_id, idempotency_key);

CREATE TABLE IF NOT EXISTS public.dining_tables (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    name VARCHAR(50) NOT NULL,
    zone VARCHAR(50),
    position INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT uq_dining_tables_shop_name UNIQUE (shop_id, name)
);
CREATE INDEX IF NOT EXISTS ix_dining_tables_merchant_id ON public.dining_tables (merchant_id);
CREATE INDEX IF NOT EXISTS ix_dining_tables_shop_id ON public.dining_tables (shop_id);
COMMIT;
