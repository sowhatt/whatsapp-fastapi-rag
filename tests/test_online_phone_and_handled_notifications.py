"""Numéro de l'acheteur vérifié à la commande ; une commande traitée n'est plus une « nouvelle » notification."""
import pytest

from app.domains.online.internal.order_models import OnlineOrder
from app.domains.online.public.phone import normalize_customer_phone
from app.routers.merchant_api import notification_body
from tests.merchant_j41_support import login, notification
from tests.test_online_j2_order_admin import _make_order
from tests.test_online_j41_merchant_api import env  # noqa: F401


@pytest.mark.parametrize("saisi,attendu", [
    ("01 97 00 00 00", "+2290197000000"), ("97000000", "+2290197000000"), ("+229 97 00 00 00", "+2290197000000"),
    ("2290197000000", "+2290197000000"), ("00229 01 97 00 00 00", "+2290197000000"),
    ("+33 6 12 34 56 78", "+33612345678"), ("+33 (0)6 12 34 56 78", "+33612345678"), ("+1 212 555 0100", "+12125550100"),
])
def test_numeros_acceptes(saisi, attendu):
    assert normalize_customer_phone(saisi) == attendu


@pytest.mark.parametrize("saisi", ["+3358343628", "01 97 00 00", "01970000", "+22901970000", "0612345678", "abc", "", "+", "٠١٩٧٠٠٠٠٠٠", "+2299700000000", "01970000001"])
def test_numeros_refuses(saisi):
    with pytest.raises(ValueError):
        normalize_customer_phone(saisi)


def test_commande_traitee_plus_nouvelle(env):  # noqa: F811
    db, client = env
    row, order = _make_order(db, suffix="notif", customer_name="Alice", customer_phone="+2290197000000")
    login(row)
    for index in range(2):
        item = notification(db, row)
        item.aggregate_id = str(order["id"])
    db.commit()
    assert client.get("/merchant-api/notifications").json()["unread_count"] == 2
    db.query(OnlineOrder).filter(OnlineOrder.id == order["id"]).update({"status": "confirmed"}); db.commit()
    data = client.get("/merchant-api/notifications").json()
    assert data["unread_count"] == 0 and all(i["read"] for i in data["items"])
    assert client.get("/merchant-api/bootstrap").json()["notifications"]["unread_count"] == 0


def test_ancien_texte_de_paiement_en_francais():
    assert notification_body("Total : 10. Paiement : paid.") == "Total : 10. Payée."
    assert notification_body("Paiement : inconnu.") == "Paiement : inconnu."
