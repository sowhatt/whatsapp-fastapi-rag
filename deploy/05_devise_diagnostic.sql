-- LECTURE SEULE : où manque-t-il la devise ?
\echo '--- Boutiques : devise et pays'
SELECT s.id, s.name, s.currency_code, m.country_code
FROM shops s JOIN merchants m ON m.id = s.merchant_id ORDER BY s.id;
\echo '--- Opérations sans devise'
SELECT 'ventes' AS type, count(*) FILTER (WHERE currency_code IS NULL) AS sans_devise, count(*) AS total FROM sales
UNION ALL SELECT 'achats', count(*) FILTER (WHERE currency_code IS NULL), count(*) FROM purchases
UNION ALL SELECT 'dépenses/entrées', count(*) FILTER (WHERE currency_code IS NULL), count(*) FROM financial_entries;
