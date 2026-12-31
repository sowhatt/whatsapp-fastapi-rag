-- Où se trouve l'atelier ou le salon : position prise sur place par le commerçant, et repère écrit.
-- Additif : à appliquer après 022, avant de déployer Shop. Online marche avec ou sans cette table.
-- Table à part des horaires : enregistrer une position ne doit pas publier des horaires jamais réglés.
BEGIN;
CREATE TABLE IF NOT EXISTS public.shop_locations (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants(id),
    shop_id INTEGER NOT NULL REFERENCES public.shops(id),
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    landmark VARCHAR(200),
    is_public BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_shop_locations_shop UNIQUE (shop_id)
);
CREATE INDEX IF NOT EXISTS ix_shop_locations_merchant_id ON public.shop_locations (merchant_id);
COMMIT;
