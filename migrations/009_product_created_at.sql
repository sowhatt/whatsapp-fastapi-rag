-- 009 : date de création des produits (products.created_at).
-- Idempotent : peut être relancé sans effet de bord.
--
-- Nouveaux produits : DEFAULT timezone('utc', now()) (UTC naïf, comme
-- sales.created_at et stock_movements.created_at).
-- Produits existants (colonne absente ou NULL), meilleure approximation :
--   1. premier mouvement de stock du produit (stock_movements.created_at) ;
--   2. sinon première vente contenant le produit (sales.created_at) ;
--   3. sinon la date de la migration (now() UTC).
-- Conséquence : un produit ancien jamais mouvementé ni vendu apparaîtra
-- « nouveau » pendant 14 jours dans le Stock intelligent après la migration.
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.products
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITHOUT TIME ZONE;

UPDATE public.products p
SET created_at = COALESCE(
    (SELECT MIN(sm.created_at) FROM public.stock_movements sm
      WHERE sm.product_id = p.id),
    (SELECT MIN(s.created_at) FROM public.sale_items si
       JOIN public.sales s ON s.id = si.sale_id
      WHERE si.product_id = p.id),
    timezone('utc', now())
)
WHERE p.created_at IS NULL;

ALTER TABLE public.products
    ALTER COLUMN created_at SET DEFAULT timezone('utc', now());
ALTER TABLE public.products
    ALTER COLUMN created_at SET NOT NULL;
COMMIT;
