"""Défauts relevés pendant la recette du 28 décembre 2026."""
from datetime import datetime, timedelta

import pytest

from app.domains.core.internal.stock_reservation_model import StockReservation
from app.domains.online.internal.catalog_models import OnlineProductPublication
from app.domains.online.internal.catalog_service import publish_product, search_online_catalog
from app.domains.online.internal.models import OnlineStore
from app.domains.online.internal.stock_policy import online_available_stock, stock_left_by_product
from app.domains.online.internal.store_service import get_or_create_store
from app.domains.online.public.html_order_tracking import render_order_tracking_page
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from tests.test_online_seo_rollout import client  # noqa: F401


@pytest.fixture()
def db(client):  # noqa: F811
    from app.db.session import get_db
    from app.online_main import app
    return app.dependency_overrides[get_db]()


def _shop(db):
    return db.query(OnlineStore).filter(OnlineStore.slug == "chez-awa").one()


def _product(db, merchant_id, name, stock=5):
    row = Product(merchant_id=merchant_id, name=name, unit="Pièce", price=500, purchase_price=300,
                  stock=stock, initial_stock=stock, threshold=0)
    db.add(row); db.commit()
    publish_product(merchant_id=merchant_id, product_id=row.id, db=db)
    return row


@pytest.mark.parametrize("path,status,phrase,back", [
    ("/shop/inconnue", 404, "Boutique introuvable", False),
    ("/shop/inconnue/p/x", 404, "Boutique introuvable", False),
    ("/shop/chez-awa/p/x", 404, "Produit introuvable", True),
    ("/shop/chez-awa/rayon/x", 404, "Rayon introuvable", True),
    ("/shop/chez-awa/order/WO-1", 422, "Retrouver votre commande", True),
    ("/shop/chez-awa/order/WO-1?phone=0197000000", 404, "Commande introuvable", True),
])
def test_adresses_fausses_donnent_une_page_lisible(client, path, status, phrase, back):  # noqa: F811
    response = client.get(path)
    assert response.status_code == status and response.headers["content-type"].startswith("text/html")
    assert phrase in response.text and '{"detail"' not in response.text
    assert ('href="/shop/chez-awa"' in response.text) is back
    assert "noindex" in response.headers["x-robots-tag"]


def test_page_erreur_echappe_adresse(client):  # noqa: F811
    assert "<script>alert" not in client.get("/shop/chez-awa/order/%3Cscript%3Ealert(1)").text
    assert client.get("/online/inconnue/orders/WO-1?phone=0197").headers["content-type"] == "application/json"


def test_recherche_sans_accent_ni_majuscule(db):
    merchant_id = _shop(db).merchant_id
    _product(db, merchant_id, "Crème Cœur d'Été")
    for words in ("creme", "CRÈME", "coeur ete", "été crème"):
        assert [p["name"] for p in search_online_catalog(merchant_id=merchant_id, query=words, db=db)] == ["Crème Cœur d'Été"]
    assert search_online_catalog(merchant_id=merchant_id, query="%", db=db) == []


def test_quantite_affichee_au_commercant_egale_quantite_vendable(db):
    store = _shop(db); merchant_id = store.merchant_id
    shop = Shop(merchant_id=merchant_id, name="Centre", code="C1", is_active=True)
    db.add(shop); db.commit()
    store.stock_buffer = 1
    now = datetime.utcnow()
    for n, (mode, daily, override) in enumerate([("tracked", None, None), ("tracked", None, 3), ("daily", 10, None), ("unlimited", None, None)]):
        product = _product(db, merchant_id, f"P{n}")
        db.add(ShopInventory(merchant_id=merchant_id, shop_id=shop.id, product_id=product.id, stock=20, initial_stock=20))
        pub = db.query(OnlineProductPublication).filter_by(product_id=product.id).one()
        pub.stock_mode, pub.daily_quantity, pub.stock_buffer_override = mode, daily, override
        for k, (status, ends) in enumerate([("active", 1), ("active", -1), ("consumed", 1), ("settled", 1), ("released", 1)]):
            db.add(StockReservation(merchant_id=merchant_id, product_id=product.id, quantity=k + 1, status=status,
                                    source_type="t", source_id=n * 10 + k, expires_at=now + timedelta(hours=ends)))
    db.commit()

    def same():
        left = stock_left_by_product(merchant_id=merchant_id, db=db)
        for product in db.query(Product).filter(Product.merchant_id == merchant_id):
            expected = online_available_stock(product=product, db=db)
            assert left[product.id] == (None if expected == 1_000_000 else expected), product.name
        return left
    assert set(same().values()) == {0, 15, 13, 1, None}
    db.add(Shop(merchant_id=merchant_id, name="Annexe", code="C2", is_active=True)); db.commit()
    same()  # plusieurs boutiques sans choix : rien n'est vendable


def test_nouvelle_presentation_seulement_pour_les_boutiques_ouvertes_apres_la_date(client, db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ONLINE_SEO_BASE_URL", "https://boutique.example.com")
    monkeypatch.setenv("ONLINE_NEW_LOOK_SINCE", "2026-12-29")
    store = _shop(db)
    store.created_at = datetime(2026, 12, 28, 23, 0); db.commit()
    old = client.get("/shop/chez-awa")
    assert 'class="vitrine"' not in old.text and "x-robots-tag" not in old.headers
    assert "/shop/chez-awa<" in client.get("/sitemap.xml").text
    store.created_at = datetime(2026, 12, 29); db.commit()
    for path in ("/shop/chez-awa", "/shop/chez-awa/p/savon"):
        new = client.get(path)
        assert 'class="vitrine"' in new.text and "noindex" in new.headers["x-robots-tag"]
        assert "boutique.example.com" not in new.text  # l'adresse dédiée n'est annoncée qu'aux boutiques choisies
    assert "/shop/chez-awa<" not in client.get("/sitemap.xml").text


def _tracking(**order):
    return render_order_tracking_page(
        store={"slug": "a", "display_name": "Awa", "contact_whatsapp": "+2290197000000", "city": "Cotonou"},
        order={"reference": "WO-1", "status": "pending", "status_label": "Reçue", "next_step": "Suite", "payment_status": "cash_on_delivery",
               "payment_status_label": "À la remise", "delivery_mode": "pickup", "delivery_amount": 0, "total": 1500, "currency": "FCFA",
               "created_at": "2026-12-28T10:00:00", "items": [{"name": "<b>Savon</b>", "quantity": 3, "line_total": 1500}], **order})


def test_suivi_montre_articles_adresse_et_contact():
    html = _tracking()
    assert "3 × &lt;b&gt;Savon" in html and "wa.me/2290197000000" in html and "Cotonou" in html
    delivery = _tracking(delivery_mode="delivery", delivery_address="Rue 12")
    assert "Rue 12" in delivery and "Frais de livraison non compris" in delivery


def test_suivi_commande_annulee_dit_quoi_faire():
    assert "Rien à payer" in _tracking(status="cancelled") and "ne sera pas préparée" in _tracking(status="cancelled")
    paid = _tracking(status="cancelled", payment_status="paid", payment_status_label="Payé")
    assert "remboursement" in paid and "rien à payer" not in paid.lower()
