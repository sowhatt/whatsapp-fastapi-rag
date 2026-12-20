-- 015 : demandes de prix des vendeurs (validation par le gérant ou le propriétaire)
-- et validateur tracé sur la ligne de vente. Idempotent. À appliquer AVANT le déploiement.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.sale_items ADD COLUMN IF NOT EXISTS price_approved_by_user_id INTEGER;
CREATE TABLE IF NOT EXISTS public.price_change_requests (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL,
    shop_id INTEGER,
    product_id INTEGER NOT NULL,
    requested_by_user_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    catalog_price INTEGER NOT NULL,
    requested_price INTEGER NOT NULL,
    reason VARCHAR(160) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    decided_by_user_id INTEGER,
    decided_at TIMESTAMP WITHOUT TIME ZONE,
    decision_note VARCHAR(160),
    expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    used_sale_id INTEGER,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_price_change_requests_merchant_id ON public.price_change_requests (merchant_id);
CREATE INDEX IF NOT EXISTS ix_price_change_requests_shop_id ON public.price_change_requests (shop_id);
CREATE INDEX IF NOT EXISTS ix_price_change_requests_requested_by_user_id ON public.price_change_requests (requested_by_user_id);
CREATE INDEX IF NOT EXISTS ix_price_change_requests_status ON public.price_change_requests (status);
COMMIT;
