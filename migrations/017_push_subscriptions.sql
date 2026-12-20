-- 017 : abonnements aux notifications push (une ligne par appareil). Idempotent.
-- Pas de clés étrangères (même principe que les demandes de prix). À appliquer AVANT le déploiement.
BEGIN;
SET LOCAL lock_timeout = '5s';
CREATE TABLE IF NOT EXISTS public.push_subscriptions (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL,
    user_id INTEGER,
    role VARCHAR(30) NOT NULL DEFAULT 'OWNER',
    endpoint VARCHAR(1000) NOT NULL,
    p256dh VARCHAR(255) NOT NULL,
    auth VARCHAR(255) NOT NULL,
    user_agent VARCHAR(200),
    failures INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    last_success_at TIMESTAMP WITHOUT TIME ZONE
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_push_subscriptions_endpoint ON public.push_subscriptions (endpoint);
CREATE INDEX IF NOT EXISTS ix_push_subscriptions_merchant_id ON public.push_subscriptions (merchant_id);
CREATE INDEX IF NOT EXISTS ix_push_subscriptions_user_id ON public.push_subscriptions (user_id);
COMMIT;
