"""Référencement progressif : la boutique pilote change, les autres restent identiques."""
import json
from html import escape
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.domains.online.internal.catalog_service import publish_product
from app.domains.online.internal.store_service import get_or_create_store, update_store
from app.domains.online.public import seo_content
from app.domains.online.public.html_storefront import render_store_page
from app.domains.online.public.html_vitrine import render_vitrine, render_vitrine_product
from app.domains.online.public.demo_credits import CREDITS
from app.models.merchant import Merchant
from app.models.product import Product
from app.online_main import app
from scripts.online_demo_seed import CATALOGUES, DEMO_SLUG, seed_demo

SEO, OLD = "boutique.example.com", "ancien.example.com"
REAL = "/shop/chez-awa"
DEMO = f"/shop/{DEMO_SLUG}"


@pytest.fixture()
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False)()
    merchant = Merchant(whatsapp_number="seo-real", shop_name="Chez Awa")
    db.add(merchant)
    db.commit()
    get_or_create_store(merchant_id=merchant.id, db=db)
    update_store(merchant_id=merchant.id, db=db, city="Parakou", address="Rue 12")
    product = Product(merchant_id=merchant.id, name="Savon", unit="Pièce", price=500, purchase_price=300,
                      stock=5, initial_stock=5, threshold=0)
    db.add(product)
    db.commit()
    publish_product(merchant_id=merchant.id, product_id=product.id, db=db)
    seed_demo(db)
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)  # sans « with » : le démarrage (PostgreSQL) n'est pas lancé
    app.dependency_overrides.clear()
    db.close()


@pytest.fixture()
def rollout(monkeypatch):
    monkeypatch.setenv("ONLINE_PUBLIC_BASE_URL", f"https://{OLD}")
    monkeypatch.setenv("ONLINE_SEO_BASE_URL", f"https://{SEO}")
    monkeypatch.setenv("ONLINE_SEO_SLUGS", DEMO_SLUG)
    monkeypatch.delenv("ONLINE_SEO_INDEXED_SLUGS", raising=False)
    return monkeypatch


def _get(client, path, host=OLD):
    response = client.get(path, headers={"host": host})
    assert response.status_code == 200
    return response


def _json_ld(html):
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))


def test_real_shop_is_byte_identical_with_rollout_on(client, monkeypatch):
    monkeypatch.setenv("ONLINE_PUBLIC_BASE_URL", f"https://{OLD}")
    before = [_get(client, path).text for path in (REAL, f"{REAL}/p/savon")]
    monkeypatch.setenv("ONLINE_SEO_BASE_URL", f"https://{SEO}")
    monkeypatch.setenv("ONLINE_SEO_SLUGS", DEMO_SLUG)
    for path, html in zip((REAL, f"{REAL}/p/savon"), before):
        response = _get(client, path)
        assert response.text == html
        assert "x-robots-tag" not in response.headers
        assert f"https://{OLD}{path}" in html


def test_everything_is_hidden_on_the_new_host_until_opened(client, rollout):
    for path in (REAL, f"{REAL}/p/savon", DEMO, f"{DEMO}/p/creme-lavante-cadum-500-ml"):
        assert "noindex" in _get(client, path, SEO).headers["x-robots-tag"]
    assert "noindex" in _get(client, DEMO).headers["x-robots-tag"]  # démo cachée aussi sur l'ancienne adresse
    assert "<loc>" not in _get(client, "/sitemap.xml", SEO).text
    old = _get(client, "/sitemap.xml").text
    assert REAL in old and DEMO not in old
    robots = _get(client, "/robots.txt", SEO).text
    assert "Allow: /shop/" in robots and f"https://{SEO}/sitemap.xml" in robots


def test_opening_one_shop_opens_only_that_one(client, rollout):
    rollout.setenv("ONLINE_SEO_INDEXED_SLUGS", f"{DEMO_SLUG},chez-awa")  # chez-awa n'est pas enrichie
    for path in (DEMO, f"{DEMO}/p/creme-lavante-cadum-500-ml"):
        assert "x-robots-tag" not in _get(client, path, SEO).headers
    assert "noindex" in _get(client, REAL, SEO).headers["x-robots-tag"]
    sitemap = _get(client, "/sitemap.xml", SEO).text
    assert f"https://{SEO}{DEMO}/p/creme-lavante-cadum-500-ml" in sitemap and REAL not in sitemap


def test_enriched_store_names_the_city(client, rollout):
    html = _get(client, DEMO, SEO).text
    assert "<title>Démo Whatzabi à Cotonou | Boutique en ligne</title>" in html
    data = _json_ld(html)
    assert data["address"] == {"@type": "PostalAddress", "streetAddress": "Marché Dantokpa",
                               "addressLocality": "Cotonou", "addressCountry": "BJ"}
    assert data["url"] == f"https://{SEO}{DEMO}"


def test_enriched_product_page(client, rollout):
    html = _get(client, f"{DEMO}/p/huile-tournesol-et-colza-fruit-d-or").text  # ancienne adresse, officielle = nouvelle
    assert f'<link rel="canonical" href="https://{SEO}{DEMO}/p/huile-tournesol-et-colza-fruit-d-or">' in html
    assert "<title>Huile tournesol et colza Fruit d&#x27;Or à Cotonou | Démo Whatzabi</title>" in html
    assert "3\u00a0200\u00a0FCFA" in html and "XOF</" not in html
    product, trail = _json_ld(html)["@graph"]
    assert product["offers"]["price"] == "3200" and product["category"] == "Épicerie"
    assert product["offers"]["seller"]["address"]["addressLocality"] == "Cotonou"
    assert product["image"] == [f"https://{SEO}/shop/assets/demo/{n}.jpg" for n in ("huile-tournesol", "huile-tournesol-main")]
    assert "Voir la photo 2" in html and "Prix pour 1 bouteille" in html and "Acheter maintenant" in html
    assert trail["itemListElement"][0]["item"] == f"https://{SEO}{DEMO}"
    assert "À la livraison ou au retrait" in html and f'{DEMO}/p/cafe-moulu-equateur-ethiquable' in html
    assert html.count("<h1>") == 1


