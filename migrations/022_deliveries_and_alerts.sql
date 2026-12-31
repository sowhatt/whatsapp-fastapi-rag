-- 022 : suivi des commandes d'un métier à délai (couture), abonnés au suivi, et alerte des demandes en ligne.
-- Additive et idempotente : colonnes facultatives et une table neuve. L'ancien code les ignore ; le retour
-- arrière du code est possible sans rien supprimer. À appliquer AVANT le déploiement, après 021.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.quotes ADD COLUMN IF NOT EXISTS due_date DATE;
ALTER TABLE public.quotes ADD COLUMN IF NOT EXISTS stage VARCHAR(20);
ALTER TABLE public.quotes ADD COLUMN IF NOT EXISTS stage_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.quotes ADD COLUMN IF NOT EXISTS alerted_at TIMESTAMP WITHOUT TIME ZONE;
ALTER TABLE public.appointments ADD COLUMN IF NOT EXISTS alerted_at TIMESTAMP WITHOUT TIME ZONE;

CREATE TABLE IF NOT EXISTS public.quote_followers (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    quote_id INTEGER NOT NULL REFERENCES public.quotes (id),
    endpoint VARCHAR(1000) NOT NULL,
    p256dh VARCHAR(255) NOT NULL,
    auth VARCHAR(255) NOT NULL,
    failures INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    last_success_at TIMESTAMP WITHOUT TIME ZONE,
    CONSTRAINT uq_quote_followers_device UNIQUE (quote_id, endpoint)
);
CREATE INDEX IF NOT EXISTS ix_quote_followers_merchant_id ON public.quote_followers (merchant_id);
CREATE INDEX IF NOT EXISTS ix_quotes_to_alert ON public.quotes (created_at) WHERE alerted_at IS NULL AND source = 'online';
CREATE INDEX IF NOT EXISTS ix_appointments_to_alert ON public.appointments (created_at) WHERE alerted_at IS NULL AND source = 'online';

-- Les commandes de couture déjà acceptées entrent dans le suivi.
UPDATE public.quotes SET stage = 'todo', stage_at = now(),
    due_date = CASE WHEN details ->> 'delivery_date' ~ '^\d{4}-\d{2}-\d{2}$' THEN (details ->> 'delivery_date')::date END
WHERE trade = 'tailoring' AND status = 'accepted' AND stage IS NULL;
COMMIT;
