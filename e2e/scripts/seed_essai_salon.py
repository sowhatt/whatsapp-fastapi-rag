"""Version d'essai : tables des métiers de service, puis un salon de coiffure inventé. Relançable.

Lancé après seed_essai. Refuse toute base dont le nom ne contient pas « recette ». Ne touche pas
au commerce d'essai existant ni à son mot de passe : le salon est un second compte (22990000010),
avec le même mot de passe d'essai.
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

PHONE = "22990000010"
SERVICES = (  # nom, prix, minutes, lieu, « à partir de », détails, fournitures
    ("Tresses avec mèches", 15000, 240, "both", False, {"audience": "Femme", "bring": "Rien, les mèches sont comprises"},
     [{"label": "Mèches", "amount": 3500, "uses": 1}, {"label": "Gel", "amount": 2000, "uses": 10}]),
    ("Coupe homme", 2000, 30, "shop", False, {"audience": "Homme"}, []),
    ("Coiffure de mariage", 25000, 180, "both", True, {"audience": "Femme"}, [{"label": "Accessoires", "amount": 3000, "uses": 1}]),
)
PRODUCTS = (("Huile de coco 250 ml", 1500, 2500, 12), ("Beurre de karité", 1000, 2000, 20))


def main() -> None:
    url = make_url(os.environ["DATABASE_URL"])
    if "recette" not in (url.database or ""):
        sys.exit("Refus : ce n'est pas une base de recette.")
    engine = create_engine(url)
    raw = engine.raw_connection()
    try:
        raw.driver_connection.autocommit = True  # la migration gère elle-même sa transaction
        for name in ("021_service_desk", "022_deliveries_and_alerts", "023_shop_locations", "024_customer_measures"):
            raw.driver_connection.execute(Path(f"migrations/{name}.sql").read_text(encoding="utf-8"))
    finally:
        raw.driver_connection.autocommit = False
        raw.close()
    print("Migrations 021 à 024 : appliquées.")

    from app.auth import hash_password
    with engine.begin() as c:
        if c.execute(text("SELECT 1 FROM merchants WHERE whatsapp_number = :p"), {"p": PHONE}).scalar():
            if inspect(engine).has_table("online_stores"):  # quartier inventé, pour voir la page complète
                c.execute(text("UPDATE online_stores SET address = 'Akpakpa (quartier d’essai)' "
                               "WHERE slug = 'salon-awa-essai' AND address IS NULL"))
            print("Salon : déjà présent, rien à faire.")
            return
        pw = hash_password(os.environ["RECETTE_PASSWORD"])
        mid = c.execute(text("INSERT INTO merchants (whatsapp_number, shop_name, business_type, country_code, password_hash, "
                             "subscription_status) VALUES (:p, 'Salon Awa (essai)', 'hairdressing', 'BJ', :pw, 'pilot') RETURNING id"),
                        {"p": PHONE, "pw": pw}).scalar_one()
        sid = c.execute(text("INSERT INTO shops (merchant_id, name, code, currency_code, business_timezone) VALUES "
                             "(:m, 'Salon Awa (essai)', 'SAL1', 'XOF', 'Africa/Porto-Novo') RETURNING id"), {"m": mid}).scalar_one()
        uid = c.execute(text("INSERT INTO merchant_users (merchant_id, full_name, role, password_hash) VALUES "
                             "(:m, 'Awa', 'OWNER', :pw) RETURNING id"), {"m": mid, "pw": pw}).scalar_one()
        c.execute(text("INSERT INTO user_phones (merchant_id, user_id, shop_id, phone_number) VALUES (:m, :u, :s, :p)"),
                  {"m": mid, "u": uid, "s": sid, "p": PHONE})
        c.execute(text("INSERT INTO user_shop_memberships (user_id, shop_id, role) VALUES (:u, :s, 'OWNER')"), {"u": uid, "s": sid})

    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        def call(method, path, data):
            r = client.request(method, path, json=data)
            if r.status_code >= 400:
                sys.exit(f"Salon : {path} -> {r.status_code} {r.text[:300]}")
            return r.json()

        token = call("POST", "/auth/login", {"whatsapp_number": PHONE, "password": os.environ["RECETTE_PASSWORD"]})
        client.headers["Authorization"] = "Bearer " + token["access_token"]
        call("PUT", "/pwa/service-desk/settings", {"hour_value": 1000, "open_days": [1, 2, 3, 4, 5, 6], "opens_at": "09:00",
                                                   "closes_at": "19:00", "capacity": 1, "online_booking": True})
        ids = [call("POST", "/pwa/services", {
            "name": name, "price": price, "duration_minutes": minutes, "hour_value": 1000, "place": place,
            "price_from": price_from, "details": details, "supplies": supplies})["id"]
            for name, price, minutes, place, price_from, details, supplies in SERVICES]
        for name, buy, sell, stock in PRODUCTS:
            ids.append(call("POST", "/pwa/products", {"name": name, "unit": "pièce", "purchase_price": buy, "price": sell,
                                                      "stock": stock, "threshold": 2})["id"])
        day = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1)
        day += timedelta(days=day.isoweekday() == 7)
        call("POST", "/pwa/agenda", {"kind": "Rendez-vous", "product_id": ids[0], "customer_name": "Mireille (essai)",
                                     "starts_at": day.isoformat(timespec="minutes"), "duration_minutes": 240, "place": "shop"})

    if inspect(engine).has_table("online_stores"):
        with engine.begin() as c:
            c.execute(text("INSERT INTO online_stores (merchant_id, slug, display_name, description, city) VALUES "
                           "(:m, 'salon-awa-essai', 'Salon Awa (essai)', 'Coiffure et soins. Salon inventé pour l’essai.', 'Cotonou')"), {"m": mid})
            for product_id, slug in zip(ids, ("tresses-avec-meches", "coupe-homme", "coiffure-de-mariage", "huile-de-coco", "beurre-de-karite")):
                c.execute(text("INSERT INTO online_product_publications (merchant_id, product_id, is_published, seo_slug, display_order, published_at) "
                               "VALUES (:m, :p, TRUE, :s, :o, NOW())"), {"m": mid, "p": product_id, "s": slug, "o": ids.index(product_id)})
    print(f"Salon prêt : commerce {mid}, prestations {ids[:3]}")


if __name__ == "__main__":
    main()
