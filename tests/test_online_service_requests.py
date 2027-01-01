"""Prestations du Shop en ligne : réserver un créneau, demander un devis, jamais de panier."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.domains.core.public import service_desk as desk
from app.domains.online.internal.catalog_service import publish_product
from app.domains.online.internal.stock_policy import online_available_stock, stock_left_by_product
from app.domains.online.internal.stock_settings import read_stock_settings
from app.domains.online.internal.store_service import get_or_create_store
from app.domains.online.public import service_requests as requests
from app.domains.online.public.cart import create_cart, set_cart_item
from app.domains.online.public.storefront import read_public_catalog, read_public_product
from app.models.merchant import Merchant
from app.models.product import Product
from app.models.shop import Shop
from app.shared.outbox.model import OutboxEvent


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    yield session
    session.close()


NOW = datetime(2027, 1, 4, 8, 0)  # un lundi
TABLES = """
CREATE TABLE service_sheets (id INTEGER PRIMARY KEY, merchant_id INTEGER, product_id INTEGER UNIQUE, trade TEXT,
  duration_minutes INTEGER, place TEXT, price_from BOOLEAN, is_quote_line BOOLEAN, details JSON);
CREATE TABLE service_settings (id INTEGER PRIMARY KEY, merchant_id INTEGER, shop_id INTEGER UNIQUE, open_days TEXT,
  opens_at INTEGER, closes_at INTEGER, capacity INTEGER, online_booking BOOLEAN);
CREATE TABLE appointments (id INTEGER PRIMARY KEY, merchant_id INTEGER, shop_id INTEGER, kind TEXT, product_id INTEGER,
  customer_name TEXT, customer_phone TEXT, starts_at DATETIME, duration_minutes INTEGER, place TEXT, address TEXT,
  notes TEXT, status TEXT, source TEXT, created_at DATETIME);
