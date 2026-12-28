"""Écran « Boutiques » : ouvrir une boutique, envoyer le lien, garder le commerçant connecté."""
from datetime import datetime, timedelta

from app.merchant.session_models import MerchantSession
from app.merchant.session_service import SESSION_MAX_AGE
from app.models.merchant import Merchant
from tests.merchant_j41_support import merchant
from tests.test_online_merchant_login import ADMIN, _link, _open, env  # noqa: F401


def test_page_sans_donnees_et_cachee_de_google(env):  # noqa: F811
    _, client = env
    page = client.get("/online-admin-boutiques")
    assert page.status_code == 200 and "noindex" in page.headers["x-robots-tag"]
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


def test_ouvrir_une_boutique_puis_creer_le_lien(env):  # noqa: F811
    db, client = env
    row = Merchant(whatsapp_number="22901961122", shop_name="Chez Afi"); db.add(row); db.commit()
    found = client.get("/online-admin/merchants?q=afi", headers=ADMIN).json()[0]
    assert found["online_store"] is None and found["access_allowed"] is True
    assert found["phone_hint"].endswith("1122") and "22901961122" not in str(found)
    assert client.post(f"/online-admin/merchants/{row.id}/login-link", headers=ADMIN).status_code == 409
    store = client.post(f"/online-admin/merchants/{row.id}/store", headers=ADMIN, json={"display_name": "Chez Afi", "slug": "Chez Afi"}).json()
    assert store["slug"] == "chez-afi" and store["is_active"] is True
    link = client.post(f"/online-admin/merchants/{row.id}/login-link", headers=ADMIN).json()
    assert link["whatsapp_url"].startswith("https://wa.me/22901961122?text=")
    assert client.get("/online-admin/merchants?q=22901961122", headers=ADMIN).json()[0]["online_store"]["slug"] == "chez-afi"


def test_mettre_hors_ligne_cache_la_boutique(env):  # noqa: F811
    db, client = env
    row, store = merchant(db)
    assert client.patch(f"/online-admin/merchants/{row.id}/store", headers=ADMIN, json={"is_active": False}).status_code == 200
    assert client.get(f"/shop/{store.slug}").status_code == 404


def _session(db, *, left, age=timedelta(0)):
    row = db.query(MerchantSession).one()
    row.expires_at, row.created_at = datetime.utcnow() + left, datetime.utcnow() - age
    db.commit()


def test_session_prolongee_pour_un_commercant_actif(env):  # noqa: F811
    db, client = env
    row, _ = merchant(db); _open(client, _link(client, row.id))
    assert "set-cookie" not in client.get("/merchant-api/bootstrap").headers  # session neuve : rien à prolonger
    _session(db, left=timedelta(days=2), age=timedelta(days=12))
    cookie = client.get("/merchant-api/bootstrap").headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    db.expire_all()
    assert db.query(MerchantSession).one().expires_at > datetime.utcnow() + timedelta(days=13)


def test_session_jamais_prolongee_au_dela_du_maximum(env):  # noqa: F811
    db, client = env
    row, _ = merchant(db); _open(client, _link(client, row.id))
    _session(db, left=timedelta(days=1), age=SESSION_MAX_AGE - timedelta(days=1))
    assert client.get("/merchant-api/bootstrap").status_code == 200
    db.expire_all()
    session = db.query(MerchantSession).one()
    assert session.expires_at <= session.created_at + SESSION_MAX_AGE