STORE = {"slug": "awa", "display_name": "Awa", "currency": "XOF", "city": "Cotonou"}


def test_merchant_own_words_win_and_city_is_not_repeated():
    assert seo_content.store_title({**STORE, "seo_title": "Mon titre"}) == "Mon titre"
    assert seo_content.store_title({**STORE, "display_name": "Awa Cotonou"}) == "Awa Cotonou | Boutique en ligne"
    assert seo_content.product_title(STORE, {"name": "Riz", "seo_title": "Riz choisi"}) == "Riz choisi"
    assert seo_content.product_description(STORE, {"name": "Riz", "seo_description": "Mon texte"}) == "Mon texte"


def test_missing_information_is_omitted():
    bare = {"slug": "awa", "display_name": "Awa"}
    data = seo_content.store_json_ld(bare, url="https://x.test/shop/awa", base_url="https://x.test", description="d")
    assert not {"address", "telephone", "geo", "image"} & set(data)
    product = {"id": 1, "name": "Riz", "price": None, "available": True}
    graph = seo_content.product_json_ld(bare, product, url="u", store_url="s", base_url="b")["@graph"]
    assert "offers" not in graph[0]
    html = render_vitrine_product(store=bare, product=product, others=[], base_url="https://x.test")
    assert "None" not in html


def test_merchant_text_cannot_close_the_script_tag():
    hostile = {**STORE, "description": "</script><script>alert(1)</script>"}
    for html in (render_store_page(store=hostile, products=[], base_url="https://x.test"),
                 render_vitrine(store=hostile, products=[], categories=[], base_url="https://x.test")):
        assert "<script>alert(1)" not in html
        assert "alert(1)" in _json_ld(html)["description"]


def test_category_page_exists_only_for_enriched_shops(client, rollout):
    html = _get(client, f"{DEMO}/rayon/epicerie", SEO).text
    assert "<h1>Épicerie à Cotonou</h1>" in html and "Sucre complet" in html and "Cadum" not in html
    assert f'<link rel="canonical" href="https://{SEO}{DEMO}/rayon/epicerie">' in html
    assert "noindex" in _get(client, f"{DEMO}/rayon/epicerie").headers["x-robots-tag"]
    assert client.get(f"{DEMO}/rayon/inconnu").status_code == 404
    assert client.get(f"{REAL}/rayon/epicerie").status_code == 404
    rollout.setenv("ONLINE_SEO_INDEXED_SLUGS", DEMO_SLUG)
    assert f"https://{SEO}{DEMO}/rayon/epicerie" in _get(client, "/sitemap.xml", SEO).text


def test_vitrine_search_and_demo_images(client, rollout):
    html = _get(client, f"{DEMO}?q=sucre").text
    assert "1 produit pour « sucre »" in html and "Cadum" not in html
    assert "/rayon/boissons-chaudes" in html  # les rayons restent accessibles
    for catalogue in CATALOGUES.values():
        for name in {name for row in catalogue["products"] for name in row[7]}:
            assert _get(client, f"/shop/assets/demo/{name}.jpg").headers["content-type"] == "image/jpeg"
    assert client.get("/shop/assets/demo/autre.jpg").status_code == 404


def test_demo_with_brands_says_so_and_copies_no_pack_claim(client, rollout):
    html = _get(client, DEMO).text
    assert "prix et stocks fictifs" in html and "sans partenariat" in html and "Crédits photos" not in html
    for row in CATALOGUES["marques"]["products"]:
        assert not re.search(r"om[ée]ga|nutri|\bbio\b|équitable|absorbant|hydrat|sensible", f"{row[0]} {row[8]}", re.I)


def test_free_photos_credit_every_author(client, rollout):
    seed_demo(app.dependency_overrides[get_db](), catalogue="libres")
    html = _get(client, DEMO).text + _get(client, f"{DEMO}/p/riz-parfume-25-kg").text
    html += _get(client, f"{DEMO}/p/jus-de-bissap-1-l").text + _get(client, f"{DEMO}/p/pain-de-mie").text
    for author, url in CREDITS.values():
        assert escape(author, quote=True) in html and url in html
    assert {name for row in CATALOGUES["libres"]["products"] for name in row[7]} == set(CREDITS)


def test_bare_address_leads_to_the_site_only_on_the_new_host(client, rollout):
    get = lambda host: client.get("/", headers={"host": host}, follow_redirects=False)
    assert get(SEO).status_code == 404  # sans variable, rien ne change
    rollout.setenv("ONLINE_HOME_REDIRECT_URL", "https://www.example.com")
    assert (get(SEO).status_code, get(SEO).headers["location"]) == (302, "https://www.example.com")
    assert get(OLD).status_code == 404


def test_vitrine_without_photo_or_number_stays_clean():
    html = render_vitrine(store=STORE, products=[{"id": 1, "name": "Riz", "price": 100, "available": True, "seo_slug": "riz"}],
                          categories=[], base_url="https://x.test")
    assert "front no-photo" in html and "wa.me" not in html and "démonstration" not in html
    with_number = render_vitrine(store={**STORE, "contact_whatsapp": "+2290197000000"}, products=[], categories=[], base_url="https://x.test")
    assert "wa.me/2290197000000" in with_number and "wa-float" in with_number
