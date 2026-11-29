-- Whatzabi Online : numéro WhatsApp publié sur la vitrine (opt-in du commerçant).
-- Additive et idempotente. Le service Online l'applique aussi au démarrage (schema.py) ;
-- ce script permet de la passer à la main si le compte applicatif n'a pas le droit ALTER.
ALTER TABLE online_stores ADD COLUMN IF NOT EXISTS contact_whatsapp VARCHAR(20) NULL;
