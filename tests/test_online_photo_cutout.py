"""Fond blanc automatique : essai, choix du commerçant, crédits (Photoroom et stockage simulés)."""
import io

import pytest
from PIL import Image

from app.domains.online.internal import media_storage, photo_cutout
from app.models.product import Product
from app.online_main import app
from tests.merchant_j41_support import HEADERS, environment, login, merchant
from tests.test_online_media import JPEG, FakeStorage

ADMIN = {"X-Admin-Token": "tok-test"}


class Reply:
    def __init__(self, status, content=b""): self.status_code, self.content = status, content


def _png(box=(10, 10, 60, 200)):
    image = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    if box:
        image.paste((200, 30, 30, 255), box)
    out = io.BytesIO(); image.save(out, "PNG"); return out.getvalue()


@pytest.fixture
def env(monkeypatch):
    db, client = environment()
    fake = FakeStorage(); fake.calls = []; fake.reply = Reply(200, _png())
    monkeypatch.setattr(media_storage, "get_storage", lambda: fake)
    monkeypatch.setenv("PHOTOROOM_API_KEY", "cle"); monkeypatch.setenv("ADMIN_TOKEN", "tok-test")
    for name in ("PHOTOROOM_SANDBOX", "ONLINE_CUTOUT_FREE", "ONLINE_CUTOUT_MONTHLY_MAX"):
        monkeypatch.delenv(name, raising=False)

    def post(url, **kwargs):
        fake.calls.append((url, kwargs))
        if isinstance(fake.reply, Exception): raise fake.reply
        return fake.reply
    monkeypatch.setattr(photo_cutout.requests, "post", post)
    yield db, client, fake
    app.dependency_overrides.clear(); client.close(); db.close()


def _shop(db, client, name="Awa", photo=True):
    row, store = merchant(db, name=name); login(row)
    p = Product(merchant_id=row.id, name="Riz", price=1000, stock=5, unit="pièce"); db.add(p); db.commit()
    url = _photo(client, p.id) if photo else None
    return row, p, url


def _photo(client, product_id):
    return client.post("/merchant-api/media", json={"kind": "product", "product_id": product_id, "data": JPEG}, headers=HEADERS).json()["image_url"]


def _try(client, product_id): return client.post("/merchant-api/photo-cutouts", json={"product_id": product_id}, headers=HEADERS)
def _answer(client, cutout_id, keep): return client.post(f"/merchant-api/photo-cutouts/{cutout_id}", json={"keep": keep}, headers=HEADERS)
def _left(client): return client.get("/merchant-api/catalog").json()["cutout"]["left"]


def test_garder_remplace_la_photo_et_compte_un_credit(env):
    db, client, fake = env
    _, p, url = _shop(db, client)
    res = _try(client, p.id); assert res.status_code == 200, res.text
    trial = res.json()
    assert trial["before_url"] == url and _left(client) == 5  # l'essai seul ne compte rien
    assert client.get("/merchant-api/catalog").json()["items"][0]["image_url"] == url
    kept = _answer(client, trial["cutout_id"], True).json()
    assert kept == {"image_url": trial["after_url"], "left": 4}
    assert _answer(client, trial["cutout_id"], True).json() == kept  # demande renvoyée : pas compté deux fois
    item = client.get("/merchant-api/catalog").json()["items"][0]
    assert item["image_url"] == trial["after_url"] and item["white_background"] is True
    assert len(fake.objects) == 1
    assert "déjà" in _try(client, p.id).json()["detail"] and len(fake.calls) == 1


def test_image_carree_blanche_et_produit_entier(env):
    db, client, fake = env
    _, p, _ = _shop(db, client)
    after = _try(client, p.id).json()["after_url"]
    image = Image.open(io.BytesIO(fake.objects[after.rsplit("/", 1)[1]][0]))
    assert image.size == (1000, 1000) and image.format == "JPEG"
    assert min(image.getpixel((5, 5))) > 250 and image.getpixel((500, 500))[0] > 150 > image.getpixel((500, 500))[1]
    assert min(image.getpixel((500, 40))) > 250 and image.getpixel((500, 100))[1] < 150


def test_refuser_ne_change_rien_et_ne_compte_rien(env):
    db, client, fake = env
    _, p, url = _shop(db, client)
    trial = _try(client, p.id).json()
    assert _answer(client, trial["cutout_id"], False).json() == {"image_url": None, "left": 5}
    assert client.get("/merchant-api/catalog").json()["items"][0]["image_url"] == url and len(fake.objects) == 1
    assert _answer(client, trial["cutout_id"], True).status_code == 400


