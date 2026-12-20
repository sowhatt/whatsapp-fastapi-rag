-- Donne une devise aux boutiques qui n'en ont pas (FCFA, ou EUR pour la France),
-- puis aux ventes / achats / dépenses déjà enregistrés SANS devise, selon leur boutique.
-- Ne touche à aucune opération qui a déjà une devise. Aucun montant n'est converti.
BEGIN;
UPDATE shops s SET currency_code = CASE WHEN UPPER(COALESCE(m.country_code,'BJ'))='FR' THEN 'EUR' ELSE 'XOF' END
  FROM merchants m WHERE m.id = s.merchant_id AND s.currency_code IS NULL;
UPDATE sales x SET currency_code = s.currency_code FROM shop_operations o JOIN shops s ON s.id = o.shop_id
  WHERE o.entity_type = 'sale' AND o.entity_id = x.id AND x.currency_code IS NULL;
UPDATE purchases x SET currency_code = s.currency_code FROM shop_operations o JOIN shops s ON s.id = o.shop_id
  WHERE o.entity_type = 'purchase' AND o.entity_id = x.id AND x.currency_code IS NULL;
UPDATE financial_entries x SET currency_code = s.currency_code FROM shop_operations o JOIN shops s ON s.id = o.shop_id
  WHERE o.entity_type = 'financial_entry' AND o.entity_id = x.id AND x.currency_code IS NULL;
\echo '--- Restent sans devise (doit être 0 partout, sinon on ne valide pas) :'
SELECT 'ventes' AS type, count(*) FILTER (WHERE currency_code IS NULL) AS restantes FROM sales
UNION ALL SELECT 'achats', count(*) FILTER (WHERE currency_code IS NULL) FROM purchases
UNION ALL SELECT 'dépenses/entrées', count(*) FILTER (WHERE currency_code IS NULL) FROM financial_entries
UNION ALL SELECT 'boutiques', count(*) FILTER (WHERE currency_code IS NULL) FROM shops;
COMMIT;
