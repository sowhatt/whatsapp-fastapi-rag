# Bot WhatsApp en lecture seule

Le bot lit la base de l'application (stock, prix, chiffre d'affaires, dettes) et n'y écrit jamais.
Un commerçant est reconnu par le numéro WhatsApp de son compte dans l'application, avec les mêmes droits de rôle.

Mise en ligne, seulement après l'accord de Jo :

1. `creer_acces.py`, lancé avant chaque démarrage, crée le compte `whatzabi_bot` limité à la lecture quand `BOT_SETUP_URL`
   (compte propriétaire) est rempli. Mettre `BOT_SETUP_URL` à `retire` juste après (Railway ignore une valeur vide). À refaire une fois après la migration 020 (sac/kilo).
2. Nouveau service, même branche. Commande : `/app/.venv/bin/python -m uvicorn deploy.bot.runtime:app --host 0.0.0.0 --port $PORT`,
   avec le `RAILPACK_INSTALL_CMD` décrit dans `deploy/pilot/README.md`. Contrôle : `/health/db`.
3. Variables : `BOT_DB_PASSWORD`, `DATABASE_URL` (compte `whatzabi_bot`), `WHATSAPP_APP_SECRET` (secret de l'application Meta, absent de
   l'ancien bot), `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, et `OPENAI_API_KEY` pour les vocaux.
   Ne pas mettre `ADMIN_TOKEN` ni les secrets de connexion.
4. Dans Meta, remplacer l'adresse du webhook par `https://<service>/webhooks/whatsapp`. Retour arrière : remettre l'ancienne.

L'ancien bot utilise une autre base (projet Railway glistening-compassion) : ses données ne sont pas reprises.
