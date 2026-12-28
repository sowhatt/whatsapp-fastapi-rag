"""Jeu de démonstration Online : une vitrine de test avec les trois modes de stock.

Ne touche JAMAIS à un commerçant réel : il ne crée / ne met à jour que le commerçant de
démonstration identifié par son numéro. Sans --apply, il n'écrit rien (aperçu).

    DATABASE_URL=... python -B -m scripts.online_demo_seed            # aperçu
    DATABASE_URL=... python -B -m scripts.online_demo_seed --apply    # écriture
"""
from __future__ import annotations

import argparse
import sys

from sqlalchemy.orm import Session

from app.domains.online.internal.catalog_models import OnlineProductImage
from app.domains.online.internal.catalog_service import add_product_image, publish_product, unpublish_product
from app.domains.online.internal.stock_settings import (
    update_product_stock_settings,
    update_store_stock_settings,
)
from app.domains.online.internal.store_service import get_or_create_store, update_store
from app.domains.online.public.seo_rollout import DEMO_SLUG
from app.models.category import Category
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory

DEMO_NUMBER = "+22900000099"
DEMO_SHOP_NAME = "Boutique démo Online"

# Produit : (nom, rayon, prix, stock Shop, mode, quantité du jour, unité, photos, description).
# « marques » : vraies photos prises en magasin ; noms et formats lus sur l'emballage, prix et
# stocks inventés. Les descriptions restent neutres : aucune promesse d'emballage n'est reprise.
# « libres » : première version, photos CC BY 2.0. Pour y revenir : --catalogue libres.
CATALOGUES = {
    "marques": {
        "description": "Épicerie, boissons chaudes et produits d'hygiène pour toute la maison, au même endroit.",
        "products": [
            ("Riz long parfumé Lotus 5 kg", "Épicerie", 7500, 11, "tracked", None, "Sac", ("riz-lotus",),
             "Riz long parfumé de Thaïlande, en sac de 5 kg avec poignée, pour les repas de la famille."),
            ("Sucre complet de canne Ethiquable 500 g", "Épicerie", 2500, 14, "tracked", None, "Sachet", ("sucre-canne",),
             "Sucre de canne complet du Pérou, en sachet de 500 g. Pour les boissons chaudes, les yaourts et la pâtisserie."),
            ("Huile tournesol et colza Fruit d'Or", "Épicerie", 3200, 2, "tracked", None, "Bouteille",
             ("huile-tournesol", "huile-tournesol-main"),
             "Huile de tournesol et de colza en bouteille, pour la friture, la cuisson et l'assaisonnement."),
            ("Café moulu Équateur Ethiquable", "Boissons chaudes", 3900, 9, "tracked", None, "Paquet", ("cafe-moulu",),
             "Café arabica moulu d'Équateur, torréfaction moyenne. Pour cafetière à filtre ou à piston."),
            ("Infusion citron gingembre Clipper, 20 sachets", "Boissons chaudes", 2800, 0, "daily", 10, "Boîte", ("infusion",),
             "Infusion au citron et au gingembre, en boîte de 20 sachets. À servir chaude ou bien fraîche."),
            ("Papier toilette Lotus Moltonel, 9 rouleaux", "Hygiène et maison", 4500, 20, "tracked", None, "Paquet",
             ("papier-toilette",), "Papier toilette en paquet de 9 rouleaux, pour la maison ou le bureau."),
            ("Crème lavante Cadum 500 ml", "Hygiène et maison", 3400, 0, "unlimited", None, "Flacon", ("creme-lavante",),
             "Crème lavante pour la douche, en flacon de 500 ml."),
        ],
    },
    "libres": {
        "description": "Épicerie du quotidien, boissons maison et couture sur mesure, au même endroit.",
        "products": [
            ("Riz parfumé 25 kg", "Épicerie", 19500, 12, "tracked", None, "Sac", ("riz", "riz-grains"),
             "Riz long grain parfumé en sac de 25 kg, pour la famille ou la revente. Grains légers qui ne collent pas."),
            ("Huile végétale 5 L", "Épicerie", 6500, 2, "tracked", None, "Bidon", ("huile",),  # dernières unités
             "Bidon de 5 litres d'huile végétale pour la friture et la cuisine de tous les jours."),
            ("Jus de bissap 1 L", "Boissons", 1500, 0, "daily", 20, "Bouteille", ("bissap", "bissap-2"),
             "Jus de bissap maison en bouteille de 1 litre, préparé le matin. À conserver au frais."),
            ("Pain de mie", "Épicerie", 800, 0, "daily", 40, "Paquet", ("pain", "pain-2"),
             "Pain de mie tranché, livré frais chaque matin. Idéal pour le petit déjeuner et les sandwichs."),
            ("Couture sur mesure", "Services", 15000, 0, "unlimited", None, "Pièce", ("couture",),
             "Robe, chemise ou ensemble cousu à vos mesures. Apportez votre tissu ; délai à confirmer avec l'atelier."),
        ],
    },
}
DEFAULT_CATALOGUE = "marques"


