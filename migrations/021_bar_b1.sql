-- 021 : Whatzabi Bar B1 — encaissement partiel (division de note), paiements de note, clôture de serveur.
-- Additive et idempotente. À appliquer AVANT le déploiement, après la 020.
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS paid_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.open_tab_items ADD COLUMN IF NOT EXISTS paid_sale_id INTEGER REFERENCES public.sales (id);

CREATE TABLE IF NOT EXISTS public.tab_payments (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    tab_id INTEGER NOT NULL REFERENCES public.open_tabs (id),
    pay_key VARCHAR(60) NOT NULL,
    sale_key VARCHAR(80) NOT NULL,
    paid_by_user_id INTEGER REFERENCES public.merchant_users (id),
    total_amount INTEGER NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_tab_payments_key UNIQUE (tab_id, pay_key)
);
CREATE INDEX IF NOT EXISTS ix_tab_payments_merchant_id ON public.tab_payments (merchant_id);
CREATE INDEX IF NOT EXISTS ix_tab_payments_shop_id ON public.tab_payments (shop_id);
CREATE INDEX IF NOT EXISTS ix_tab_payments_tab_id ON public.tab_payments (tab_id);
CREATE INDEX IF NOT EXISTS ix_tab_payments_paid_by_user_id ON public.tab_payments (paid_by_user_id);

CREATE TABLE IF NOT EXISTS public.server_shifts (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    user_id INTEGER NOT NULL REFERENCES public.merchant_users (id),
    started_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    closed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    expected_cash INTEGER NOT NULL,
    counted_cash INTEGER NOT NULL,
    variance INTEGER NOT NULL,
    variance_reason VARCHAR(300),
    breakdown VARCHAR(600),
    review_status VARCHAR(10) NOT NULL DEFAULT 'pending',
    reviewed_by_user_id INTEGER REFERENCES public.merchant_users (id),
    reviewed_at TIMESTAMP WITHOUT TIME ZONE,
    review_note VARCHAR(300)
);
CREATE INDEX IF NOT EXISTS ix_server_shifts_merchant_id ON public.server_shifts (merchant_id);
CREATE INDEX IF NOT EXISTS ix_server_shifts_shop_id ON public.server_shifts (shop_id);
CREATE INDEX IF NOT EXISTS ix_server_shifts_user_id ON public.server_shifts (user_id);
COMMIT;
