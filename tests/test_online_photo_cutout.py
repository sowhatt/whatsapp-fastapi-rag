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
    monkeypatch.setenv("PHOTOROOM_API_KEY", "cle"); monkeypatch.setenv("ADMIN_TOKEN", "tok-test"); monkeypatch.setenv("ONLINE_CUTOUT_SLUGS", "*")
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


def test_trop_de_refus_dans_le_mois(env):
    db, client, fake = env
    _, p, _ = _shop(db, client)
    for _ in range(10):
        assert _answer(client, _try(client, p.id).json()["cutout_id"], False).status_code == 200
    res = _try(client, p.id)
    assert res.status_code == 400 and "refusé beaucoup" in res.json()["detail"] and len(fake.calls) == 10
    assert len(fake.objects) == 1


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


def _products(db, client, n, name="Awa"):
    row, first, _ = _shop(db, client, name)
    ids = [first.id]
    for i in range(n - 1):
        p = Product(merchant_id=row.id, name=f"P{i}", price=100, stock=1, unit="pièce"); db.add(p); db.commit()
        _photo(client, p.id); ids.append(p.id)
    return row, ids


def _batch(client, ids): return client.post("/merchant-api/photo-cutouts/batch", json={"product_ids": ids}, headers=HEADERS)
def _open(client): return client.get("/merchant-api/photo-cutouts").json()["items"]
def _drain(db):
    while photo_cutout.process_next(db=db): pass


def test_lot_traite_en_arriere_plan_puis_tout_garder(env):
    db, client, fake = env
    _, ids = _products(db, client, 3)
    assert _batch(client, ids).json() == {"queued": 3} and fake.calls == []
    assert {i["state"] for i in _open(client)} == {"waiting"}
    assert "déjà" in _try(client, ids[0]).json()["detail"] and _batch(client, ids[:1]).status_code == 400
    _drain(db)
    rows = _open(client); assert {i["state"] for i in rows} == {"ready"} and _left(client) == 5
    assert client.get("/merchant-api/catalog").json()["cutout"]["ready"] == 3
    res = client.post("/merchant-api/photo-cutouts/decisions", json={"cutout_ids": [r["cutout_id"] for r in rows[:2]] + [9999], "keep": True}, headers=HEADERS).json()
    assert res["left"] == 3 and res["errors"] == 1 and set(res["images"]) == {str(i) for i in ids[:2]}
    res = client.post("/merchant-api/photo-cutouts/decisions", json={"cutout_ids": [rows[2]["cutout_id"]], "keep": False}, headers=HEADERS).json()
    assert res["left"] == 3 and _open(client) == [] and len(fake.objects) == 3


def test_lot_jamais_plus_grand_que_les_credits(env):
    db, client, fake = env
    _, ids = _products(db, client, 6)
    assert "Il vous reste 5 crédits" in _batch(client, ids).json()["detail"]
    assert _batch(client, ids[:4]).status_code == 200
    assert "dont 4" in _batch(client, ids[4:]).json()["detail"]
    assert _batch(client, []).status_code == 400 and _batch(client, list(range(1, 102))).status_code == 400


def test_lot_reessaie_une_panne_passagere_sans_bloquer_les_autres(env, monkeypatch):
    db, client, fake = env
    monkeypatch.setattr(photo_cutout.time, "sleep", lambda _s: None)
    _, ids = _products(db, client, 2); _batch(client, ids)
    fake.reply = Reply(500); photo_cutout.process_next(db=db)
    fake.reply = Reply(200, _png()); _drain(db)
    assert [i["state"] for i in _open(client)] == ["ready", "ready"] and len(fake.calls) == 3


def test_lot_panne_durable_et_photo_sans_produit(env, monkeypatch):
    db, client, fake = env
    monkeypatch.setattr(photo_cutout.time, "sleep", lambda _s: None)
    _, ids = _products(db, client, 2); _batch(client, ids[:1])
    fake.reply = Reply(500); _drain(db)
    assert len(fake.calls) == 3 and [i["state"] for i in _open(client)] == ["failed"]
    fake.reply = Reply(200, _png(box=None)); assert _batch(client, ids).status_code == 200; _drain(db)
    assert [i["state"] for i in _open(client)] == ["empty", "empty"] and _left(client) == 5


def test_lot_repris_apres_un_redemarrage(env, monkeypatch):
    db, client, fake = env
    monkeypatch.setattr(photo_cutout.time, "sleep", lambda _s: None)
    _, ids = _products(db, client, 1); _batch(client, ids)
    row = db.query(photo_cutout.OnlinePhotoCutout).one()
    row.status, row.attempts, row.claimed_at = "running", 1, photo_cutout._now(); db.commit()
    assert photo_cutout.process_next(db=db) is False
    row.claimed_at -= photo_cutout.STALE_AFTER * 2; db.commit(); _drain(db)
    assert _open(client)[0]["state"] == "ready"


def test_lot_isole_entre_commercants(env):
    db, client, _ = env
    _, ids = _products(db, client, 1, "Alpha"); _batch(client, ids); _drain(db); cutout = _open(client)[0]["cutout_id"]
    _shop(db, client, "Beta")
    assert _open(client) == [] and _batch(client, ids).status_code == 400
    res = client.post("/merchant-api/photo-cutouts/decisions", json={"cutout_ids": [cutout], "keep": True}, headers=HEADERS).json()
    assert res["errors"] == 1 and res["images"] == {}


def test_isolated_specks_are_removed_but_second_product_stays():
    import io

    from PIL import Image

    from app.domains.online.internal import photo_cutout

    def square(*boxes):
        image = Image.new("RGBA", (800, 800), (0, 0, 0, 0))
        for box in boxes:
            image.paste((200, 0, 0, 255), box)
        out = io.BytesIO()
        image.save(out, "PNG")
        return Image.open(io.BytesIO(photo_cutout._on_white_square(out.getvalue()))).convert("L").point(lambda v: 255 if v < 200 else 0).getbbox()

    alone = square((100, 100, 300, 700))
    assert square((100, 100, 300, 700), (600, 400, 606, 420)) == alone
    assert square((100, 100, 300, 700), (500, 500, 600, 700)) != alone


def test_reserve_aux_boutiques_choisies(env, monkeypatch):
    from app.domains.online.internal.models import OnlineStore
    db, client, fake = env
    row, p, _ = _shop(db, client)
    store = db.query(OnlineStore).filter(OnlineStore.merchant_id == row.id).one()
    for allowed, seen in (("", False), ("autre-boutique", False), (f"autre-boutique, {store.slug}", True), ("*", True)):
        monkeypatch.setenv("ONLINE_CUTOUT_SLUGS", allowed)
        assert client.get("/merchant-api/catalog").json()["cutout"]["enabled"] is seen
        assert (client.get("/online-admin/merchants?q=awa", headers=ADMIN).json()[0]["photo_credits"] is not None) is seen
        if not seen:
            assert _try(client, p.id).status_code == 400
            assert client.post("/merchant-api/photo-cutouts/batch", json={"product_ids": [p.id]}, headers=HEADERS).status_code == 400
    assert fake.calls == []
