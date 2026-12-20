-- 012 : envoi automatique du résumé de clôture de caisse sur WhatsApp (journal + réglage par boutique).
-- Idempotent. À appliquer avant le déploiement correspondant.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.shops ADD COLUMN IF NOT EXISTS closing_whatsapp_enabled BOOLEAN;
UPDATE public.shops SET closing_whatsapp_enabled = FALSE WHERE closing_whatsapp_enabled IS NULL;
ALTER TABLE public.shops ALTER COLUMN closing_whatsapp_enabled SET DEFAULT FALSE;
ALTER TABLE public.shops ALTER COLUMN closing_whatsapp_enabled SET NOT NULL;

CREATE TABLE IF NOT EXISTS public.closing_notifications (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants(id),
    shop_id INTEGER NOT NULL REFERENCES public.shops(id),
    cash_session_id INTEGER NOT NULL REFERENCES public.cash_sessions(id),
    recipient VARCHAR(30),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    message_text TEXT NOT NULL,
    provider_message_id VARCHAR(120),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error VARCHAR(300),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    sent_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT uq_closing_notifications_session UNIQUE (cash_session_id),
    CONSTRAINT ck_closing_notifications_status CHECK (status IN ('pending', 'sent', 'failed', 'not_configured', 'skipped'))
);
CREATE INDEX IF NOT EXISTS ix_closing_notifications_merchant_id ON public.closing_notifications (merchant_id);
CREATE INDEX IF NOT EXISTS ix_closing_notifications_shop_id ON public.closing_notifications (shop_id);
COMMIT;
