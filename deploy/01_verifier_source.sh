#!/usr/bin/env bash
# Vérifie que le dossier source RC1 correspond à la base des patches (e9128e3).
# Usage : ./deploy/01_verifier_source.sh /chemin/vers/source-rc1
set -euo pipefail
SRC="${1:?Indique le dossier source RC1}"
MANIFEST="$(cd "$(dirname "$0")" && pwd)/base-e9128e3.sha256"
cd "$SRC"
diff_count=0
while read -r sum path; do
  if [ ! -f "$path" ]; then echo "ABSENT    $path"; diff_count=$((diff_count+1)); continue; fi
  [ "$(sha256sum "$path" | cut -d' ' -f1)" = "$sum" ] || { echo "DIFFÉRENT $path"; diff_count=$((diff_count+1)); }
done < "$MANIFEST"
if [ "$diff_count" -eq 0 ]; then
  echo "OK : la source RC1 est identique à la base. Les patches 0001 à 0012 s'appliqueront sans conflit."
else
  echo "ATTENTION : $diff_count fichier(s) diffèrent de la base. Ne pas déployer : envoie la liste à Claude."
  exit 1
fi
