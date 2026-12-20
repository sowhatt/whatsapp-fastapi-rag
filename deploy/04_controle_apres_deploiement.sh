#!/usr/bin/env bash
# Contrôle rapide du staging après « railway up ».
# Usage : ./deploy/04_controle_apres_deploiement.sh https://<domaine-staging>
set -uo pipefail
BASE="${1:?URL du staging}"; KO=0
check() { local code; code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE$1"); 
  if [ "$code" = "200" ]; then echo "OK   $1"; else echo "KO   $1 ($code)"; KO=1; fi; }
check /health
check /health/db
for f in app.js styles.css sw.js calculator.js categories.js product-categories.js customer-statement.js onboarding.js unit-picker.js labels.js; do check "/auth/$f"; done
APP=$(curl -s "$BASE/auth/app.js"); SW=$(curl -s "$BASE/auth/sw.js")
if grep -q "lockProductFields" <<<"$APP"; then echo "OK   app.js est bien la nouvelle version (rôles)"; else echo "KO   app.js : ancienne version servie"; KO=1; fi
grep -q "v121-pays-20261217" <<<"$SW" && echo "OK   cache PWA v121" || { echo "KO   cache PWA : pas la v121"; KO=1; }
[ $KO -eq 0 ] && echo "Déploiement OK. Passe aux tests manuels sur téléphone." || { echo "Au moins un contrôle KO : voir la procédure de retour arrière."; exit 1; }
