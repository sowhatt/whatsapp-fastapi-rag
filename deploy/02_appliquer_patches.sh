#!/usr/bin/env bash
# Applique les patches 0001 à 0012 dans l'ordre, sur une copie git de la source RC1.
# Usage : ./deploy/02_appliquer_patches.sh /chemin/vers/source-rc1 /chemin/vers/dossier-patches
set -euo pipefail
SRC="${1:?Dossier source RC1}"; PATCHES="${2:?Dossier des patches}"
cd "$SRC"
[ -d .git ] || { git init -q && git add -A && git -c user.name=deploy -c user.email=deploy@local commit -qm "RC1 (base)"; }
git checkout -q -b deploy-$(date +%Y%m%d-%H%M) 2>/dev/null || true
for p in $(ls "$PATCHES"/00*.patch | sort); do
  echo "→ $(basename "$p")"
  git -c user.name=deploy -c user.email=deploy@local am -q --committer-date-is-author-date "$p" \
    || { echo "ÉCHEC sur $(basename "$p") : git am --abort puis contacte Claude."; exit 1; }
done
echo "OK : 12 patches appliqués."
