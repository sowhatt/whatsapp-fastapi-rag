#!/usr/bin/env bash
# Lance la recette complète (public + espace commerçant) sans jamais afficher ni stocker de secret.
# Usage : bash recette/lancer_recette.sh [options pytest, ex. --headed]
set -u
BASE="${RECETTE_BASE_URL:-https://whatzabi-online-staging-staging.up.railway.app}"
MERCHANT_ID="${RECETTE_MERCHANT_ID:-2}"
printf "ADMIN_TOKEN (saisie masquée) : "
read -rs TOKEN; echo
RESPONSE=$(curl -s -X POST "$BASE/online-admin/merchants/$MERCHANT_ID/login-link" -H "X-Admin-Token: $TOKEN")
unset TOKEN
LINK=$(printf '%s' "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('url',''))" 2>/dev/null)
if [ -z "$LINK" ]; then
  echo "Impossible d'obtenir le lien de connexion. Réponse du serveur : $RESPONSE"
  echo "(token incorrect ? boutique Online absente ?)"
  exit 1
fi
RECETTE_LOGIN_URL="$LINK" pytest recette -v "$@"
STATUS=$?
unset LINK RESPONSE
exit $STATUS
