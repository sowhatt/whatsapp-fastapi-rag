-- 021 : métiers de service. Fiches de prestation (sans stock, coût calculé), réglages
-- de l'agenda, devis et rendez-vous.
-- Additive et idempotente : quatre tables neuves et une colonne facultative. Aucune fiche,
-- aucun stock, aucune vente n'est modifié. L'ancien code ignore ces tables ; le retour
-- arrière du code est possible sans les supprimer. À appliquer AVANT le déploiement.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.sale_items ADD COLUMN IF NOT EXISTS labour_cost_snapshot INTEGER;

CREATE TABLE IF NOT EXISTS public.service_sheets (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    product_id INTEGER NOT NULL REFERENCES public.products (id),
    trade VARCHAR(40) NOT NULL,
    duration_minutes INTEGER NOT NULL,
    hour_value INTEGER NOT NULL DEFAULT 0,
    labour_cost INTEGER NOT NULL DEFAULT 0,
    place VARCHAR(10) NOT NULL DEFAULT 'shop',
    price_from BOOLEAN NOT NULL DEFAULT false,
    is_quote_line BOOLEAN NOT NULL DEFAULT false,
    supplies JSON NOT NULL DEFAULT '[]',
    details JSON NOT NULL DEFAULT '{}',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_service_sheets_product UNIQUE (product_id)
);
CREATE INDEX IF NOT EXISTS ix_service_sheets_merchant_id ON public.service_sheets (merchant_id);

CREATE TABLE IF NOT EXISTS public.service_settings (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    hour_value INTEGER NOT NULL DEFAULT 0,
    open_days VARCHAR(7) NOT NULL DEFAULT '123456',
    opens_at INTEGER NOT NULL DEFAULT 540,
    closes_at INTEGER NOT NULL DEFAULT 1140,
    capacity INTEGER NOT NULL DEFAULT 1,
    online_booking BOOLEAN NOT NULL DEFAULT true,
    CONSTRAINT uq_service_settings_shop UNIQUE (shop_id)
);
CREATE INDEX IF NOT EXISTS ix_service_settings_merchant_id ON public.service_settings (merchant_id);

CREATE TABLE IF NOT EXISTS public.quotes (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    number INTEGER NOT NULL,
    trade VARCHAR(40) NOT NULL,
    customer_id INTEGER REFERENCES public.customers (id),
    customer_name VARCHAR(100) NOT NULL,
    customer_phone VARCHAR(30),
    details JSON NOT NULL DEFAULT '{}',
    items JSON NOT NULL DEFAULT '[]',
    total_amount INTEGER NOT NULL DEFAULT 0,
    deposit_amount INTEGER NOT NULL DEFAULT 0,
    currency_code VARCHAR(3) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'draft',
    valid_until DATE,
    notes VARCHAR(1000),
    source VARCHAR(10) NOT NULL DEFAULT 'shop',
    public_token VARCHAR(64) NOT NULL,
    sale_id INTEGER REFERENCES public.sales (id),
    decided_at TIMESTAMP WITHOUT TIME ZONE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_quotes_number UNIQUE (merchant_id, number),
    CONSTRAINT uq_quotes_public_token UNIQUE (public_token)
);
CREATE INDEX IF NOT EXISTS ix_quotes_merchant_id ON public.quotes (merchant_id);
CREATE INDEX IF NOT EXISTS ix_quotes_shop_id ON public.quotes (shop_id);

CREATE TABLE IF NOT EXISTS public.appointments (
    id SERIAL PRIMARY KEY,
    merchant_id INTEGER NOT NULL REFERENCES public.merchants (id),
    shop_id INTEGER NOT NULL REFERENCES public.shops (id),
    kind VARCHAR(40) NOT NULL,
    product_id INTEGER REFERENCES public.products (id),
    quote_id INTEGER REFERENCES public.quotes (id),
    customer_id INTEGER REFERENCES public.customers (id),
    customer_name VARCHAR(100) NOT NULL,
    customer_phone VARCHAR(30),
    starts_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    duration_minutes INTEGER NOT NULL,
    place VARCHAR(10) NOT NULL DEFAULT 'shop',
    address VARCHAR(255),
    notes VARCHAR(500),
    status VARCHAR(20) NOT NULL DEFAULT 'confirmed',
    source VARCHAR(10) NOT NULL DEFAULT 'shop',
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_appointments_merchant_id ON public.appointments (merchant_id);
CREATE INDEX IF NOT EXISTS ix_appointments_shop_id ON public.appointments (shop_id);
CREATE INDEX IF NOT EXISTS ix_appointments_starts_at ON public.appointments (starts_at);
COMMIT;