def test_trop_d_essais_refuses_dans_la_journee(env):
    db, client, fake = env
    _, p, _ = _shop(db, client)
    for _ in range(5):
        assert _try(client, p.id).status_code == 200
    res = _try(client, p.id)
    assert res.status_code == 400 and "demain" in res.json()["detail"] and len(fake.calls) == 5
    assert len(fake.objects) == 2  # photo actuelle + dernier essai : les essais abandonnés sont effacés


def test_panne_du_prestataire_ne_compte_rien(env):
    db, client, fake = env
    _, p, _ = _shop(db, client)
    for reply in (Reply(402), Reply(403), Reply(500), photo_cutout.requests.Timeout(), Reply(200, b"pas une image")):
        fake.reply = reply
        res = _try(client, p.id)
        assert res.status_code == 503 and "aucun crédit" in res.json()["detail"]
    fake.reply = Reply(200, _png())
    assert _left(client) == 5 and _try(client, p.id).status_code == 200


def test_photo_sans_produit(env):
    db, client, fake = env
    _, p, _ = _shop(db, client)
    fake.reply = Reply(200, _png(box=None))
    res = _try(client, p.id)
    assert res.status_code == 400 and "Aucun produit" in res.json()["detail"] and _left(client) == 5


def test_photo_changee_pendant_l_essai(env):
    db, client, _ = env
    _, p, _ = _shop(db, client)
    trial = _try(client, p.id).json(); newer = _photo(client, p.id)
    assert "a changé" in _answer(client, trial["cutout_id"], True).json()["detail"]
    assert client.get("/merchant-api/catalog").json()["items"][0]["image_url"] == newer and _left(client) == 5


def test_credits_epuises_puis_ajoutes_par_l_administration(env, monkeypatch):
    db, client, fake = env
    monkeypatch.setenv("ONLINE_CUTOUT_FREE", "0")
    row, p, _ = _shop(db, client)
    assert "plus de crédit" in _try(client, p.id).json()["detail"] and fake.calls == []
    path = f"/online-admin/merchants/{row.id}/photo-credits"
    pack = {"quantity": 50, "amount_fcfa": 1000}
    assert client.post(path, json=pack).status_code == 403
    assert client.post(path, json=pack, headers=ADMIN).json() == {"left": 50, "pack_size": 50, "pack_price": 1000}
    assert client.get("/online-admin/merchants?q=awa", headers=ADMIN).json()[0]["photo_credits"]["left"] == 50
    trial = _try(client, p.id).json(); assert _answer(client, trial["cutout_id"], True).json()["left"] == 49
    assert client.post(path, json={"quantity": -50, "amount_fcfa": -1000}, headers=ADMIN).status_code == 400
    assert client.post(path, json={"quantity": 0, "amount_fcfa": 0}, headers=ADMIN).status_code == 400


def test_limite_mensuelle_pour_tous(env, monkeypatch):
    db, client, fake = env
    monkeypatch.setenv("ONLINE_CUTOUT_MONTHLY_MAX", "1")
    _, a, _ = _shop(db, client, "Alpha"); assert _try(client, a.id).status_code == 200
    _, b, _ = _shop(db, client, "Beta"); assert _try(client, b.id).status_code == 503
    assert len(fake.calls) == 1


def test_un_commercant_n_atteint_pas_les_photos_d_un_autre(env):
    db, client, _ = env
    _, a, _ = _shop(db, client, "Alpha"); trial = _try(client, a.id).json()
    _shop(db, client, "Beta")
    assert _try(client, a.id).status_code == 400
    for keep in (True, False):
        assert _answer(client, trial["cutout_id"], keep).status_code == 400


def test_inactif_sans_cle(env, monkeypatch):
    db, client, fake = env
    monkeypatch.delenv("PHOTOROOM_API_KEY")
    _, p, _ = _shop(db, client)
    data = client.get("/merchant-api/catalog").json()
    assert data["cutout"] == {"enabled": False} and data["items"][0]["white_background"] is False
    assert _try(client, p.id).status_code == 400 and fake.calls == []
    assert client.get("/online-admin/merchants?q=awa", headers=ADMIN).json()[0]["photo_credits"] is None


def test_mode_essai_et_adresse_de_l_offre_basic(env, monkeypatch):
    db, client, fake = env
    monkeypatch.setenv("PHOTOROOM_SANDBOX", "1")
    _, p, _ = _shop(db, client); _try(client, p.id)
    url, kwargs = fake.calls[0]
    assert url == "https://sdk.photoroom.com/v1/segment" and kwargs["headers"]["x-api-key"] == "sandbox_cle"
