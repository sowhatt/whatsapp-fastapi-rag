"""Passerelle Shop -> Online : clé obligatoire, ouverture explicite, lien court à usage unique."""
from datetime import datetime, timedelta

import pytest

from app.domains.online.internal.models import OnlineStore
from app.merchant.identity import resolve_merchant_identity
from app.merchant.session_models import MerchantLoginLink
from app.models.merchant import Merchant
from app.online_main import app
from tests.merchant_j41_support import environment, merchant

KEY = "k" * 40
HEAD = {"X-Shop-Bridge-Key": KEY}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("ONLINE_SHOP_BRIDGE_KEY", KEY)
    monkeypatch.delenv("ONLINE_PUBLIC_BASE_URL", raising=False)
    db, client = environment()
    app.dependency_overrides.pop(resolve_merchant_identity, None)
    yield db, client
    app.dependency_overrides.clear(); client.close(); db.close()


def _bare(db, name="Chez Awa", **extra):
    row = Merchant(whatsapp_number=f"n-{name}", shop_name=name, **extra)
    db.add(row); db.commit(); db.refresh(row)
    return row


def _access(client, row, **body):
    return client.post("/shop-bridge/access", headers=HEAD, json={"merchant_id": row.id, **body})


@pytest.mark.parametrize("path", ["status", "access"])
def test_cle_obligatoire_et_eteinte_par_defaut(env, monkeypatch, path):
    db, client = env
    row, _ = merchant(db)
    url, body = f"/shop-bridge/{path}", {"merchant_id": row.id}
    assert client.post(url, json=body).status_code == 403
    assert client.post(url, json=body, headers={"X-Shop-Bridge-Key": "é".encode("latin-1")}).status_code == 403
    for weak in ("", "courte"):
        monkeypatch.setenv("ONLINE_SHOP_BRIDGE_KEY", weak)
        assert client.post(url, json=body, headers={"X-Shop-Bridge-Key": weak}).status_code == 404
    assert db.query(MerchantLoginLink).count() == 0


def test_consulter_n_ouvre_rien(env):
    db, client = env
    row = _bare(db)
    seen = client.post("/shop-bridge/status", headers=HEAD, json={"merchant_id": row.id}).json()
    assert seen == {"exists": False, "is_active": False, "display_name": "Chez Awa",
                    "public_url": "http://testserver/shop/chez-awa"}
    assert _access(client, row).status_code == 409
    assert db.query(OnlineStore).count() == 0


def test_ouvrir_puis_entrer_sans_admin(env):
    db, client = env
    row = _bare(db)
    opened = _access(client, row, create=True)
    assert opened.status_code == 200 and opened.headers["cache-control"] == "no-store"
    assert opened.json()["public_url"].endswith("/shop/chez-awa")
    assert _access(client, row, create=True).json()["exists"] and db.query(OnlineStore).count() == 1
    url = opened.json()["login_url"]
    page = client.get(url)
    assert "document.forms[0].submit()" in page.text and "script-src 'sha256-" in page.headers["content-security-policy"]
    token = url.split("t=")[1].split("&")[0]
    post = lambda: client.post("/merchant/connexion", content=f"t={token}", follow_redirects=False,
                               headers={"content-type": "application/x-www-form-urlencoded"})
    assert post().status_code == 303
    assert client.get("/merchant-api/bootstrap").json()["merchant"]["display_name"] == "Chez Awa"
    assert post().status_code == 400


def test_lien_de_deux_minutes_et_lien_whatsapp_sans_script(env):
    db, client = env
    row, _ = merchant(db)
    url = _access(client, row).json()["login_url"]
    link = db.query(MerchantLoginLink).one()
    assert link.created_by == "shop" and link.expires_at <= datetime.utcnow() + timedelta(minutes=2)
    whatsapp = client.get(url.replace("&depuis=shop", ""))
    assert "<script" not in whatsapp.text and "script-src" not in whatsapp.headers["content-security-policy"]


def test_boutique_hors_ligne_reste_hors_ligne(env):
    db, client = env
    row, store = merchant(db)
    store.is_active = False; db.commit()
    assert _access(client, row, create=True).json()["is_active"] is False


def test_abonnement_inactif_ou_commercant_inconnu(env):
    db, client = env
    row = _bare(db, subscription_status="suspended")
    assert _access(client, row, create=True).status_code == 403
    assert client.post("/shop-bridge/access", headers=HEAD, json={"merchant_id": 999, "create": True}).status_code == 404
    assert db.query(OnlineStore).count() == 0


def test_noms_courts_absents_ou_deja_pris(env):
    db, client = env
    first, second, short, none = _bare(db, "Bon Prix"), _bare(db, "Bon-Prix"), _bare(db, "K"), _bare(db, None)
    slugs = [_access(client, m, create=True).json()["public_url"].rsplit("/", 1)[1] for m in (first, second, short, none)]
    assert slugs == ["bon-prix", f"bon-prix-{second.id}", f"boutique-{short.id}", "ma-boutique"]
