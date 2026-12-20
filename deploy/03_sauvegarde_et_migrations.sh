#!/usr/bin/env bash
# Sauvegarde la base pilote puis passe les migrations 006 à 010 (idempotentes).
# Usage : DATABASE_URL=postgresql://... ./deploy/03_sauvegarde_et_migrations.sh <nom_de_la_base>
#   (DATABASE_URL : URL publique de la base Railway, onglet Postgres > Connect)
set -euo pipefail
NAME="${1:?Nom exact de la base (garde-fou)}"
URL="${DATABASE_URL:?DATABASE_URL absente}"
PSQL_URL="${URL/postgresql+psycopg:/postgresql:}"
ACTUAL="$(psql "$PSQL_URL" -Atc 'SELECT current_database()')"
[ "$ACTUAL" = "$NAME" ] || { echo "Base connectée « $ACTUAL » ≠ « $NAME ». Abandon."; exit 1; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP="$ROOT/sauvegarde-$NAME-$(date +%Y%m%d-%H%M%S).dump"

echo "1/4 Sauvegarde → $BACKUP"
pg_dump "$PSQL_URL" -Fc -f "$BACKUP"
pg_restore -l "$BACKUP" >/dev/null && echo "    sauvegarde lisible ($(du -h "$BACKUP" | cut -f1))"

echo "2/4 Migrations"
# a) Étapes de la version du 17/11 (v71), jamais passées sur le pilote v66.
#    Idempotentes (« already_applied » si déjà faites). Exécutées avec le code
#    v71 (deploy/base-v71) car leur contrôle porte sur le schéma v71.
#    Ne jamais rejouer 005_pilot_quick_login.sql.
echo "  → 004_purchase_idempotency.sql"
psql "$PSQL_URL" -v ON_ERROR_STOP=1 -q -f "$ROOT/deploy/base-v71/migrations/004_purchase_idempotency.sql"
echo "  → étapes v71 (finance, paiements commerciaux, idempotence) en une transaction"
(cd "$ROOT/deploy/base-v71" && DATABASE_URL="$URL" python -m deploy.v71_etapes --expected-database "$NAME")
# b) Migrations des patches 0001-0012.
for m in 006 007 008 009 010 011 012 013; do
  f=$(ls "$ROOT"/migrations/${m}_*.sql)
  echo "  → $(basename "$f")"
  psql "$PSQL_URL" -v ON_ERROR_STOP=1 -q -f "$f"
done

echo "3/4 Contrôle du schéma par le nouveau code"
DATABASE_URL="$URL" python -c "
from sqlalchemy import create_engine
from app.db.compatibility import check_schema_compatibility
import os; check_schema_compatibility(create_engine(os.environ['DATABASE_URL'])); print('    schéma compatible')"

echo "4/4 Écarts de dettes (lecture seule, rien n'est modifié)"
DATABASE_URL="$URL" python scripts/reconcile_customer_debt.py --database-name "$NAME" || true
DATABASE_URL="$URL" python scripts/reconcile_supplier_debt.py --database-name "$NAME" || true
echo "OK : base prête. Garde la sauvegarde $BACKUP jusqu'à la fin de la semaine pilote."
