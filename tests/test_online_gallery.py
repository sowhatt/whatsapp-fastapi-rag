"""Modèles d'un métier de service : photo, vidéo par lien, réservation à partir d'un modèle."""
import json

import pytest
from sqlalchemy import select

from app.domains.core.public import service_desk as desk
from app.domains.online.internal import gallery, media_storage
from app.domains.online.public import service_requests as requests
from app.models.merchant import Merchant
from app.online_main import app
from tests.merchant_j41_support import HEADERS, environment, login, merchant
from tests.test_online_media import JPEG, FakeStorage
from tests.test_online_service_requests import _json_ld, _page, book, clock, db, salon  # noqa: F401

API = "/merchant-api/gallery"


@pytest.fixture
def env(monkeypatch):
    session, client = environment()
    fake = FakeStorage()
    monkeypatch.setattr(media_storage, "get_storage", lambda: fake)
    yield session, client, fake
    app.dependency_overrides.clear(); client.close(); session.close()


@pytest.mark.parametrize("given,kept", [
    ("https://www.tiktok.com/@awa.coiffure/video/7300000000000000000?is_from_webapp=1&sender_device=pc", "https://www.tiktok.com/@awa.coiffure/video/7300000000000000000"),
    ("vm.tiktok.com/ZMabc123/", "https://vm.tiktok.com/ZMabc123/"),
    ("Regarde ma vidéo https://www.instagram.com/reel/Cabc_1-2/?igsh=xyz", "https://www.instagram.com/reel/Cabc_1-2/"),
    ("http://youtube.com/watch?v=abcDEF12345&si=suivi", "https://youtube.com/watch?v=abcDEF12345"),
    ("https://youtu.be/abcDEF12345?si=suivi", "https://youtu.be/abcDEF12345"),
    ("https://www.facebook.com/share/v/1AbC/?mibextid=x", "https://www.facebook.com/share/v/1AbC/"),
    ("  ", None),
])
def test_lien_de_video_accepte_et_nettoye(given, kept):
    assert gallery.clean_video_url(given) == kept


@pytest.mark.parametrize("bad", [
    "javascript:alert(1)", "https://tiktok.com.pirate.net/@a/video/1", "https://www.tiktok.com@pirate.net/video/1",
    "https://www.tiktok.com/@awa", "https://www.instagram.com/awa/", "https://youtube.com/watch?v=", "https://youtube.com:99999/watch?v=abcdef",
    "https://www.youtube.com/redirect?q=https://pirate.net", "https://exemple.com/video.mp4", 'https://youtu.be/a"onclick=x'])
def test_autre_lien_refuse(bad):
    with pytest.raises(ValueError, match="TikTok"):
        gallery.clean_video_url(bad)


def test_ajouter_modifier_ranger_retirer(env):
    session, client, fake = env
    row, _, product, store = salon(session); login(row)
    nav = {n["key"]: n for n in client.get("/merchant-api/bootstrap").json()["navigation"]}
    assert nav["gallery"]["mobile"] and nav["gallery"]["enabled"] and not nav["stock"]["mobile"] and nav["stock"]["enabled"]
    assert any(s["label"].startswith("Montrer vos modèles") and not s["done"] for s in client.get("/merchant-api/dashboard").json()["setup"])

    first = client.post(API, json={"title": " Nattes  collées ", "photo": JPEG, "product_id": product.id}, headers=HEADERS)
    assert first.status_code == 200, first.text
    item = first.json()["items"][0]
    assert item["title"] == "Nattes collées" and item["product_id"] == product.id and len(fake.objects) == 1
    data = client.post(API, json={"title": "Tresses", "video_url": "https://youtu.be/abcDEF12345"}, headers=HEADERS).json()
    assert [i["title"] for i in data["items"]] == ["Tresses", "Nattes collées"] and data["items"][0]["platform"] == "YouTube"
    data = client.post(f"{API}/{item['id']}/first", json={}, headers=HEADERS).json()
    assert data["items"][0]["title"] == "Nattes collées"

    changed = client.put(f"{API}/{item['id']}", json={"title": "Nattes", "photo": JPEG}, headers=HEADERS).json()["items"][0]
    assert changed["image_url"] != item["image_url"] and len(fake.objects) == 1 and changed["product_id"] is None
    same = client.put(f"{API}/{item['id']}", json={"title": "Nattes 2"}, headers=HEADERS).json()["items"][0]
    assert same["image_url"] == changed["image_url"]
    empty = client.put(f"{API}/{item['id']}", json={"title": "Nattes", "remove_photo": True}, headers=HEADERS)
    assert empty.status_code == 400 and "photo ou le lien" in empty.json()["detail"] and len(fake.objects) == 1
    assert client.request("DELETE", f"{API}/{item['id']}", json={}, headers=HEADERS).status_code == 200 and fake.objects == {}


