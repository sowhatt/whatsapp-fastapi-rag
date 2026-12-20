-- 018 : journal des bilans quotidiens envoyés par push (un par boutique et par jour local). Idempotent.
-- Sert d'anti-doublon (plusieurs instances / redémarrages). Pas de clés étrangères. À appliquer AVANT le déploiement.
BEGIN;
SET LOCAL lock_timeout = '5s';
CREATE TABLE IF NOT EXISTS public.push_daily_digests (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL,
    shop_id INTEGER NOT NULL,
    digest_date DATE NOT NULL,
    sent_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_push_daily_digests_shop_date ON public.push_daily_digests (shop_id, digest_date);
CREATE INDEX IF NOT EXISTS ix_push_daily_digests_merchant_id ON public.push_daily_digests (merchant_id);
COMMIT;
