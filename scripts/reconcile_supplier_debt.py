"""Rapprochement de suppliers.debt avec les achats (lot F, équivalent de C1).

Pour chaque fournisseur : dette attendue = somme des remaining_amount des
achats non annulés. Affiche les écarts ; n'écrit rien sans --apply.

Garde-fou : --database-name doit être égal au nom de base de DATABASE_URL.

    python scripts/reconcile_supplier_debt.py --database-name whatzabi
    python scripts/reconcile_supplier_debt.py --database-name whatzabi --apply
"""
import argparse
import os
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

QUERY = text("""
    SELECT c.id, c.merchant_id, c.name, COALESCE(c.debt, 0) AS debt,
           COALESCE((SELECT SUM(p.remaining_amount) FROM purchases p
                     WHERE p.supplier_id = c.id
                       AND COALESCE(p.status, '') <> 'cancelled'), 0) AS expected
    FROM suppliers c
    ORDER BY c.merchant_id, c.id
    FOR UPDATE OF c
""")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Rapprochement des dettes fournisseurs")
    parser.add_argument("--database-name", required=True,
                        help="Nom de la base visée (doit correspondre à DATABASE_URL)")
    parser.add_argument("--apply", action="store_true",
                        help="Corrige les dettes (sinon : simple constat)")
    args = parser.parse_args(argv)

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL absente", file=sys.stderr)
        return 2
    actual = make_url(url).database
    if actual != args.database_name:
        print(f"Garde-fou : --database-name={args.database_name!r} différent de la base "
              f"de DATABASE_URL {actual!r}. Abandon.", file=sys.stderr)
        return 2

    engine = create_engine(url)
    with engine.begin() as conn:
        rows = conn.execute(QUERY).all()
        gaps = [r for r in rows if int(r.debt) != int(r.expected)]
        for r in gaps:
            print(f"fournisseur {r.id} (marchand {r.merchant_id}, {r.name}) : "
                  f"dette={r.debt} attendue={r.expected} écart={int(r.expected) - int(r.debt)}")
        print(f"{len(rows)} fournisseur(s) examiné(s), {len(gaps)} écart(s).")
        if args.apply and gaps:
            for r in gaps:
                conn.execute(text("UPDATE suppliers SET debt = :d WHERE id = :i"),
                             {"d": int(r.expected), "i": r.id})
            print(f"{len(gaps)} dette(s) corrigée(s).")
        elif gaps:
            print("Aucune écriture (relancer avec --apply pour corriger).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
