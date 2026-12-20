-- 011 : ouverture / fermeture de caisse (une session par boutique) + réglage « ouverture obligatoire ».
-- Idempotent. Sans cette migration, le contrôle de schéma bloque le démarrage.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.shops ADD COLUMN IF NOT EXISTS cash_open_required BOOLEAN;
UPDATE public.shops SET cash_open_required = FALSE WHERE cash_open_required IS NULL;
ALTER TABLE public.shops ALTER COLUMN cash_open_required SET DEFAULT FALSE;
ALTER TABLE public.shops ALTER COLUMN cash_open_required SET NOT NULL;

CREATE TABLE IF NOT EXISTS public.cash_sessions (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants(id),
    shop_id INTEGER NOT NULL REFERENCES public.shops(id),
    status VARCHAR(10) NOT NULL DEFAULT 'open',
    opened_at TIMESTAMP WITH TIME ZONE NOT NULL,
    opened_by_user_id INTEGER REFERENCES public.merchant_users(id),
    opening_float INTEGER NOT NULL,
    opening_note VARCHAR(255),
    closed_at TIMESTAMP WITH TIME ZONE,
    closed_by_user_id INTEGER REFERENCES public.merchant_users(id),
    receipts_cash INTEGER,
    other_income_cash INTEGER,
    expenses_cash INTEGER,
    suppliers_cash INTEGER,
    refunds_cash INTEGER,
    expected_cash INTEGER,
    counted_cash INTEGER,
    variance INTEGER,
    variance_reason VARCHAR(500),
    review_status VARCHAR(10),
    reviewed_by_user_id INTEGER REFERENCES public.merchant_users(id),
    reviewed_at TIMESTAMP WITH TIME ZONE,
    review_note VARCHAR(500),
    CONSTRAINT ck_cash_sessions_status CHECK (status IN ('open', 'closed')),
    CONSTRAINT ck_cash_sessions_float CHECK (opening_float >= 0)
);
CREATE INDEX IF NOT EXISTS ix_cash_sessions_merchant_id ON public.cash_sessions (merchant_id);
CREATE INDEX IF NOT EXISTS ix_cash_sessions_shop_id ON public.cash_sessions (shop_id);
-- Une seule caisse ouverte par boutique (garantie en base, pas seulement dans le code).
CREATE UNIQUE INDEX IF NOT EXISTS uq_cash_sessions_one_open_per_shop
    ON public.cash_sessions (shop_id) WHERE status = 'open';
COMMIT;
