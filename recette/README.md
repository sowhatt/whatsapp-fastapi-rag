# Recette Playwright — Whatzabi Online

Installation (une fois, dans le venv) :

    pip install pytest playwright pytest-playwright
    playwright install chromium

Lancement :

    export RECETTE_BASE_URL=https://whatzabi-online-staging-staging.up.railway.app
    export RECETTE_SLUG=whatzabi-test-multi-shop
    pytest recette -v                       # public + sécurité
    RECETTE_LOGIN_URL="<lien de connexion>" pytest recette -v --headed   # + espace commerçant
    RECETTE_COMMANDE=1 pytest recette -v    # + une vraie commande de test (crée une commande !)

- Le lien de connexion commerçant est à usage unique : générez-en un neuf avant chaque recette.
  Ne le mettez jamais dans un fichier ni dans un chat.
- La recette modifie la description de la boutique de test et publie brièvement un numéro WhatsApp
  fictif, qu'elle retire à la fin. Elle ne clique jamais sur « Tout publier ».
- Les tests photo s'ignorent seuls tant que le bucket n'est pas configuré.
