-- 019 : comptage d'inventaire (T2).
--   * stock_movements : boutique, auteur, heure de l'ÉVÉNEMENT et clé d'idempotence ;
--   * shop_inventories : date du dernier comptage approuvé ;
--   * tables inventory_sessions et inventory_lines.
-- Additive et idempotente : aucune donnée existante n'est modifiée ou réécrite, le stock ne
-- bouge pas. L'ancien code l'ignore : on peut l'appliquer AVANT le déploiement de T2, et le
-- retour arrière du code reste possible sans la défaire.
-- À appliquer AVANT le déploiement (la production ne crée pas de table au démarrage).
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.stock_movements ADD COLUMN IF NOT EXISTS shop_id INTEGER REFERENCES public.shops (id);
ALTER TABLE public.stock_movements ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES public.merchant_users (id);
ALTER TABLE public.stock_movements ADD COLUMN IF NOT EXISTS occurred_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.stock_movements ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(80);
CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_movements_merchant_idem
    ON public.stock_movements (merchant_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_stock_movements_shop_product ON public.stock_movements (shop_id, product_id);

ALTER TABLE public.shop_inventories ADD COLUMN IF NOT EXISTS last_counted_at TIMESTAMP WITHOUT TIME ZONE;

CREATE TABLE IF NOT EXISTS public.inventory_sessions (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    kind VARCHAR(12) NOT NULL,
    status VARCHAR(12) NOT NULL DEFAULT 'COUNTING',
    mode VARCHAR(8) NOT NULL DEFAULT 'staff',
    blind BOOLEAN NOT NULL DEFAULT TRUE,
    category_id INTEGER,
    created_by_user_id INTEGER REFERENCES public.merchant_users (id),
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    applied_by_user_id INTEGER REFERENCES public.merchant_users (id),
    applied_at TIMESTAMP WITHOUT TIME ZONE,
    self_approved BOOLEAN NOT NULL DEFAULT FALSE,
    note VARCHAR(500),
    CONSTRAINT ck_inventory_sessions_status CHECK (status IN ('DRAFT','COUNTING','REVIEW','APPROVED','APPLIED','CLOSED','REJECTED','CANCELLED')),
    CONSTRAINT ck_inventory_sessions_kind CHECK (kind IN ('baseline','daily','partial','full')),
    CONSTRAINT ck_inventory_sessions_mode CHECK (mode IN ('alone','staff'))
);
CREATE INDEX IF NOT EXISTS ix_inventory_sessions_merchant_id ON public.inventory_sessions (merchant_id);
CREATE INDEX IF NOT EXISTS ix_inventory_sessions_shop_id ON public.inventory_sessions (shop_id);

CREATE TABLE IF NOT EXISTS public.inventory_lines (
    id SERIAL PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES public.inventory_sessions (id),
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    product_id INTEGER NOT NULL REFERENCES public.products (id),
    attempt INTEGER NOT NULL DEFAULT 1,
    status VARCHAR(12) NOT NULL DEFAULT 'pending',
    counted_qty INTEGER,
    counted_at TIMESTAMP WITHOUT TIME ZONE,
    counted_by_user_id INTEGER REFERENCES public.merchant_users (id),
    expected_qty INTEGER,
    variance INTEGER,
    unit_cost INTEGER,
    variance_value INTEGER,
    reason VARCHAR(500),
    inclusion_probability DOUBLE PRECISION,
    reviewed_by_user_id INTEGER REFERENCES public.merchant_users (id),
    reviewed_at TIMESTAMP WITHOUT TIME ZONE,
    review_note VARCHAR(500),
    adjustment_movement_id INTEGER REFERENCES public.stock_movements (id),
    CONSTRAINT uq_inventory_line_attempt UNIQUE (session_id, product_id, attempt),
    CONSTRAINT ck_inventory_lines_status CHECK (status IN ('pending','counted','skipped','not_found','matched','review','approved','rejected','applied'))
);
CREATE INDEX IF NOT EXISTS ix_inventory_lines_session_id ON public.inventory_lines (session_id);
CREATE INDEX IF NOT EXISTS ix_inventory_lines_merchant_id ON public.inventory_lines (merchant_id);
CREATE INDEX IF NOT EXISTS ix_inventory_lines_shop_id ON public.inventory_lines (shop_id);
CREATE INDEX IF NOT EXISTS ix_inventory_lines_product_id ON public.inventory_lines (product_id);
COMMIT;
