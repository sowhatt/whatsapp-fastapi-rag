"""Espace commerçant : clients, files de commandes, couleurs communes avec la page publique."""
import re

import pytest

from app.domains.online.foundation.theme import _rgb, contrast_with_white, store_theme
from app.domains.online.internal.store_settings import PALETTE
from app.domains.online.public.html_storefront import _theme_style
from app.online_main import app
from tests.merchant_j41_support import HEADERS, environment, login, merchant
from tests.test_online_j2_order_admin import _make_order


@pytest.fixture
def env():
    db, client = environment()
    yield db, client
    app.dependency_overrides.clear(); client.close(); db.close()


def test_clients_isoles_par_commercant(env):
    db, client = env
    row, order = _make_order(db, suffix="cl1", customer_name="Awa", customer_phone="+2290197000001")
    other, foreign = _make_order(db, suffix="cl2", customer_name="Koffi", customer_phone="+2290197000001")
    login(row)
    items = client.get("/merchant-api/customers").json()["items"]
    assert [(i["name"], i["orders_count"], i["total"]) for i in items] == [("Awa", 1, order["total"])]
    assert "2290197000001" not in items[0]["href"]  # le numéro ne passe pas dans l'adresse
    sheet = client.get(f"/merchant-api/customers?client={order['id']}").json()
    assert [o["reference"] for o in sheet["orders"]] == [order["reference"]]
    assert client.get(f"/merchant-api/customers?client={foreign['id']}").status_code == 404
    assert client.get("/merchant-api/customers?phone=1").status_code == 400


def test_commande_annulee_ne_compte_pas_dans_le_total(env):
    db, client = env
    row, order = _make_order(db, suffix="cl3", customer_name="Awa", customer_phone="+2290197000001"); login(row)
    client.patch(f"/merchant-api/orders/{order['id']}/status", json={"status": "cancelled"}, headers=HEADERS)
    item = client.get("/merchant-api/customers").json()["items"][0]
    assert item["orders_count"] == 0 and item["total"] == 0


def test_clients_ferme_sans_commande_en_ligne(env):
    db, client = env
    row, _ = merchant(db, name="cl4", capabilities=["catalog"]); login(row)
    assert client.get("/merchant-api/customers").status_code == 403


def test_files_de_commandes_et_geste_suivant(env):
    db, client = env
    row, order = _make_order(db, suffix="cl5", customer_name="Awa", customer_phone="+2290197000001"); login(row)
    get = lambda status: client.get(f"/merchant-api/orders?status={status}").json()
    assert get("pending")["items"][0]["next_action"]["status"] == "confirmed"
    assert get("payment")["items"] == [] and get("done")["items"] == []
    for status in ("confirmed", "preparing", "ready"):
        client.patch(f"/merchant-api/orders/{order['id']}/status", json={"status": status}, headers=HEADERS)
    assert get("payment")["counts"]["payment"] == 1 and get("todo")["counts"]["ready"] == 1
    client.patch(f"/merchant-api/orders/{order['id']}/status", json={"status": "completed"}, headers=HEADERS)
    assert get("done")["items"][0]["next_action"] is None and get("todo")["items"] == []
    assert get("inconnu").get("items") is None


def test_memes_couleurs_en_gestion_et_en_public(env):
    db, client = env
    row, store = merchant(db, name="cl6"); login(row)
    client.put("/merchant-api/store", json={"primary_color": "#c2410c"}, headers=HEADERS)
    theme = client.get("/merchant-api/bootstrap").json()["merchant"]["theme"]
    public = dict(re.findall(r"--([a-z-]+):(#[0-9a-f]{6})", _theme_style({"primary_color": "#c2410c"})))
    assert {k.replace("_", "-"): v for k, v in theme.items()}.items() <= public.items()


@pytest.mark.parametrize("color", [value for value, _ in PALETTE] + ["#fde047", "#fff", "pas une couleur", None])
def test_texte_blanc_lisible_sur_les_grands_aplats(color):
    assert contrast_with_white(_rgb(store_theme(color)["deep"])) >= 4.5


def test_accueil_le_nom_passe_avant_les_photos_de_produits():
    from app.domains.online.public.html_vitrine import _front_photos
    products = [{"image_url": f"/shop/media/{n}.jpg"} for n in "abcd"]
    assert _front_photos({}, products[:1], banner=True) == "" == _front_photos({}, products[:2], banner=True)
    assert 'class="front-photos n3 whole"' in _front_photos({}, products, banner=True)
    # La vraie bannière du commerçant remplit toujours l'espace.
    assert 'class="front-photos n1"' in _front_photos({"banner_url": "/shop/media/b.jpg"}, products, banner=True)
