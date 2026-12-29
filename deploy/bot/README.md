# Bot WhatsApp en lecture seule

Le bot lit la base de l'application (stock, prix, chiffre d'affaires, dettes) et n'y écrit jamais.
Un commerçant est reconnu par le numéro WhatsApp de son compte dans l'application, avec les mêmes droits de rôle.

Mise en ligne, seulement après l'accord de Jo :

1. Sur la base de l'application, lancer une fois `role_lecture.sql` : il crée un compte limité à la lecture.
   Après la migration 020 (sac/kilo), ajouter `GRANT SELECT ON product_detail_links TO whatzabi_bot;` si le compte existait déjà.
2. Nouveau service, même branche. Commande : `/app/.venv/bin/python -m uvicorn deploy.bot.runtime:app --host 0.0.0.0 --port $PORT`,
   avec le `RAILPACK_INSTALL_CMD` décrit dans `deploy/pilot/README.md`. Contrôle : `/health/db`.
3. Variables : `DATABASE_URL` (compte `whatzabi_bot`), `WHATSAPP_APP_SECRET` (secret de l'application Meta, absent de
   l'ancien bot), `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, et `OPENAI_API_KEY` pour les vocaux.
   Ne pas mettre `ADMIN_TOKEN` ni les secrets de connexion.
4. Dans Meta, remplacer l'adresse du webhook par `https://<service>/webhooks/whatsapp`. Retour arrière : remettre l'ancienne.

L'ancien bot utilise une autre base (projet Railway glistening-compassion) : ses données ne sont pas reprises.
