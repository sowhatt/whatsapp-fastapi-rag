"""Seed a NEW, independent recette database for the Playwright suite.

Never run against staging or the pilot. Refuses unless the database name
contains "recette".

Usage:
    DATABASE_URL=... python -m e2e.scripts.seed_recette
"""
import os
import sys

from sqlalchemy import create_engine, text

from app.auth import hash_password

PASSWORD = os.getenv("RECETTE_PASSWORD", "Recette2026!")
OWNER_PHONE = os.getenv("RECETTE_OWNER_PHONE", "22990000001")
SELLER_PHONE = os.getenv("RECETTE_SELLER_PHONE", "22990000002")


def main() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as c:
        db = c.execute(text("SELECT current_database()")).scalar_one()
        if "recette" not in db:
            sys.exit(f"Refus : la base '{db}' n'est pas une base de recette.")
        if c.execute(text("SELECT count(*) FROM merchants")).scalar_one():
            print("Déjà initialisée.")
            return
        pw = hash_password(PASSWORD)
        mid = c.execute(text(
            "INSERT INTO merchants (whatsapp_number, shop_name, business_type, country_code, "
            "password_hash, subscription_status) VALUES (:p, 'Boutique Recette', 'retail', 'BJ', :pw, 'pilot') "
            "RETURNING id"), {"p": OWNER_PHONE, "pw": pw}).scalar_one()
        sid = c.execute(text(
            "INSERT INTO shops (merchant_id, name, code, currency_code, business_timezone) "
            "VALUES (:m, 'Boutique Recette', 'REC1', 'XOF', 'Africa/Porto-Novo') RETURNING id"),
            {"m": mid}).scalar_one()
        for phone, name, role in ((OWNER_PHONE, "Propriétaire Recette", "OWNER"),
                                  (SELLER_PHONE, "Vendeur Recette", "SELLER")):
            uid = c.execute(text(
                "INSERT INTO merchant_users (merchant_id, full_name, role, password_hash) "
                "VALUES (:m, :n, :r, :pw) RETURNING id"), {"m": mid, "n": name, "r": role, "pw": pw}).scalar_one()
            c.execute(text("INSERT INTO user_phones (merchant_id, user_id, shop_id, phone_number) "
                           "VALUES (:m, :u, :s, :p)"), {"m": mid, "u": uid, "s": sid, "p": phone})
            c.execute(text("INSERT INTO user_shop_memberships (user_id, shop_id, role) VALUES (:u, :s, :r)"),
                      {"u": uid, "s": sid, "r": role})
        print(f"Recette initialisée : merchant={mid} shop={sid}")


if __name__ == "__main__":
    main()
