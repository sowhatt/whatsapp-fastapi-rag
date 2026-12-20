-- Ajoute le yuan chinois (CNY) à la liste des devises. Idempotent, sans réécriture.
BEGIN;
SET LOCAL lock_timeout = '5s';
INSERT INTO public.currencies (code, name, symbol, decimals, is_active)
SELECT 'CNY', 'Yuan chinois (renminbi)', '¥', 2, TRUE
WHERE NOT EXISTS (SELECT 1 FROM public.currencies WHERE code = 'CNY');
COMMIT;
