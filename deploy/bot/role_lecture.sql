-- Compte du bot : lecture des seules tables utiles. À lancer une fois, avec le compte propriétaire.
--   psql "$DATABASE_URL" -v mot_de_passe="..." -f deploy/bot/role_lecture.sql
-- Ne crée ni ne modifie aucune table. Pour retirer : DROP OWNED BY whatzabi_bot; DROP ROLE whatzabi_bot;
\set ON_ERROR_STOP on
BEGIN;
CREATE ROLE whatzabi_bot LOGIN PASSWORD :'mot_de_passe' NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 10;
ALTER ROLE whatzabi_bot SET default_transaction_read_only = on;
GRANT USAGE ON SCHEMA public TO whatzabi_bot;
GRANT SELECT ON merchants, shops, user_shop_memberships, user_phones,
    products, categories, shop_inventories, shop_operations, customers, suppliers,
    sales, sale_items, payments, purchases, supplier_payments, financial_entries,
    customer_refunds, sale_cancellations TO whatzabi_bot;
-- Pas l'empreinte des mots de passe.
GRANT SELECT (id, merchant_id, full_name, role, is_active, created_at) ON merchant_users TO whatzabi_bot;
-- Vente au détail : table présente seulement après la migration 020.
SELECT to_regclass('public.product_detail_links') IS NOT NULL AS detail \gset
\if :detail
GRANT SELECT ON product_detail_links TO whatzabi_bot;
\endif
COMMIT;
