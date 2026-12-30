"""Crée ou met à jour le compte `whatzabi_bot`, limité à la lecture. Relançable.

Lancé avant le démarrage du service. Sans BOT_SETUP_URL (compte propriétaire),
ne fait rien : mettre cette variable à « retire » dès que l'accès est créé
(Railway ignore une valeur vide).
Ne crée ni ne modifie aucune table. Tout ou rien (une seule transaction).
"""
import os
import sys

import psycopg
from psycopg import sql

ROLE = "whatzabi_bot"
TABLES = (
    "merchants", "shops", "user_shop_memberships", "user_phones", "products", "categories",
    "shop_inventories", "shop_operations", "customers", "suppliers", "sales", "sale_items",
    "payments", "purchases", "supplier_payments", "financial_entries", "customer_refunds",
    "sale_cancellations",
)
OPTIONAL = ("product_detail_links",)  # migration 020, vente au détail
USER_COLUMNS = ("id", "merchant_id", "full_name", "role", "is_active", "created_at")  # pas password_hash


def main() -> None:
    owner_url = os.getenv("BOT_SETUP_URL", "").strip()
    if not owner_url.startswith("postgres"):
        print("Accès du bot : rien à faire.")
        return
    password = os.environ["BOT_DB_PASSWORD"]
    if len(password) < 24:
        sys.exit("Refus : mot de passe trop court.")
    role = sql.Identifier(ROLE)
    with psycopg.connect(owner_url.replace("+psycopg", "")) as c:
        c.execute("SET LOCAL lock_timeout = '5s'")
        present = {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
        missing = (set(TABLES) | {"merchant_users"}) - present
        if missing:
            sys.exit(f"Refus : tables absentes {sorted(missing)}")
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone():
            c.execute(sql.SQL("CREATE ROLE {}").format(role))
        c.execute(sql.SQL(
            "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 20 PASSWORD {}"
        ).format(role, sql.Literal(password)))
        c.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
        c.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        for table in TABLES + tuple(t for t in OPTIONAL if t in present):
            c.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier(table), role))
        c.execute(sql.SQL("GRANT SELECT ({}) ON merchant_users TO {}").format(
            sql.SQL(", ").join(map(sql.Identifier, USER_COLUMNS)), role))
        writable = c.execute(
            "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r','p') "
            "AND (has_table_privilege(%(r)s, oid, 'INSERT') OR has_table_privilege(%(r)s, oid, 'UPDATE') "
            "OR has_table_privilege(%(r)s, oid, 'DELETE') OR has_table_privilege(%(r)s, oid, 'TRUNCATE'))",
            {"r": ROLE}).fetchone()[0]
        if writable:
            c.rollback()
            sys.exit(f"Refus : le compte pourrait écrire dans {writable} table(s).")
    print(f"Accès du bot prêt : lecture sur {len(TABLES) + 1} tables, écriture sur aucune.")


if __name__ == "__main__":
    main()
