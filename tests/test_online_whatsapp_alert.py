"""Alerte WhatsApp : éteinte par défaut, demandée par le commerçant, une seule fois par commande."""
from datetime import datetime, timedelta

import pytest

from app.domains.online.internal import whatsapp_alert as alert
from app.domains.online.internal.models import OnlineStore
from app.models.merchant import Merchant
from app.shared.notifications import background
from app.shared.notifications.model import OnlineNotification
from tests.merchant_j41_support import HEADERS as head, login
from tests.test_online_j2_order_admin import _make_order
from tests.test_online_j34_notifications import _db, _event
from tests.test_online_j41_merchant_api import env  # noqa: F401

CONFIG = {"WHATSAPP_ALERTS_ENABLED": "true", "WHATSAPP_ACCESS_TOKEN": "secret-token", "WHATSAPP_PHONE_NUMBER_ID": "42",
          "WHATSAPP_ALERT_TEMPLATE": "nouvelle_commande"}


@pytest.fixture()
def posts(monkeypatch):
    for name in CONFIG:
        monkeypatch.delenv(name, raising=False)
    calls = []

    class Reply:
        ok, status_code = True, 200

        def json(self):
            return {"messages": [{"id": "wamid.1"}]}

    def post(url, **kw):
        calls.append((url, kw))
        return Reply()
    monkeypatch.setattr(alert.requests, "post", post)
    post.reply = Reply
    return calls


def _on(monkeypatch, **changes):
    for name, value in {**CONFIG, **changes}.items():
        monkeypatch.setenv(name, value)


def _orders(db, number="+2290197000000", count=1, stage="created", age=timedelta(minutes=1)):
    db.add(Merchant(id=2, whatsapp_number="x", shop_name="Awa"))
    db.add(OnlineStore(merchant_id=2, slug="awa", display_name="Chez\nAwa", alert_whatsapp=number))
    for n in range(count):
        row = _event(event_id=f"00000000-0000-0000-0000-{n:012d}", role="merchant", channel="in_app", recipient=None)
        row.created_at = datetime.utcnow() - age
        row.payload = {"data": {**row.payload["data"], "message": "Nouvelle commande de Alice", "context": {
            "stage": stage, "reference": f"WO-{n}", "total_amount": 4500, "currency": "XOF", "delivery_mode": "delivery"}}}
        db.add(row)
    db.commit()
    return background.deliver_once(lambda: db, on_new_order=alert.send_new_order_alert)


@pytest.mark.parametrize("missing", list(CONFIG))
def test_rien_ne_part_si_un_reglage_manque(monkeypatch, posts, missing):
    _on(monkeypatch, **{missing: ""})
    assert _orders(_db())["published"] == 1 and posts == []


def test_message_envoye_une_fois_sans_donnees_de_l_acheteur(monkeypatch, posts):
    _on(monkeypatch)
    db = _db()
    _orders(db)
    (url, call), = posts
    assert url.endswith("/42/messages") and call["json"]["to"] == "2290197000000"
    template = call["json"]["template"]
    assert template["name"] == "nouvelle_commande" and template["language"] == {"code": "fr"}
    assert [p["text"] for p in template["components"][0]["parameters"]] == ["WO-0", "Chez Awa", "4 500 FCFA", "livraison"]
    assert "Alice" not in str(call["json"])
    row = db.query(OnlineNotification).one()
    assert row.whatsapp_message_id == "wamid.1"
    assert alert.send_new_order_alert(db=db, notification=row, context={"stage": "created", "reference": "WO-0"}) is False
    assert len(posts) == 1


@pytest.mark.parametrize("options", [{"number": None}, {"stage": "confirmed"}, {"age": timedelta(hours=3)}])
def test_pas_d_envoi_sans_accord_ni_hors_nouvelle_commande(monkeypatch, posts, options):
    _on(monkeypatch)
    _orders(_db(), **options)
    assert posts == []


def test_plafond_par_jour(monkeypatch, posts):
    _on(monkeypatch, WHATSAPP_ALERTS_DAILY_MAX="2")
    assert _orders(_db(), count=4)["published"] == 4
    assert len(posts) == 2


def test_panne_de_meta_ne_bloque_rien_et_ne_montre_pas_le_jeton(monkeypatch, posts, caplog):
    _on(monkeypatch)

    def refuse(url, **kw):
        raise ConnectionError("secret-token")
    monkeypatch.setattr(alert.requests, "post", refuse)
    db = _db()
    assert _orders(db, count=2)["published"] == 2
    assert db.query(OnlineNotification).count() == 2
    assert "non envoyée" in caplog.text and "secret-token" not in caplog.text


def test_panne_du_push_n_empeche_pas_whatsapp(monkeypatch, posts):
    from app.shared.notifications import worker
    _on(monkeypatch)

    def broken(**kw):
        raise RuntimeError
    monkeypatch.setattr(worker, "dispatch_web_push_for_notification", broken)
    _orders(_db())
    assert len(posts) == 1


def test_accord_du_commercant(monkeypatch, posts, env):  # noqa: F811
    db, client = env
    row, _ = _make_order(db, suffix="wa", customer_name="Alice", customer_phone="+22911111111")
    login(row)
    url = "/merchant-api/whatsapp-alert"
    assert client.get("/merchant-api/bootstrap").json()["notifications"]["whatsapp_available"] is False
    assert client.put(url, json={"active": True, "phone": "01 97 00 00 00"}, headers=head).status_code == 409
    _on(monkeypatch)
    assert client.put(url, json={"active": True, "phone": ""}, headers=head).status_code == 400
    assert client.put(url, json={"active": True, "phone": "01 97 00 00 00"}, headers=head).json() == {
        "available": True, "active": True, "phone": "+2290197000000"}
    assert db.query(OnlineStore).filter_by(alert_whatsapp="+2290197000000").one().alert_whatsapp_since is not None
    monkeypatch.setenv("WHATSAPP_ALERTS_ENABLED", "false")  # arrêter reste possible même éteint
    assert client.put(url, json={"active": False}, headers=head).json()["active"] is False
