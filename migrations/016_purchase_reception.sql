-- 016 : réception séparée des achats (approvisionner après l'achat, en une ou plusieurs fois).
-- Les achats existants sont marqués « entièrement reçus » : aucun stock ne change.
-- Idempotent. À appliquer AVANT le déploiement.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.purchases ADD COLUMN IF NOT EXISTS reception_mode VARCHAR(10) NOT NULL DEFAULT 'immediate';
ALTER TABLE public.purchase_items ADD COLUMN IF NOT EXISTS received_quantity INTEGER NOT NULL DEFAULT 0;
ALTER TABLE public.purchase_items ADD COLUMN IF NOT EXISTS undelivered_quantity INTEGER NOT NULL DEFAULT 0;
-- Une seule fois : tout achat antérieur à 016 est déjà en stock.
UPDATE public.purchase_items pi
SET received_quantity = pi.quantity
FROM public.purchases p
WHERE p.id = pi.purchase_id AND p.reception_mode = 'immediate' AND pi.received_quantity = 0;
CREATE TABLE IF NOT EXISTS public.purchase_receptions (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER,
    shop_id INTEGER,
    purchase_id INTEGER NOT NULL,
    purchase_item_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    kind VARCHAR(12) NOT NULL DEFAULT 'received',
    sale_price INTEGER,
    actor_user_id INTEGER,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_purchase_receptions_purchase_id ON public.purchase_receptions (purchase_id);
CREATE INDEX IF NOT EXISTS ix_purchase_receptions_purchase_item_id ON public.purchase_receptions (purchase_item_id);
CREATE INDEX IF NOT EXISTS ix_purchase_receptions_merchant_id ON public.purchase_receptions (merchant_id);
CREATE INDEX IF NOT EXISTS ix_purchase_receptions_shop_id ON public.purchase_receptions (shop_id);
COMMIT;
