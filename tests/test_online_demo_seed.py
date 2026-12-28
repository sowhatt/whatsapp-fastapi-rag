"""Jeu de démonstration Online : idempotent, protège les commerçants réels."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.domains.online.internal.stock_policy import online_available_stock, resolve_stock_policy
from app.domains.online.public.storefront import read_public_catalog
from app.models.merchant import Merchant
from app.models.product import Product
from scripts.online_demo_seed import DEMO_NUMBER, DEMO_SLUG, seed_demo


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    yield session
    session.close()


def test_seed_publie_une_vitrine_avec_les_trois_modes(db):
    result = seed_demo(db)
    assert result["slug"] == DEMO_SLUG and len(result["products"]) == 6
    catalog = read_public_catalog(slug=DEMO_SLUG, db=db)
    states = {p["name"]: p["availability"] for p in catalog["products"]}
    assert states["Sucre complet de canne Ethiquable 500 g"] == "in_stock"
    assert states["Huile tournesol et colza Fruit d'Or"] == "low_stock"        # 2 unités, seuil 2
    assert states["Infusion citron gingembre Clipper, 20 sachets"] == "in_stock"  # quantité du jour
    assert states["Crème lavante Cadum 500 ml"] == "in_stock"  # sur commande
    assert {p["category"] for p in catalog["products"]} == {"Épicerie", "Boissons chaudes", "Hygiène et maison"}


def test_seed_est_idempotent(db):
    first = seed_demo(db)
    second = seed_demo(db)
    assert first == second
    assert db.query(Product).count() == 6 and db.query(Merchant).count() == 1


def test_seed_refuse_un_commercant_reel(db):
    db.add(Merchant(whatsapp_number=DEMO_NUMBER, shop_name="Chez Awa"))
    db.commit()
    with pytest.raises(ValueError, match="commerçant réel"):
        seed_demo(db)
    assert db.query(Product).count() == 0


def test_apercu_sans_apply_n_ecrit_rien(capsys):
    from scripts.online_demo_seed import main
    assert main([]) == 0
    assert "Aperçu seulement" in capsys.readouterr().out


def test_seed_remplace_les_anciennes_images_mais_pas_une_vraie_photo(db):
    from app.domains.online.internal.catalog_models import OnlineProductImage
    seed_demo(db, catalogue="libres")
    riz, pain = (db.query(Product).filter(Product.name == name).one() for name in ("Riz parfumé 25 kg", "Pain de mie"))
    db.query(OnlineProductImage).delete()
    db.add(OnlineProductImage(merchant_id=riz.merchant_id, product_id=riz.id, image_url="/shop/assets/demo/riz.svg", is_primary=True))
    db.add(OnlineProductImage(merchant_id=pain.merchant_id, product_id=pain.id, image_url="/shop/media/vraie.jpg", is_primary=True))
    db.commit()
    seed_demo(db, catalogue="libres")
    urls = lambda product: [row.image_url for row in db.query(OnlineProductImage).filter_by(product_id=product.id).order_by(OnlineProductImage.id)]
    assert urls(riz) == ["/shop/assets/demo/riz.jpg", "/shop/assets/demo/riz-grains.jpg"]
    assert urls(pain) == ["/shop/media/vraie.jpg"]


def test_changer_de_catalogue_est_reversible_et_ne_touche_que_la_demo(db):
    from app.domains.online.internal.catalog_service import publish_product
    from app.domains.online.internal.store_service import get_or_create_store
    real = Merchant(whatsapp_number="reel", shop_name="Chez Awa")
    db.add(real)
    db.commit()
    get_or_create_store(merchant_id=real.id, db=db, slug="chez-awa")
    savon = Product(merchant_id=real.id, name="Savon", unit="Pièce", price=500, purchase_price=300, stock=5, initial_stock=5, threshold=0)
    db.add(savon)
    db.commit()
    publish_product(merchant_id=real.id, product_id=savon.id, db=db)
    names = lambda slug: {p["name"] for p in read_public_catalog(slug=slug, db=db)["products"]}
    for catalogue in ("libres", "marques", "libres"):
        assert set(seed_demo(db, catalogue=catalogue)["products"]) == names(DEMO_SLUG)
    assert "Riz parfumé 25 kg" in names(DEMO_SLUG)
    assert names("chez-awa") == {"Savon"}
