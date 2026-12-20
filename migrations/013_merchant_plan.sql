-- 013 : formule du commerçant (starter / pro / business) — pilote la limite d'équipe.
-- Idempotent. Les commerçants existants passent en « pro » (aucune perte de fonction pour les pilotes).
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.merchants ADD COLUMN IF NOT EXISTS plan VARCHAR(20);
UPDATE public.merchants SET plan = 'pro' WHERE plan IS NULL;
ALTER TABLE public.merchants ALTER COLUMN plan SET DEFAULT 'pro';
ALTER TABLE public.merchants ALTER COLUMN plan SET NOT NULL;
COMMIT;
