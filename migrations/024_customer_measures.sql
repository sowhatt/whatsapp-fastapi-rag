-- Couture : les mesures restent dans la fiche du client. Un téléphone peut servir à toute une famille :
-- une fiche garde donc les mesures de chaque personne, avec la date de chaque chiffre.
-- Additif : à appliquer après 023, avant de déployer Shop. Les commandes gardent leurs propres mesures.
BEGIN;
CREATE TABLE IF NOT EXISTS public.customer_measures (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants(id),
    customer_id INTEGER NOT NULL REFERENCES public.customers(id),
    person VARCHAR(100) NOT NULL,
    "values" JSON NOT NULL,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_customer_measures_person UNIQUE (customer_id, person)
);
CREATE INDEX IF NOT EXISTS ix_customer_measures_merchant_id ON public.customer_measures (merchant_id);
COMMIT;
