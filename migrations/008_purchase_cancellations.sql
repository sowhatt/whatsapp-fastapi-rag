-- Lot F (R5) : trace des annulations d'achats et de l'argent à récupérer auprès
-- du fournisseur. Idempotent, sans réécriture de l'historique.
-- Les achats annulés AVANT cette migration n'ont pas de ligne : leur montant à
-- récupérer reste visible via purchases.paid_amount (status = 'cancelled').
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SELECT pg_advisory_xact_lock(20261120, 8);
CREATE TABLE IF NOT EXISTS public.purchase_cancellations (
    purchase_id INTEGER NOT NULL PRIMARY KEY REFERENCES public.purchases(id),
    merchant_id INTEGER NULL REFERENCES public.merchants(id),
    shop_id INTEGER NULL,
    supplier_id INTEGER NULL REFERENCES public.suppliers(id),
    actor_user_id INTEGER NULL,
    payable_waived INTEGER NOT NULL,
    refundable_amount INTEGER NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    cancelled_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT ck_purchase_cancellation_amounts CHECK (payable_waived >= 0 AND refundable_amount >= 0)
);
COMMIT;
