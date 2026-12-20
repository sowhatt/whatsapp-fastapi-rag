-- R1 « Moyens de paiement unifiés » : convertit les anciens codes de canal
-- vers les codes canoniques (cash, mobile_money, card, bank_transfer).
-- Idempotent : une 2e exécution ne modifie aucune ligne. Ne touche qu'aux
-- colonnes channel (jamais aux montants). Les valeurs inconnues restantes
-- sont listées en fin de script pour revue manuelle (aucune n'est inventée).
BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE TEMP TABLE _canal_alias(old text PRIMARY KEY, new text NOT NULL) ON COMMIT DROP;
INSERT INTO _canal_alias VALUES
  ('mtn_momo','mobile_money'), ('moov_money','mobile_money'), ('momo','mobile_money'),
  ('mtn','mobile_money'), ('moov','mobile_money'), ('flooz','mobile_money'),
  ('celtiis','mobile_money'), ('orange_money','mobile_money'), ('wave','mobile_money'),
  ('mobile money','mobile_money'),
  ('bank','bank_transfer'), ('banque','bank_transfer'), ('virement','bank_transfer'),
  ('especes','cash'), ('espèces','cash'), ('espece','cash'), ('espèce','cash'), ('liquide','cash'),
  ('carte','card'), ('cb','card');

UPDATE public.payments t SET channel = a.new FROM _canal_alias a
 WHERE lower(trim(t.channel)) = a.old;
UPDATE public.supplier_payments t SET channel = a.new FROM _canal_alias a
 WHERE lower(trim(t.channel)) = a.old;
UPDATE public.financial_entries t SET channel = a.new FROM _canal_alias a
 WHERE lower(trim(t.channel)) = a.old;
UPDATE public.customer_refunds t SET channel = a.new FROM _canal_alias a
 WHERE lower(trim(t.channel)) = a.old;

-- Variantes de casse/espaces des codes canoniques ("Cash", " card ").
UPDATE public.payments SET channel = lower(trim(channel))
 WHERE channel <> lower(trim(channel)) AND lower(trim(channel)) IN ('cash','mobile_money','card','bank_transfer');
UPDATE public.supplier_payments SET channel = lower(trim(channel))
 WHERE channel <> lower(trim(channel)) AND lower(trim(channel)) IN ('cash','mobile_money','card','bank_transfer');
UPDATE public.financial_entries SET channel = lower(trim(channel))
 WHERE channel <> lower(trim(channel)) AND lower(trim(channel)) IN ('cash','mobile_money','card','bank_transfer');
UPDATE public.customer_refunds SET channel = lower(trim(channel))
 WHERE channel <> lower(trim(channel)) AND lower(trim(channel)) IN ('cash','mobile_money','card','bank_transfer');

COMMIT;

-- Contrôle : canaux encore hors référentiel (à revoir manuellement).
SELECT 'payments' AS table_name, channel, count(*) FROM public.payments
 WHERE channel NOT IN ('cash','mobile_money','card','bank_transfer') GROUP BY channel
UNION ALL
SELECT 'supplier_payments', channel, count(*) FROM public.supplier_payments
 WHERE channel NOT IN ('cash','mobile_money','card','bank_transfer') GROUP BY channel
UNION ALL
SELECT 'financial_entries', channel, count(*) FROM public.financial_entries
 WHERE channel NOT IN ('cash','mobile_money','card','bank_transfer') GROUP BY channel
UNION ALL
SELECT 'customer_refunds', channel, count(*) FROM public.customer_refunds
 WHERE channel NOT IN ('cash','mobile_money','card','bank_transfer') GROUP BY channel;
