#!/usr/bin/env bash
# Recette Playwright locale de Whatzabi Shop, sur une base NEUVE et indépendante.
# Prérequis : PostgreSQL (>= 16) joignable, Python avec requirements.txt, Node 20+.
#
#   PGURL_ADMIN=postgresql://postgres@localhost:5432/postgres ./e2e/scripts/recette-locale.sh
#
# Ne touche jamais à la base pilote : la base créée s'appelle whatzabi_recette_<horodatage>.
set -euo pipefail
cd "$(dirname "$0")/../.."

PGURL_ADMIN="${PGURL_ADMIN:-postgresql://postgres@localhost:5432/postgres}"
PORT="${PORT:-8000}"
PY="${PYTHON:-python}"
DB="whatzabi_recette_$(date +%Y%m%d%H%M%S)"
BASE="${PGURL_ADMIN%/*}"

psql "$PGURL_ADMIN" -qc "CREATE DATABASE $DB"
export DATABASE_URL="postgresql+psycopg://${BASE#postgresql://}/$DB"
export PWA_JWT_SECRET="${PWA_JWT_SECRET:-recette-$(openssl rand -hex 16)}"
export ADMIN_JWT_SECRET="${ADMIN_JWT_SECRET:-recette-$(openssl rand -hex 16)}"
export OPENAI_API_KEY="${OPENAI_API_KEY:-sk-recette-factice}"
if [ -z "${VAPID_PUBLIC_KEY:-}" ]; then
  eval "$("$PY" deploy/generer_cles_push.py --env | sed 's/^/export /')"
fi

"$PY" -c "
import os
from sqlalchemy import create_engine
from app.db.recette import initialize_recette
with create_engine(os.environ['DATABASE_URL']).begin() as c: initialize_recette(c)
"
"$PY" -m e2e.scripts.seed_recette

"$PY" -m uvicorn app.main:app --port "$PORT" > /tmp/whatzabi-recette-api.log 2>&1 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do curl -sf "localhost:$PORT/health/db" >/dev/null && break; sleep 1; done

cd e2e
npm ci --silent
RECETTE_BASE_URL="http://localhost:$PORT" npx playwright test "$@" || STATUS=$?
echo "Rapport : e2e/rapport-recette/index.html  —  base utilisée : $DB"
exit "${STATUS:-0}"
