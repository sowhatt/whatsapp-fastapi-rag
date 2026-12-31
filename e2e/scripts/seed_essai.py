"""Prépare la version d'essai : base NEUVE et séparée, produits inventés. Relançable.

Lancé avant le démarrage du service d'essai. Refuse toute base dont le nom ne
contient pas « recette » et ne modifie pas une base déjà remplie.

    DATABASE_URL=...whatzabi_recette_essai RECETTE_PASSWORD=... python -m e2e.scripts.seed_essai
"""
import os
import sys

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


def main() -> None:
    url = make_url(os.environ["DATABASE_URL"])
    if "recette" not in (url.database or ""):
        sys.exit("Refus : ce n'est pas une base de recette.")
    server = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as c:
        if not c.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}).scalar():
            c.execute(text(f'CREATE DATABASE "{url.database}"'))
    server.dispose()

    from app.db.recette import initialize_recette
    from e2e.scripts import seed_recette

    engine = create_engine(url)
    with engine.begin() as c:
        if not inspect(c).get_table_names(schema="public"):
            initialize_recette(c)
    seed_recette.main()
    with engine.connect() as c:
        if c.execute(text("SELECT count(*) FROM products")).scalar_one():
            print("Essai : produits déjà présents, rien à faire.")
            return

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        def post(path, data):
            r = client.post(path, json=data)
            if r.status_code >= 400:
                sys.exit(f"Essai : {path} -> {r.status_code} {r.text[:300]}")
            return r.json()

        token = post("/auth/login", {"whatsapp_number": seed_recette.OWNER_PHONE, "password": seed_recette.PASSWORD})
        client.headers["Authorization"] = "Bearer " + token["access_token"]
        ids = {}
        for name, unit, buy, sell, stock in (
            ("Riz parfumé", "sac", 20000, 22000, 6), ("Maïs", "sac", 12000, 14000, 4),
            ("Huile 1 litre", "bouteille", 1000, 1200, 24), ("Sucre", "paquet", 600, 700, 30),
            ("Lait concentré", "boîte", 450, 550, 48),
        ):
            ids[name] = post("/pwa/products", {"name": name, "unit": unit, "purchase_price": buy,
                                               "price": sell, "stock": stock, "threshold": 0})["id"]
        # Le riz est déjà relié ; le maïs reste à relier pendant l'essai.
        linked = post(f"/pwa/products/{ids['Riz parfumé']}/detail",
                      {"unit": "kg", "units_per_parent": 50, "price": 500, "half_price": 275})
        post("/pwa/customers", {"name": "Client Essai"})
        print("Essai prêt :", [(p["name"], p["sellable_stock"]) for p in linked])


if __name__ == "__main__":
    main()
    from e2e.scripts import seed_essai_couture, seed_essai_salon
    seed_essai_salon.main()
    seed_essai_couture.main()
