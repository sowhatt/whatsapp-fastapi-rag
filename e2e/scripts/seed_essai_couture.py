"""Version d'essai : un atelier de couture inventé (22990000011), avec quatre tenues à livrer. Relançable.

Lancé après seed_essai_salon, qui applique les migrations. Refuse toute base dont le nom ne
contient pas « recette ». Même mot de passe d'essai que les autres comptes.
"""
import os
import sys
from datetime import date, timedelta

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

PHONE = "22990000011"
NAME = "Atelier Bola (essai)"
ORDERS = (  # cliente ou client, vêtement, prix, livraison dans N jours, étape
    ("Rachelle (essai)", "Robe de cérémonie", 35000, -1, "fitting"),
    ("Firmin (essai)", "Costume trois pièces", 60000, 0, "ready"),
    ("Sèna (essai)", "Ensemble en wax", 18000, 3, "doing"),
    ("Prudence (essai)", "Boubou brodé", 25000, 12, None),
)


def main() -> None:
    url = make_url(os.environ["DATABASE_URL"])
    if "recette" not in (url.database or ""):
        sys.exit("Refus : ce n'est pas une base de recette.")
    from app.auth import hash_password
    with create_engine(url).begin() as c:
        if c.execute(text("SELECT 1 FROM merchants WHERE whatsapp_number = :p"), {"p": PHONE}).scalar():
            print("Atelier : déjà présent, rien à faire.")
            return
        ids = {"p": PHONE, "n": NAME, "pw": hash_password(os.environ["RECETTE_PASSWORD"])}
        ids["m"] = c.execute(text("INSERT INTO merchants (whatsapp_number, shop_name, business_type, country_code, password_hash, "
                                  "subscription_status) VALUES (:p, :n, 'tailoring', 'BJ', :pw, 'pilot') RETURNING id"), ids).scalar_one()
        ids["s"] = c.execute(text("INSERT INTO shops (merchant_id, name, code, currency_code, business_timezone) VALUES "
                                  "(:m, :n, 'COU1', 'XOF', 'Africa/Porto-Novo') RETURNING id"), ids).scalar_one()
        ids["u"] = c.execute(text("INSERT INTO merchant_users (merchant_id, full_name, role, password_hash) VALUES "
                                  "(:m, 'Bola', 'OWNER', :pw) RETURNING id"), ids).scalar_one()
        c.execute(text("INSERT INTO user_phones (merchant_id, user_id, shop_id, phone_number) VALUES (:m, :u, :s, :p)"), ids)
        c.execute(text("INSERT INTO user_shop_memberships (user_id, shop_id, role) VALUES (:u, :s, 'OWNER')"), ids)

    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        def call(path, data):
            r = client.post(path, json=data)
            if r.status_code >= 400:
                sys.exit(f"Atelier : {path} -> {r.status_code} {r.text[:300]}")
            return r.json()

        token = call("/auth/login", {"whatsapp_number": PHONE, "password": os.environ["RECETTE_PASSWORD"]})
        client.headers["Authorization"] = "Bearer " + token["access_token"]
        for customer, garment, price, days, stage in ORDERS:
            quote = call("/pwa/quotes", {"customer_name": customer, "items": [{"label": garment, "unit_price": price}], "deposit_amount": 0,
                                         "details": {"garment": garment, "delivery_date": (date.today() + timedelta(days=days)).isoformat()}})
            call(f"/pwa/quotes/{quote['id']}/status", {"status": "accepted"})
            if stage:
                call(f"/pwa/quotes/{quote['id']}/progress", {"stage": stage})
    print(f"Atelier prêt : commerce {ids['m']}, {len(ORDERS)} commandes")


if __name__ == "__main__":
    main()