CREATE TABLE quotes (id INTEGER PRIMARY KEY, merchant_id INTEGER, shop_id INTEGER, number INTEGER, trade TEXT,
  customer_name TEXT, customer_phone TEXT, details JSON, items JSON, total_amount INTEGER, deposit_amount INTEGER,
  currency_code TEXT, status TEXT, notes TEXT, source TEXT, public_token TEXT, created_at DATETIME,
  UNIQUE (merchant_id, number))"""


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(desk, "shop_now", lambda **_: NOW)


def salon(db, *, trade="hairdressing", business=None, minutes=90, place="shop", price_from=False, tables=True,
          quote_line=False, **hours):
    merchant = Merchant(whatsapp_number=f"salon-{trade}-{business}", shop_name="Chez Awa", business_type=business or trade)
    db.add(merchant); db.commit()
    shop = Shop(merchant_id=merchant.id, name="Salon", code="A")
    product = Product(merchant_id=merchant.id, name="Tresses", unit="prestation", price=15000, purchase_price=4000, stock=0, threshold=0)
    db.add_all([shop, product]); db.commit()
    if tables:
        for statement in TABLES.split(";"):
            db.execute(text(statement))
        db.execute(insert(desk.sheets).values(merchant_id=merchant.id, product_id=product.id, trade=trade, details={},
                                             duration_minutes=minutes, place=place, price_from=price_from, is_quote_line=quote_line))
        if hours:
            db.execute(insert(desk.settings).values(merchant_id=merchant.id, shop_id=shop.id, **{
                "open_days": "123456", "opens_at": 540, "closes_at": 1140, "capacity": 1, "online_booking": True, **hours}))
        db.commit()
    store = get_or_create_store(merchant_id=merchant.id, db=db)
    if not quote_line:
        publish_product(merchant_id=merchant.id, product_id=product.id, db=db)
    return merchant, shop, product, store


def book(db, store, product, when="2027-01-05T10:00", phone="0197000000", **extra):
    return requests.request_appointment(slug=store.slug, product_id=product.id, starts_at=datetime.fromisoformat(when),
                                        customer_name=" Afi  K. ", customer_phone=phone, db=db, **extra)


def test_une_prestation_est_disponible_sans_stock_et_hors_du_panier(db):
    merchant, _, product, store = salon(db)
    assert online_available_stock(product=product, db=db) > 1000
    assert stock_left_by_product(merchant_id=merchant.id, db=db) == {product.id: None}
    card = read_public_catalog(slug=store.slug, db=db)["products"][0]
    assert card["available"] and card["service"]["duration_minutes"] == 90
    cart = create_cart(slug=store.slug, db=db)
    with pytest.raises(ValueError, match="panier"):
        set_cart_item(slug=store.slug, token=cart["token"], product_id=product.id, quantity=1, db=db)


def test_sans_les_tables_du_shop_tout_marche_comme_avant(db):
    _, _, product, store = salon(db, tables=False)
    page = read_public_product(slug=store.slug, product_id=product.id, db=db)
    assert page["service"] is None and page["available"] is False
    assert requests.read_free_days(slug=store.slug, product_id=product.id, db=db) is None


def test_reserver_occupe_le_creneau_et_previent_le_commercant(db):
    merchant, shop, product, store = salon(db)
    days = requests.read_free_days(slug=store.slug, product_id=product.id, db=db)["days"]
    assert days[0]["label"] == "Aujourd’hui" and days[1]["label"] == "Demain"
    assert "10:00" in days[1]["slots"] and "17:30" == days[1]["slots"][-1]
    assert all(datetime.fromisoformat(d["date"]).isoweekday() != 7 for d in days)

    result = book(db, store, product, notes="cheveux longs")
    assert result["when"] == "mar. 5 janv. à 10:00"
    row = db.execute(select(desk.appointments)).one()
    assert (row.status, row.source, row.shop_id, row.duration_minutes) == ("requested", "online", shop.id, 90)
    assert (row.customer_name, row.customer_phone, row.starts_at) == ("Afi K.", "+2290197000000", datetime(2027, 1, 5, 10))
    event = db.query(OutboxEvent).one()
    assert event.payload["data"]["title"] == "Demande de rendez-vous" and "Afi K." in event.payload["data"]["message"]

    slots = requests.read_free_days(slug=store.slug, product_id=product.id, db=db)["days"][1]["slots"]
    assert "10:00" not in slots and "11:00" not in slots and "11:30" in slots and "09:00" not in slots
    with pytest.raises(requests.SlotTaken):
        book(db, store, product, phone="0196000000", when="2027-01-05T10:30")


def test_la_meme_demande_renvoyee_ne_compte_qu_une_fois(db):
    _, _, product, store = salon(db)
    assert book(db, store, product) == book(db, store, product)
    assert len(db.execute(select(desk.appointments)).all()) == 1


@pytest.mark.parametrize("when", ["2027-01-10T10:00", "2027-01-04T07:00", "2027-01-05T10:10", "2027-01-05T18:30", "2027-06-01T10:00"])
def test_un_horaire_impossible_est_refuse(db, when):
    _, _, product, store = salon(db)
    with pytest.raises(requests.SlotTaken):
        book(db, store, product, when=when)
    assert not db.execute(select(desk.appointments)).all()


def test_un_numero_ne_bloque_pas_tout_l_agenda(db):
    _, _, product, store = salon(db)
    for hour in ("09:00", "11:00", "13:00"):
        book(db, store, product, when=f"2027-01-05T{hour}")
    with pytest.raises(ValueError, match="plusieurs demandes"):
        book(db, store, product, when="2027-01-05T15:00")


def test_a_domicile_il_faut_une_adresse(db):
    _, _, product, store = salon(db, place="both")
    with pytest.raises(ValueError, match="lieu"):
        book(db, store, product)
    with pytest.raises(ValueError, match="adresse"):
        book(db, store, product, place="home")
    book(db, store, product, place="home", address="Fidjrossè, près de la pharmacie")
    assert db.execute(select(desk.appointments.c.address)).scalar() == "Fidjrossè, près de la pharmacie"


def test_la_couture_reserve_la_prise_de_mesures_pas_toute_la_confection(db):
    _, _, product, store = salon(db, trade="tailoring", minutes=480, price_from=True)
    book(db, store, product)
    row = db.execute(select(desk.appointments)).one()
    assert (row.kind, row.duration_minutes) == ("Prise de mesures", 60)


def test_reservation_en_ligne_coupee_le_devis_reste(db):
    _, _, product, store = salon(db, online_booking=False)
    page = read_public_product(slug=store.slug, product_id=product.id, db=db)["service"]
    assert (page["booking"], page["quote"]) == (False, True)
    with pytest.raises(ValueError, match="rendez-vous en ligne"):
        book(db, store, product)


def test_une_superette_n_a_ni_agenda_ni_devis(db):
    _, _, product, store = salon(db, trade="other_service", business="grocery")
    page = read_public_product(slug=store.slug, product_id=product.id, db=db)["service"]
    assert (page["booking"], page["quote"]) == (False, False)
    with pytest.raises(ValueError):
        book(db, store, product)


def test_demander_un_devis_avec_les_champs_du_metier(db):
    merchant, shop, product, store = salon(db, trade="plumbing", price_from=True, place="home")
    page = read_public_product(slug=store.slug, product_id=product.id, db=db)["service"]
    assert [f["key"] for f in page["quote_fields"]] == ["problem", "address", "urgency"]
    ask = dict(slug=store.slug, product_id=product.id, customer_name="Koffi", customer_phone="0197000000", db=db)
    with pytest.raises(ValueError, match="Décrivez"):
        requests.request_quote(details={}, **ask)
    with pytest.raises(ValueError, match="liste"):
        requests.request_quote(details={"urgency": "hier"}, **ask)
    for _ in range(2):  # renvoyée deux fois : un seul devis
        requests.request_quote(details={"problem": "Fuite sous l’évier", "inconnu": "x"}, **ask)
    requests.request_quote(details={"problem": "Chasse d’eau"}, **ask)
    rows = db.execute(select(desk.quotes).order_by(desk.quotes.c.number)).all()
    assert [r.number for r in rows] == [1, 2]
    assert (rows[0].status, rows[0].source, rows[0].details, rows[0].items) == ("requested", "online", {"problem": "Fuite sous l’évier"}, [])
    assert rows[0].public_token != rows[1].public_token and "Tresses" in rows[0].notes


def test_l_article_interne_des_devis_ne_se_publie_pas(db):
    merchant, _, product, _ = salon(db, quote_line=True)
    assert read_stock_settings(merchant_id=merchant.id, db=db)["products"] == []
    with pytest.raises(ValueError, match="devis"):
        publish_product(merchant_id=merchant.id, product_id=product.id, db=db)


@pytest.mark.parametrize("new_look", [True, False])
def test_la_page_propose_de_reserver_et_non_d_acheter(db, monkeypatch, new_look):
    from app.online_main import app
    monkeypatch.setenv("ONLINE_NEW_LOOK_SINCE", "2020-01-01" if new_look else "2099-01-01")
    _, _, product, store = salon(db, place="both", price_from=True)
    app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(app)
        page = client.get(f"/shop/{store.slug}/p/tresses").text
        assert "Réserver" in page and "Demander un devis" in page and "À partir de 15" in page and "1 h 30" in page
        assert "Au salon ou à domicile" in page and "Longueur des cheveux" in page
        assert "Ajouter au panier" not in page and "Quantité" not in page and '"Service"' in page
        home = client.get(f"/shop/{store.slug}").text
        assert "service-link" in home and "add-to-cart" not in home
        base = f"/online/{store.slug}/services/{product.id}"
        assert client.get(base + "/slots").json()["days"]
        body = {"starts_at": "2027-01-05T10:00", "customer_name": "Afi", "customer_phone": "0197000000", "place": "shop"}
        assert client.post(base + "/appointments", json=body).status_code == 201
        assert client.post(base + "/appointments", json={**body, "customer_phone": "0196000000"}).status_code == 409
        bad = client.post(base + "/appointments", json={**body, "customer_phone": "12"})
        assert bad.status_code == 400 and "téléphone" in bad.json()["detail"]
        assert client.post(base + "/quotes", json={"customer_name": "Afi", "customer_phone": "0197000000",
                                                  "details": {"style": "Mariage", "people": "3"}}).status_code == 201
        for asset in ("services.css", "services.js"):
            assert client.get(f"/shop/assets/{asset}").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_l_agenda_calcule_pareil_que_la_caisse():
    from app.services.agenda_slots import free_slots
    day = NOW.date() + timedelta(days=1)
    busy = [(datetime.combine(day, datetime.min.time()).replace(hour=10), 60)]
    hours = dict(open_days="2", opens_at=540, closes_at=720, now=NOW)
    assert free_slots(day, 60, busy, capacity=1, **hours) == ["09:00", "11:00"]
    assert free_slots(day, 60, busy, capacity=2, **hours) == ["09:00", "09:30", "10:00", "10:30", "11:00"]


def test_l_heure_est_celle_de_la_boutique(db, monkeypatch):
    monkeypatch.undo()
    _, shop, _, _ = salon(db)
    db.execute(text("ALTER TABLE shops ADD COLUMN business_timezone TEXT"))
    db.execute(text("UPDATE shops SET business_timezone='Africa/Porto-Novo'"))
    late = desk.shop_now(shop_id=shop.id, db=db) - datetime.utcnow()
    assert timedelta(minutes=59) < late <= timedelta(minutes=60)


# ---------- Page du salon : agenda visible, référencement ----------


def _page(db, monkeypatch, path, look="2020-01-01"):
    from app.online_main import app
    monkeypatch.setenv("ONLINE_NEW_LOOK_SINCE", look)
    app.dependency_overrides[get_db] = lambda: db
    try:
        return TestClient(app).get(path)
    finally:
        app.dependency_overrides.clear()


def _json_ld(html):
    import json, re
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))


def test_la_page_du_salon_montre_l_agenda_sans_rien_dire_des_autres_clientes(db, monkeypatch):
    _, _, product, store = salon(db, place="both", open_days="123456")
    book(db, store, product, place="shop")
    db.execute(text("UPDATE appointments SET customer_name='Secret Client', notes='allergie'"))
    page = _page(db, monkeypatch, f"/shop/{store.slug}").text
    assert 'id="prestation-choisie"' in page and "Prendre rendez-vous" in page and 'href="#prestation"' in page
    assert f'<option value="{product.id}" data-place="both" data-info="1 h 30 · 15\u00a0000\u00a0FCFA">Tresses' in page
    assert "/p/tresses#rdv" in page and "Réserver" in page
    slots = _page(db, monkeypatch, f"/online/{store.slug}/services/{product.id}/slots").text
    for private in ("Secret", "allergie", "197000000"):
        assert private not in page and private not in slots
    # Recherche : la liste seule, sans l'agenda.
    assert 'id="prestation-choisie"' not in _page(db, monkeypatch, f"/shop/{store.slug}?q=tresses").text


def test_reservation_coupee_pas_d_agenda_sur_la_page(db, monkeypatch):
    _, _, _, store = salon(db, online_booking=False)
    page = _page(db, monkeypatch, f"/shop/{store.slug}")
    assert page.status_code == 200 and 'id="prestation-choisie"' not in page.text
    assert "potentialAction" not in page.text and "Lundi au samedi, 9 h à 19 h" in page.text


def test_le_referencement_dit_le_metier_la_ville_les_horaires_et_les_prix(db, monkeypatch):
    _, _, _, store = salon(db, open_days="23456", closes_at=1110)
    store.city, store.address = "Cotonou", "Akpakpa, près du marché"
    db.commit()
    page = _page(db, monkeypatch, f"/shop/{store.slug}")
    html, data = page.text, _json_ld(page.text)
    assert "noindex" in page.headers["x-robots-tag"]  # l'ouverture à Google se décide boutique par boutique
    assert "<title>Chez Awa : salon de coiffure à Cotonou</title>" in html
    assert "Salon de coiffure à Cotonou, Akpakpa, près du marché. Rendez-vous en ligne. Tresses (15\u00a0000\u00a0FCFA)." in html
    assert "Mardi au samedi, 9 h à 18 h 30" in html and "Infos pratiques" in html and "google.com/maps" in html
    assert data["@type"] == "HairSalon" and data["address"]["addressLocality"] == "Cotonou"
    hours = data["openingHoursSpecification"][0]
    assert (hours["opens"], hours["closes"], hours["dayOfWeek"][0], len(hours["dayOfWeek"])) == ("09:00", "18:30", "Tuesday", 5)
    offer = data["hasOfferCatalog"]["itemListElement"][0]
    assert offer["price"] == "15000" and offer["itemOffered"]["url"].endswith("/p/tresses")
    assert data["potentialAction"]["@type"] == "ReserveAction" and "15" in data["priceRange"]
    item = _json_ld(_page(db, monkeypatch, f"/shop/{store.slug}/p/tresses").text)["@graph"][0]
    assert item["@type"] == "Service" and item["provider"]["@type"] == "HairSalon"
    assert item["areaServed"]["name"] == "Cotonou" and item["serviceType"] == "Salon de coiffure"


def test_un_prix_a_partir_de_est_un_minimum_pour_google(db, monkeypatch):
    _, _, _, store = salon(db, price_from=True)
    assert "Tresses (dès 15" in _page(db, monkeypatch, f"/shop/{store.slug}").text
    offer = _json_ld(_page(db, monkeypatch, f"/shop/{store.slug}/p/tresses").text)["@graph"][0]["offers"]
    assert "price" not in offer and offer["priceSpecification"]["minPrice"] == "15000"


def test_des_horaires_jamais_regles_ne_sont_pas_publies(db, monkeypatch):
    _, _, _, store = salon(db)
    page = _page(db, monkeypatch, f"/shop/{store.slug}").text
    assert 'id="prestation-choisie"' in page and "Horaires" not in page and "openingHours" not in page


def test_une_superette_garde_sa_page(db, monkeypatch):
    _, _, _, store = salon(db, business="grocery")
    page = _page(db, monkeypatch, f"/shop/{store.slug}").text
    assert 'id="prestation-choisie"' not in page and "Infos pratiques" not in page and _json_ld(page)["@type"] == "Store"


@pytest.mark.parametrize("days,expected", [("1234567", "Tous les jours, 9 h à 19 h"), ("135", "Lundi, mercredi, vendredi, 9 h à 19 h"),
                                           ("6", "Samedi, 9 h à 19 h"), ("", "")])
def test_les_jours_se_lisent_en_francais(days, expected):
    assert requests.hours_text({"open_days": days, "opens_at": 540, "closes_at": 1140}) == expected


@pytest.mark.parametrize("business", ["hairdressing", "grocery"])
def test_ouvrir_sa_page_publie_les_prestations_d_un_metier_de_service(db, monkeypatch, business):
    from app.domains.online.internal.catalog_models import OnlineProductPublication
    from app.domains.online.internal.models import OnlineStore
    from app.online_main import app
    merchant, shop, product, store = salon(db, business=business)
    db.query(OnlineProductPublication).delete(); db.query(OnlineStore).delete()
    shop.address = "Akpakpa, Cotonou"
    db.add(Product(merchant_id=merchant.id, name="Shampoing", unit="pièce", price=2000, purchase_price=1000, stock=3, threshold=0))
    db.commit()
    monkeypatch.setenv("ONLINE_SHOP_BRIDGE_KEY", "k" * 40)
    app.dependency_overrides[get_db] = lambda: db
    try:
        r = TestClient(app).post("/shop-bridge/access", json={"merchant_id": merchant.id, "create": True},
                                 headers={"X-Shop-Bridge-Key": "k" * 40})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200, r.text
    published = [p for (p,) in db.query(OnlineProductPublication.product_id).filter_by(is_published=True)]
    assert published == ([product.id] if business == "hairdressing" else [])
    assert db.query(OnlineStore).one().address == ("Akpakpa, Cotonou" if business == "hairdressing" else None)


def test_l_itineraire_n_apparait_que_si_le_commercant_le_montre(db, monkeypatch):
    _, shop, _, store = salon(db)
    db.execute(text("CREATE TABLE shop_locations (id INTEGER PRIMARY KEY, shop_id INTEGER, latitude REAL, longitude REAL, landmark TEXT, is_public BOOLEAN)"))
    db.execute(text("INSERT INTO shop_locations VALUES (1, :s, 6.365432, 2.4183, 'Face à la <pharmacie>', 0)"), {"s": shop.id})
    db.commit()
    page = _page(db, monkeypatch, f"/shop/{store.slug}").text
    assert "6.365432" not in page and "pharmacie" not in page
    db.execute(text("UPDATE shop_locations SET is_public = 1")); db.commit()
    page = _page(db, monkeypatch, f"/shop/{store.slug}").text
    assert "destination=6.365432,2.418300" in page and "Itinéraire" in page and "Face à la &lt;pharmacie&gt;" in page
    assert _json_ld(page)["geo"] == {"@type": "GeoCoordinates", "latitude": 6.365432, "longitude": 2.4183}


def test_changer_de_metier_change_les_mots_des_services_deja_crees(db):
    _, _, product, store = salon(db, trade="tailoring", business="hairdressing", minutes=240)
    info = desk.services_of(merchant_id=store.merchant_id, db=db)[product.id]
    shown = requests.service_payload(info=info, merchant_id=store.merchant_id, db=db)
    assert shown["appointment_kind"] == "Rendez-vous" and shown["place_label"] == "Au salon"
    assert [f["key"] for f in shown["quote_fields"]] == ["style", "hair_length", "people"]
