-- 020 : vente au détail (sac -> kilo). Un produit « détail » est relié au produit
-- « gros » dont il sort : 1 unité du gros = units_per_parent unités du détail.
-- Additive et idempotente : aucune fiche, aucun stock, aucune vente n'est modifié.
-- L'ancien code (Shop et Online) ignore cette table ; le retour arrière du code est
-- possible sans la supprimer. À appliquer AVANT le déploiement.
BEGIN;
SET LOCAL lock_timeout = '5s';
CREATE TABLE IF NOT EXISTS public.product_detail_links (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    parent_product_id INTEGER NOT NULL REFERENCES public.products (id),
    product_id INTEGER NOT NULL REFERENCES public.products (id),
    units_per_parent INTEGER NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_product_detail_links_product UNIQUE (product_id),
    CONSTRAINT ck_product_detail_links_units CHECK (units_per_parent BETWEEN 2 AND 100000),
    CONSTRAINT ck_product_detail_links_distinct CHECK (parent_product_id <> product_id)
);
CREATE INDEX IF NOT EXISTS ix_product_detail_links_merchant_id ON public.product_detail_links (merchant_id);
CREATE INDEX IF NOT EXISTS ix_product_detail_links_parent_product_id ON public.product_detail_links (parent_product_id);
COMMIT;
