"""« Ma boutique » : réglages de vitrine par le commerçant et bouton WhatsApp public."""
import pytest

from app.online_main import app
from tests.merchant_j41_support import HEADERS, environment, login, merchant


@pytest.fixture
def env():
    db, client = environment()
    yield db, client
    app.dependency_overrides.clear(); client.close(); db.close()


def test_sans_identite_refuse(env):
    _, client = env
    assert client.get("/merchant-api/store").status_code == 401
    assert client.put("/merchant-api/store", json={}, headers=HEADERS).status_code == 401


def test_enregistrer_et_relire(env):
    db, client = env
    row, store = merchant(db); login(row)
    res = client.put("/merchant-api/store", headers=HEADERS, json={
        "display_name": "  Chez  Awa ", "description": "Cosmétiques\nnaturels", "primary_color": "#0F766E",
        "contact_whatsapp": "01 97 00 00 00", "city": "Cotonou"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["display_name"] == "Chez Awa" and body["description"] == "Cosmétiques naturels"
    assert body["primary_color"] == "#0f766e" and body["contact_whatsapp"] == "+2290197000000"
    assert client.get("/merchant-api/store").json()["city"] == "Cotonou"


def test_entrees_invalides_refusees(env):
    db, client = env
    row, _ = merchant(db); login(row)
    for bad in ({"primary_color": "red"}, {"primary_color": "#ff0000;x"}, {"contact_whatsapp": "abc"},
                {"contact_whatsapp": "0197"}, {"display_name": " "}, {"description": "x" * 501}):
        assert client.put("/merchant-api/store", json=bad, headers=HEADERS).status_code == 400, bad


def test_champs_hors_liste_et_selecteur_de_tenant_refuses(env):
    db, client = env
    row, _ = merchant(db); login(row)
    for bad in ({"slug": "pirate"}, {"merchant_id": 99}, {"logo_url": "http://x"}):
        assert client.put("/merchant-api/store", json=bad, headers=HEADERS).status_code in (400, 422), bad


def test_isolation_entre_commercants(env):
    db, client = env
    a, _ = merchant(db, name="Alpha"); b, sb = merchant(db, name="Beta")
    login(a)
    client.put("/merchant-api/store", json={"display_name": "Alpha Shop"}, headers=HEADERS)
    db.refresh(sb)
    assert sb.display_name != "Alpha Shop"


def test_vitrine_affiche_whatsapp_seulement_si_publie(env):
    db, client = env
    row, store = merchant(db); login(row)
    html = client.get(f"/shop/{store.slug}").text
    assert "wa.me" not in html and 'rel="icon"' in html
    client.put("/merchant-api/store", json={"contact_whatsapp": "+229 01 97 00 00 00"}, headers=HEADERS)
    html = client.get(f"/shop/{store.slug}").text
    assert "https://wa.me/2290197000000?text=" in html
