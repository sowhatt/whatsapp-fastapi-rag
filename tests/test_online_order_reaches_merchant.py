"""La commande d'un acheteur parvient au commerçant : fiche complète, lien WhatsApp, alerte."""
from datetime import datetime, timedelta

import pytest

from app.domains.online.public.html_order_tracking import _local_date
from app.shared.notifications import background, worker
from app.shared.notifications.model import OnlineNotification
from tests.merchant_j41_support import login
from tests.test_online_j2_order_admin import _make_order
from tests.test_online_j34_notifications import _db, _event
from tests.test_online_j41_merchant_api import env  # noqa: F401


@pytest.mark.parametrize("saisi,attendu", [
    ("01 96 11 22 33", "2290196112233"), ("+229 01 96 11 22 33", "2290196112233"),
    ("00229 0196112233", "2290196112233"), ("+33 6 12 34 56 78", "33612345678"),
])
def test_lien_whatsapp_au_format_international(saisi, attendu):
    assert worker.whatsapp_handoff_url(recipient=saisi, message="x").startswith(f"https://wa.me/{attendu}?")


def test_date_de_suivi_lisible_a_l_heure_du_benin():
    assert _local_date("2026-12-28T23:30:47.377824") == "29/12/2026 à 00:30"
    assert _local_date(None) == ""


@pytest.mark.parametrize("valeur,attendu", [(None, None), ("", None), ("0", None), ("abc", None), ("1", 2.0), ("5", 5.0)])
def test_livraison_des_alertes_desactivee_par_defaut(monkeypatch, valeur, attendu):
    monkeypatch.delenv("ONLINE_NOTIFICATIONS_INTERVAL_SECONDS", raising=False)
    if valeur is not None:
        monkeypatch.setenv("ONLINE_NOTIFICATIONS_INTERVAL_SECONDS", valeur)
    assert background.interval_seconds() == attendu


def test_listes_montrent_le_nom_mais_jamais_le_telephone(env):  # noqa: F811
    db, client = env
    row, order = _make_order(db, suffix="fiche", customer_name="Alice", customer_phone="+22911111111")
    login(row)
    detail = client.get(f"/merchant-api/orders?order_id={order['id']}").json()["items"][0]
    assert detail["customer"] == {"name": "Alice", "phone": "+22911111111"}
    assert detail["delivery"]["label"] in {"Livraison", "Retrait en boutique"}
    for path in ("/merchant-api/orders", "/merchant-api/dashboard"):
        text = client.get(path).text
        assert "Alice" in text and "+22911111111" not in text


@pytest.mark.parametrize("age,etape,sonneries", [
    (timedelta(minutes=5), "created", 1), (timedelta(days=3), "created", 0), (timedelta(minutes=5), "confirmed", 0),
])
def test_seule_une_nouvelle_commande_recente_fait_sonner(monkeypatch, age, etape, sonneries):
    db = _db()
    row = _event(event_id="00000000-0000-0000-0000-000000000900", role="merchant", channel="in_app", recipient=None)
    row.created_at = datetime.utcnow() - age
    row.payload = {"data": {**row.payload["data"], "context": {"stage": etape}}}
    db.add(row); db.commit()
    calls = []
    monkeypatch.setattr(worker, "dispatch_web_push_for_notification", lambda **kw: calls.append(kw))
    assert background.deliver_once(lambda: db)["published"] == 1
    assert len(calls) == sonneries
    assert db.query(OnlineNotification).count() == 1
