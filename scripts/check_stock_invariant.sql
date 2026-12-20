-- Contrôle en LECTURE SEULE : stock affiché = stock initial + somme des mouvements.
-- À lancer avant et après un déploiement.
-- `initial_declare` = 'oui' : le stock de départ est enregistré. Ces lignes doivent
--   être ABSENTES : une ligne est une vraie anomalie (opération sans trace).
-- `initial_declare` = 'non' : stock de départ jamais enregistré (Stock 360 le reconstruit).
--   L'écart vaut alors ce stock de départ reconstruit : il doit rester IDENTIQUE
--   d'un contrôle à l'autre, avant et après déploiement.
-- `ecart` > 0 : le stock affiché dépasse ce que le journal justifie (entrée sans trace).
-- `ecart` < 0 : le stock affiché est inférieur au journal (sortie sans trace).
-- Les mouvements de vente/achat sont rattachés à la boutique par la vente ou l'achat,
-- comme dans Stock 360.
SELECT
    si.merchant_id,
    si.shop_id,
    si.product_id,
    CASE WHEN si.initial_stock IS NULL THEN 'non' ELSE 'oui' END AS initial_declare,
    p.name                                        AS produit,
    COALESCE(si.initial_stock, 0)                 AS stock_initial,
    COALESCE(m.mouvements, 0)                     AS somme_journal,
    si.stock                                      AS stock_affiche,
    si.stock - (COALESCE(si.initial_stock, 0) + COALESCE(m.mouvements, 0)) AS ecart
FROM shop_inventories si
JOIN products p ON p.id = si.product_id
LEFT JOIN (
    SELECT t.shop_id, t.product_id, SUM(t.quantity) AS mouvements
    FROM (
        SELECT DISTINCT sm.id, sm.product_id, sm.quantity, so.shop_id
        FROM stock_movements sm
        JOIN shop_operations so
          ON so.merchant_id = sm.merchant_id
         AND (
                (so.entity_type = 'stock_movement' AND so.entity_id = sm.id)
             OR (sm.reference_type = 'sale'     AND so.entity_type = 'sale'     AND so.entity_id = sm.reference_id)
             OR (sm.reference_type = 'purchase' AND so.entity_type = 'purchase' AND so.entity_id = sm.reference_id)
         )
    ) t
    GROUP BY t.shop_id, t.product_id
) m ON m.shop_id = si.shop_id AND m.product_id = si.product_id
WHERE si.stock <> COALESCE(si.initial_stock, 0) + COALESCE(m.mouvements, 0)
ORDER BY (si.initial_stock IS NULL), ABS(si.stock - (COALESCE(si.initial_stock, 0) + COALESCE(m.mouvements, 0))) DESC, si.product_id;