def seed_demo(db: Session, *, number: str = DEMO_NUMBER, catalogue: str = DEFAULT_CATALOGUE) -> dict:
    products = CATALOGUES[catalogue]["products"]
    merchant = db.query(Merchant).filter(Merchant.whatsapp_number == number).first()
    if merchant is not None and merchant.shop_name != DEMO_SHOP_NAME:
        raise ValueError(
            "Ce numéro appartient à un commerçant réel : la démo ne le modifie jamais."
        )
    if merchant is None:
        merchant = Merchant(whatsapp_number=number, shop_name=DEMO_SHOP_NAME)
        db.add(merchant)
        db.commit()
        db.refresh(merchant)

    shop = db.query(Shop).filter(Shop.merchant_id == merchant.id, Shop.code == "DEMO").first()
    if shop is None:
        shop = Shop(merchant_id=merchant.id, name="Boutique démo", code="DEMO")
        db.add(shop)
        db.commit()
        db.refresh(shop)

    categories = {}
    for name in sorted({row[1] for row in products}):
        category = db.query(Category).filter(
            Category.merchant_id == merchant.id, Category.name == name).first()
        if category is None:
            category = Category(merchant_id=merchant.id, name=name)
            db.add(category)
            db.commit()
            db.refresh(category)
        categories[name] = category.id

    store = get_or_create_store(
        merchant_id=merchant.id, db=db, slug=DEMO_SLUG, display_name="Démo Whatzabi")
    update_store(merchant_id=merchant.id, db=db, primary_color="#c2410c",
                 description=CATALOGUES[catalogue]["description"],
                 city="Cotonou", address="Marché Dantokpa")
    update_store_stock_settings(merchant_id=merchant.id, db=db, fulfilment_shop_id=shop.id)

    # Les autres produits de la démonstration sont retirés de la vitrine, jamais supprimés.
    names = {row[0] for row in products}
    for product in db.query(Product).filter(Product.merchant_id == merchant.id).all():
        if product.name not in names:
            unpublish_product(merchant_id=merchant.id, product_id=product.id, db=db)

    published = []
    for name, category, price, stock, mode, daily, unit, images, description in products:
        product = db.query(Product).filter(
            Product.merchant_id == merchant.id, Product.name == name).first()
        if product is None:
            product = Product(
                merchant_id=merchant.id, name=name, unit="Pièce", price=price,
                purchase_price=int(price * 0.7), stock=0, initial_stock=0, threshold=0,
                category_id=categories[category])
            db.add(product)
            db.commit()
            db.refresh(product)
        product.unit = unit
        db.commit()
        inventory = db.query(ShopInventory).filter(
            ShopInventory.shop_id == shop.id, ShopInventory.product_id == product.id).first()
        if inventory is None:
            db.add(ShopInventory(merchant_id=merchant.id, shop_id=shop.id,
                                 product_id=product.id, stock=stock))
            db.commit()
        publication = publish_product(
            merchant_id=merchant.id, product_id=product.id, db=db, description=description)
        publication.display_order = len(published)
        db.commit()
        wanted = [f"/shop/assets/demo/{image}.jpg" for image in images]
        current = db.query(OnlineProductImage).filter(
            OnlineProductImage.merchant_id == merchant.id, OnlineProductImage.product_id == product.id,
        ).order_by(OnlineProductImage.position, OnlineProductImage.id).all()
        # Une photo envoyée à la main n'est jamais remplacée.
        if all(row.image_url.startswith("/shop/assets/demo/") for row in current) and {
                row.image_url for row in current} != set(wanted):
            for row in current:
                db.delete(row)
            db.commit()
            for position, image in enumerate(wanted):
                add_product_image(merchant_id=merchant.id, product_id=product.id, db=db, is_primary=position == 0,
                                  image_url=image)
        update_product_stock_settings(
            merchant_id=merchant.id, product_id=product.id, db=db,
            stock_mode=mode, daily_quantity=daily)
        published.append(name)
    return {"merchant_id": merchant.id, "slug": store.slug, "products": published,
            "url_path": f"/shop/{store.slug}"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="écrit réellement en base")
    parser.add_argument("--number", default=DEMO_NUMBER)
    parser.add_argument("--catalogue", choices=sorted(CATALOGUES), default=DEFAULT_CATALOGUE)
    args = parser.parse_args(argv)
    print(f"Commerçant de démonstration : {args.number} ({DEMO_SHOP_NAME}), vitrine /shop/{DEMO_SLUG}")
    for name, category, price, stock, mode, daily, *_ in CATALOGUES[args.catalogue]["products"]:
        extra = f", {daily}/jour" if daily else (f", stock {stock}" if mode == "tracked" else "")
        print(f"  - {name} [{category}] {price} XOF, mode {mode}{extra}")
    if not args.apply:
        print("Aperçu seulement. Relancez avec --apply pour écrire.")
        return 0
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        try:
            result = seed_demo(db, number=args.number, catalogue=args.catalogue)
        except ValueError as exc:
            print(f"Refusé : {exc}", file=sys.stderr)
            return 2
    print(f"Écrit. Vitrine : {result['url_path']} (commerçant {result['merchant_id']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