def test_refus(env, monkeypatch):
    session, client, fake = env
    assert client.get(API).status_code == 401
    row, *_ = salon(session); login(row)
    for body, word in (({"title": " ", "photo": JPEG}, "nom"), ({"title": "A"}, "photo ou le lien"),
                       ({"title": "A", "video_url": "https://exemple.com/v"}, "TikTok"), ({"title": "A", "photo": "AAAA"}, "Format"),
                       ({"title": "A", "photo": JPEG, "product_id": 999}, "Service introuvable")):
        answer = client.post(API, json=body, headers=HEADERS)
        assert answer.status_code == 400 and word in answer.json()["detail"], answer.text
    assert client.post(API, json={"title": "A", "photo": JPEG}).status_code == 403
    monkeypatch.setattr(gallery, "MAX_ITEMS", 1)
    assert client.post(API, json={"title": "A", "photo": JPEG}, headers=HEADERS).status_code == 200
    assert client.post(API, json={"title": "B", "photo": JPEG}, headers=HEADERS).status_code == 400
    assert len(fake.objects) == 1


def test_chacun_chez_soi_et_pas_pour_une_superette(env):
    session, client, fake = env
    row, _, product, store = salon(session); login(row)
    item = client.post(API, json={"title": "A", "photo": JPEG}, headers=HEADERS).json()["items"][0]
    other, _ = merchant(session, "Autre salon")
    login(other)
    assert client.get(API).status_code == 403 and client.post(API, json={"title": "B", "photo": JPEG}, headers=HEADERS).status_code == 403
    assert "gallery" not in {n["key"] for n in client.get("/merchant-api/bootstrap").json()["navigation"]}
    session.get(Merchant, other.id).business_type = "tailoring"; session.commit()
    assert client.get(API).json()["items"] == []
    assert client.put(f"{API}/{item['id']}", json={"title": "volé", "photo": JPEG}, headers=HEADERS).status_code == 404
    assert client.request("DELETE", f"{API}/{item['id']}", json={}, headers=HEADERS).status_code == 404
    assert client.post(f"{API}/{item['id']}/first", json={}, headers=HEADERS).status_code == 404
    assert client.post(API, json={"title": "B", "photo": JPEG, "product_id": product.id}, headers=HEADERS).status_code == 400
    assert len(fake.objects) == 1
    assert gallery.title_of(merchant_id=other.id, item_id=item["id"], db=session) is None


def _add(session, store, **values):
    row = gallery.OnlineGalleryItem(merchant_id=store.merchant_id, **{"title": "Nattes <b>", "image_url": "/shop/media/a.jpg", **values})
    session.add(row); session.commit()
    return row.id


def test_le_modele_choisi_arrive_dans_la_demande(db):  # noqa: F811
    _, _, product, store = salon(db)
    model = _add(db, store, title="Nattes collées")
    result = book(db, store, product, model_id=model, notes="cheveux longs")
    assert result["model"] == "Nattes collées"
    assert db.execute(select(desk.appointments.c.notes)).scalar() == "Modèle choisi : « Nattes collées ». cheveux longs"
    requests.request_quote(slug=store.slug, product_id=product.id, customer_name="Afi", customer_phone="0197000000", details={}, db=db, model_id=model)
    assert db.execute(select(desk.quotes.c.notes)).scalar() == "Demande en ligne : Tresses. Modèle choisi : « Nattes collées »."
    assert book(db, store, product, when="2027-01-05T14:00", model_id=9999)["model"] is None  # retiré entre-temps


def test_la_page_montre_les_modeles(db, monkeypatch):  # noqa: F811
    _, _, product, store = salon(db)
    assert 'id="modeles"' not in _page(db, monkeypatch, f"/shop/{store.slug}").text
    model = _add(db, store, product_id=product.id, video_url="https://youtu.be/abcDEF12345")
    alone = _add(db, store, title="En vidéo", image_url=None, video_url="https://vm.tiktok.com/ZMabc/")
    page = _page(db, monkeypatch, f"/shop/{store.slug}").text
    assert "Nos modèles" in page and "Nattes &lt;b&gt;" in page and "Nattes <b>" not in page
    assert f'href="#prestation" data-model="{model}"' in page and f'data-product="{product.id}"' in page
    assert f'data-model="{alone}" data-title="En vidéo"' in page and "Voir la vidéo sur TikTok" in page
    assert "<iframe" not in page
    assert page.index('id="modeles"') < page.index('id="prestation"')
    assert "/shop/media/a.jpg" in json.dumps(_json_ld(page))


def test_prix_a_partir_de_mene_au_devis(db, monkeypatch):  # noqa: F811
    _, _, product, store = salon(db, price_from=True)
    model = _add(db, store, product_id=product.id)
    assert f"?modele={model}" in _page(db, monkeypatch, f"/shop/{store.slug}").text
