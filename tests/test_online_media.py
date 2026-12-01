"""Photos de boutique : logo, bannière, photo produit (stockage simulé)."""
import base64

import pytest

from app.domains.online.internal import media_storage
from app.models.product import Product
from app.online_main import app
from tests.merchant_j41_support import HEADERS, environment, login, merchant

JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 200).decode()
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 50).decode()


class FakeStorage:
    def __init__(self): self.objects = {}
    def put(self, key, data, content_type): self.objects[key] = (data, content_type)
    def get(self, key): return self.objects.get(key)
    def delete(self, key): self.objects.pop(key, None)


@pytest.fixture
def env(monkeypatch):
    db, client = environment()
    fake = FakeStorage()
    monkeypatch.setattr(media_storage, "get_storage", lambda: fake)
    yield db, client, fake
    app.dependency_overrides.clear(); client.close(); db.close()


def _product(db, row, name="Riz"):
    p = Product(merchant_id=row.id, name=name, price=1000, stock=5, unit="pièce")
    db.add(p); db.commit(); return p


def test_sans_identite_refuse(env):
    _, client, _ = env
    assert client.post("/merchant-api/media", json={"kind": "logo", "data": JPEG}, headers=HEADERS).status_code == 401


def test_logo_remplace_et_ancien_objet_supprime(env):
    db, client, fake = env
    row, store = merchant(db); login(row)
    first = client.post("/merchant-api/media", json={"kind": "logo", "data": JPEG}, headers=HEADERS)
    assert first.status_code == 200, first.text
    url = first.json()["image_url"]; assert url.startswith("/shop/media/") and len(fake.objects) == 1
    second = client.post("/merchant-api/media", json={"kind": "logo", "data": PNG}, headers=HEADERS).json()["image_url"]
    assert second != url and len(fake.objects) == 1 and second.endswith(".png")
    assert client.get("/merchant-api/store").json()["logo_url"] == second
    assert client.post("/merchant-api/media/remove", json={"kind": "logo"}, headers=HEADERS).status_code == 200
    assert fake.objects == {} and client.get("/merchant-api/store").json()["logo_url"] is None


def test_photo_produit_visible_dans_catalogue_et_vitrine(env):
    db, client, fake = env
    row, store = merchant(db); login(row)
    p = _product(db, row)
    client.put(f"/merchant-api/catalog/{p.id}", json={"published": True}, headers=HEADERS)
    url = client.post("/merchant-api/media", json={"kind": "product", "product_id": p.id, "data": JPEG}, headers=HEADERS).json()["image_url"]
    cat = client.get("/merchant-api/catalog").json()
    assert cat["media_enabled"] and cat["items"][0]["image_url"] == url
    assert url in client.get(f"/shop/{store.slug}").text
    served = client.get(url)
    assert served.status_code == 200 and served.headers["content-type"] == "image/jpeg"


def test_refus_format_taille_et_produit_etranger(env):
    db, client, _ = env
    a, _ = merchant(db, name="Alpha"); b, _ = merchant(db, name="Beta")
    other = _product(db, b); login(a)
    html = base64.b64encode(b"<script>alert(1)</script>").decode()
    big = base64.b64encode(b"\xff\xd8\xff" + b"0" * 1_600_000).decode()
    for bad in ({"kind": "logo", "data": html}, {"kind": "logo", "data": big}, {"kind": "logo", "data": "%%%"},
                {"kind": "autre", "data": JPEG}, {"kind": "product", "product_id": other.id, "data": JPEG},
                {"kind": "product", "data": JPEG}):
        assert client.post("/merchant-api/media", json=bad, headers=HEADERS).status_code == 400, bad["kind"]


def test_stockage_non_configure(monkeypatch):
    db, client = environment()
    monkeypatch.setattr(media_storage, "get_storage", lambda: None)
    row, _ = merchant(db); login(row)
    res = client.post("/merchant-api/media", json={"kind": "logo", "data": JPEG}, headers=HEADERS)
    assert res.status_code == 400 and "pas encore activées" in res.json()["detail"]
    assert client.get("/merchant-api/store").json()["media_enabled"] is False
    assert client.get("/shop/media/" + "a" * 32 + ".jpg").status_code == 404
    app.dependency_overrides.clear(); client.close(); db.close()


def test_route_publique_refuse_les_noms_invalides(env):
    _, client, fake = env
    fake.objects["secret.txt"] = (b"x", "text/plain")
    assert client.get("/shop/media/secret.txt").status_code == 404
    assert client.get("/shop/media/" + "b" * 32 + ".jpg").status_code == 404


def test_configuration_environnement(monkeypatch):
    for name in ("ENDPOINT", "BUCKET", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY", "REGION"):
        monkeypatch.setenv(f"MEDIA_S3_{name}", "x")
    monkeypatch.setenv("MEDIA_S3_ENDPOINT", "t3.storageapi.dev")
    assert media_storage.get_storage().endpoint == "https://t3.storageapi.dev"
    monkeypatch.delenv("MEDIA_S3_BUCKET")
    assert media_storage.get_storage() is None
