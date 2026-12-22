"""Whatzabi Bar B0 : salle, notes, droits, rejeu sans doublon, encaissement."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.models.merchant_user import MerchantUser
from app.models.open_tab import OpenTab
from app.models.payment import Payment
from app.models.sale import Sale
from app.routers.pwa_bar import router
from app.schemas.sale import SaleCreate, SaleItemCreate
from app.services import tab_service
from tests.test_inventory_count import shop_stock
from tests.test_inventory_count import seed
from tests.test_pwa_inventory_http import make_db


@pytest.fixture()
def env():
    db = make_db()
    merchant, shop, _other, products = seed(db, stocks=(10, 4))
    users = []
    for name, role in (("Awa", "SELLER"), ("Koffi", "SELLER"), ("Sena", "MANAGER")):
        user = MerchantUser(merchant_id=merchant.id, full_name=name, role=role)
        db.add(user)
        db.flush()
        users.append(user)
    db.commit()
    app = FastAPI()
    app.include_router(router, prefix="/pwa")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    def as_user(user, role=None):
        db.info["pwa_user_id"] = user.id if user else None
        db.info["pwa_role"] = role or (user.role if user else "OWNER")

    as_user(None)
    assert client.post("/pwa/bar/settings", json={"enabled": True}).status_code == 200
    assert client.post("/pwa/bar/tables", json={"name": "Table 1", "zone": "Terrasse"}).status_code == 200
    awa, koffi, sena = users
    as_user(awa)
    return client, db, shop, products, as_user, awa, koffi, sena


def _open(client, name="Table 1"):
    return client.post("/pwa/bar/tabs", json={"table_name": name}).json()


def _add(client, tab, product, qty, key="cle-000001"):
    return client.post(f"/pwa/bar/tabs/{tab['id']}/lines", json={"lines": [{"key": key, "product_id": product.id, "quantity": qty}]})


def _pay(client, tab, total, channel="cash"):
    return client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={"expected_total": total, "payment_channel": channel})


def test_disabled_shop_refuses_tabs(env):
    client, db, shop, *_rest = env
    shop.tables_enabled = False
    db.commit()
    assert client.get("/pwa/bar/floor").status_code == 403


def test_same_table_gives_same_tab_and_floor_shows_server(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    first = _open(client)
    as_user(koffi)
    assert _open(client, "table 1")["id"] == first["id"]
    row = client.get("/pwa/bar/floor").json()["tables"][0]
    assert row["tab"]["server"] == "Awa" and row["tab"]["mine"] is False


def test_replayed_line_is_added_once_and_stock_waits_for_payment(env):
    client, db, shop, products, *_rest = env
    tab = _open(client)
    assert _add(client, tab, products[0], 2).json()["total"] == 1000
    assert _add(client, tab, products[0], 2).json()["total"] == 1000
    assert shop_stock(db, shop, products[0]) == 10


def test_cannot_order_more_than_stock_across_tabs(env):
    client, db, shop, products, *_rest = env
    assert _add(client, _open(client), products[1], 3).status_code == 200
    assert _add(client, _open(client, "Comptoir"), products[1], 2, "cle-000002").status_code == 409


def test_another_server_cannot_touch_the_tab_but_manager_can(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    tab = _open(client)
    as_user(koffi)
    assert _add(client, tab, products[0], 1).status_code == 403
    as_user(sena)
    assert _add(client, tab, products[0], 1).status_code == 200


def test_only_manager_voids_and_the_line_stays(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    tab = _open(client)
    line = _add(client, tab, products[0], 2).json()["lines"][0]
    url = f"/pwa/bar/tabs/{tab['id']}/lines/{line['id']}/void"
    assert client.post(url, json={"reason": "erreur"}).status_code == 403
    assert client.post(f"/pwa/bar/tabs/{tab['id']}/cancel").status_code == 409
    as_user(sena)
    body = client.post(url, json={"reason": "erreur"}).json()
    assert body["total"] == 0 and body["lines"][0]["voided"] and body["lines"][0]["voided_by"] == "Sena"
    assert client.post(f"/pwa/bar/tabs/{tab['id']}/cancel").json()["status"] == "cancelled"


def test_payment_creates_one_sale_even_if_repeated(env):
    client, db, shop, products, *_rest = env
    tab = _open(client)
    _add(client, tab, products[0], 2)
    _add(client, tab, products[0], 1, "cle-000002")
    assert _pay(client, tab, 999).status_code == 409
    first = _pay(client, tab, 1500)
    assert first.status_code == 200, first.text
    assert len(db.query(OpenTab).one().sale_key) <= Sale.__table__.c.offline_sale_id.type.length
    again = _pay(client, tab, 1500, "mobile_money")
    assert again.json()["sale_id"] == first.json()["sale_id"]
    assert db.query(Sale).count() == 1 and db.query(Payment).count() == 1
    assert shop_stock(db, shop, products[0]) == 7
    assert _add(client, tab, products[0], 2).status_code == 200          # rejeu tardif : ignoré
    assert _add(client, tab, products[0], 1, "cle-000009").status_code == 409


def test_server_can_collect_the_price_ordered_even_if_catalog_changed(env):
    client, db, shop, products, *_rest = env
    tab = _open(client)
    _add(client, tab, products[0], 2)
    products[0].price = 700
    db.commit()
    response = _pay(client, tab, 1000)
    assert response.status_code == 200, response.text
    assert db.query(Sale).one().total_amount == 1000
    assert "tab_prices" not in db.info


def test_failed_payment_leaves_the_tab_open(env):
    client, db, shop, products, as_user, awa, *_rest = env
    tab = _open(client)
    _add(client, tab, products[1], 4)
    shop.cash_open_required = True
    db.commit()
    assert _pay(client, tab, 2000).status_code == 409
    assert db.query(OpenTab).one().status == "open"
    assert db.query(Sale).count() == 0 and shop_stock(db, shop, products[1]) == 4


def test_voided_line_is_hidden_from_the_whatsapp_bill(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    tab = _open(client)
    line = _add(client, tab, products[0], 2).json()["lines"][0]
    _add(client, tab, products[1], 1, "cle-000002")
    as_user(sena)
    client.post(f"/pwa/bar/tabs/{tab['id']}/lines/{line['id']}/void", json={"reason": "erreur"})
    text = tab_service.render_tab("Table 1", db)
    assert "Produit 1" in text and "Produit 0" not in text


def test_bot_cannot_add_or_close_tabs_in_bar_mode_but_can_read(env):
    from app.agents.intent_agent import AIIntent, AIIntentItem, _to_business_action
    from app.services import message_orchestrator as mo
    from app.services.channel_permissions import BAR_MODE_MESSAGE, bar_mode_denial

    client, db, shop, products, as_user, awa, koffi, sena = env
    tab = _open(client)
    _add(client, tab, products[0], 1)

    def send(text, intent):
        mo.detect_intent = lambda t, d: _to_business_action(intent)
        return mo.process_incoming_message(channel="whatsapp", sender_id="22900000077", message_type="text", text=text, db=db)

    add = AIIntent(type="tab_add_item", table="Table 1", confidence=0.9,
                   items=[AIIntentItem(product="Produit 0", unit="unité", quantity=1)])
    assert send("La table 1 prend une bière", add)["reply_text"] == BAR_MODE_MESSAGE
    close = AIIntent(type="tab_close", table="Table 1", payment="cash", confidence=0.9)
    assert send("La table 1 paie", close)["reply_text"] == BAR_MODE_MESSAGE
    assert "Table 1" in send("Addition de la table 1", AIIntent(type="tab_view", table="Table 1", confidence=0.9))["reply_text"]
    assert db.query(OpenTab).one().total_amount == 500 and db.query(Sale).count() == 0
    shop.tables_enabled = False
    db.commit()
    assert bar_mode_denial(db, "tab_close") is None


def _direct_sale(db, product):
    from app.routers.sales import create_sale
    payload = SaleCreate(items=[SaleItemCreate(product_id=product.id, quantity=1, unit_price=500, line_total=500)],
                         paid_amount=500, payment_channel="cash")
    return create_sale(payload, db, None)


def test_server_cannot_sell_outside_a_tab_in_bar_mode(env):
    from fastapi import HTTPException
    client, db, shop, products, as_user, awa, koffi, sena = env
    with pytest.raises(HTTPException) as refused:
        _direct_sale(db, products[0])
    assert refused.value.status_code == 403 and "note de table" in refused.value.detail
    assert db.query(Sale).count() == 0
    as_user(sena)                                   # le gérant garde la vente directe
    assert _direct_sale(db, products[0]).id
    as_user(awa)
    tab = _open(client)                              # un serveur encaisse par la note
    _add(client, tab, products[1], 1)
    assert _pay(client, tab, 500).status_code == 200
    assert db.query(Sale).count() == 2


def test_direct_sale_stays_open_when_bar_mode_is_off_or_offline_sync(env):
    client, db, shop, products, as_user, *_rest = env
    db.info["offline_sync"] = True                   # vente faite hors ligne avant l'activation
    assert _direct_sale(db, products[0]).id
    db.info.pop("offline_sync")
    shop.tables_enabled = False
    db.commit()
    assert _direct_sale(db, products[0]).id


# ---------------------------------------------------------------- B1

def _lines(client, tab, product, qtys):
    for n, q in enumerate(qtys):
        assert _add(client, tab, product, q, f"cle-b1-{n:06d}").status_code == 200
    return client.get(f"/pwa/bar/tabs/{tab['id']}").json()


def _payments(db, sale):
    return sorted((p.channel, p.amount) for p in db.query(Payment).filter(Payment.sale_id == sale["sale_id"]).all())


def test_pay_with_two_channels_makes_two_payments(env):
    client, db, shop, products, *_rest = env
    tab = _lines(client, _open(client), products[0], [2])  # 1000
    r = client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={
        "expected_total": 1000, "splits": [{"channel": "cash", "amount": 600}, {"channel": "mobile_money", "amount": 400, "reference": "MM1"}],
    })
    assert r.status_code == 200 and r.json()["tab"]["status"] == "closed"
    assert _payments(db, r.json()) == [("cash", 600), ("mobile_money", 400)]
    assert db.query(Sale).one().paid_amount == 1000


def test_split_by_lines_keeps_tab_open_until_everything_is_paid(env):
    client, db, shop, products, *_rest = env
    tab = _lines(client, _open(client), products[0], [1, 1, 2])  # 500 + 500 + 1000
    ids = [l["id"] for l in tab["lines"]]
    first = client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={"expected_total": 500, "line_ids": [ids[0]], "pay_key": "part-0001", "splits": [{"channel": "cash", "amount": 500}]})
    body = first.json()
    assert first.status_code == 200 and body["tab"]["status"] == "open" and body["tab"]["total"] == 1500
    assert shop_stock(db, shop, products[0]) == 9  # seule la part payée sort du stock
    # rejeu réseau : même vente, rien de plus
    again = client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={"expected_total": 500, "line_ids": [ids[0]], "pay_key": "part-0001", "splits": [{"channel": "cash", "amount": 500}]})
    assert again.json()["sale_id"] == body["sale_id"] and db.query(Sale).count() == 1
    # on ne repaie pas une ligne déjà payée
    assert client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={"expected_total": 500, "line_ids": [ids[0]], "pay_key": "part-0002", "splits": [{"channel": "cash", "amount": 500}]}).status_code == 409
    last = client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={"expected_total": 1500, "pay_key": "part-0003", "splits": [{"channel": "card", "amount": 1500}]})
    assert last.json()["tab"]["status"] == "closed" and db.query(Sale).count() == 2
    assert shop_stock(db, shop, products[0]) == 6


def test_unpaid_rest_needs_a_customer_then_goes_on_the_slate(env):
    from app.models.customer import Customer

    client, db, shop, products, *_rest = env
    tab = _lines(client, _open(client), products[0], [2])  # 1000
    url = f"/pwa/bar/tabs/{tab['id']}/pay"
    assert client.post(url, json={"expected_total": 1000, "splits": [{"channel": "cash", "amount": 400}]}).status_code == 422
    customer = Customer(merchant_id=shop.merchant_id, name="Monsieur Paul")
    db.add(customer)
    db.commit()
    r = client.post(url, json={"expected_total": 1000, "splits": [{"channel": "cash", "amount": 400}], "customer_id": customer.id})
    assert r.status_code == 200 and r.json()["tab"]["status"] == "closed"
    sale = db.query(Sale).one()
    assert (sale.status, sale.paid_amount, sale.remaining_amount) == ("partial", 400, 600)
    db.refresh(customer)
    assert customer.debt == 600


def test_overpaying_a_tab_is_refused(env):
    client, db, shop, products, *_rest = env
    tab = _lines(client, _open(client), products[0], [2])
    r = client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={"expected_total": 1000, "splits": [{"channel": "cash", "amount": 1200}]})
    assert r.status_code == 422 and db.query(Sale).count() == 0


def test_transfer_some_lines_then_merge_whole_table(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    a = _lines(client, _open(client, "Table 1"), products[0], [1, 2])  # 500 + 1000
    ids = [l["id"] for l in a["lines"]]
    moved = client.post(f"/pwa/bar/tabs/{a['id']}/transfer", json={"to_table": "Table 2", "line_ids": [ids[1]]}).json()
    assert moved["table_name"] == "Table 2" and moved["total"] == 1000
    assert client.get(f"/pwa/bar/tabs/{a['id']}").json()["total"] == 500
    merged = client.post(f"/pwa/bar/tabs/{a['id']}/transfer", json={"to_table": "table 2"}).json()
    assert merged["id"] == moved["id"] and merged["total"] == 1500
    assert client.get(f"/pwa/bar/tabs/{a['id']}").json()["status"] == "cancelled"
    assert client.post(f"/pwa/bar/tabs/{a['id']}/transfer", json={"to_table": "Table 3"}).status_code == 409


def test_server_shift_counts_only_own_cash_and_blocks_double_close(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    tab = _lines(client, _open(client), products[0], [2])
    client.post(f"/pwa/bar/tabs/{tab['id']}/pay", json={"expected_total": 1000, "splits": [{"channel": "cash", "amount": 700}, {"channel": "card", "amount": 300}]})
    summary = client.get("/pwa/bar/shift").json()
    assert summary["expected_cash"] == 700 and summary["by_channel"] == {"cash": 700, "card": 300}
    assert client.post("/pwa/bar/shift/close", json={"counted_cash": 650}).status_code == 422  # écart sans motif
    shift = client.post("/pwa/bar/shift/close", json={"counted_cash": 650, "reason": "monnaie rendue en trop"}).json()
    assert shift["variance"] == -50 and shift["review_status"] == "pending"
    assert client.post("/pwa/bar/shift/close", json={"counted_cash": 0}).status_code == 409  # déjà clôturé
    as_user(koffi)
    assert client.get("/pwa/bar/shift").json()["expected_cash"] == 0
    assert client.get("/pwa/bar/shifts").json()["shifts"] == []
    assert client.post(f"/pwa/bar/shifts/{shift['id']}/review", json={"accept": True}).status_code == 403
    as_user(sena)
    assert len(client.get("/pwa/bar/shifts?pending=true").json()["shifts"]) == 1
    assert client.post(f"/pwa/bar/shifts/{shift['id']}/review", json={"accept": False}).status_code == 422
    done = client.post(f"/pwa/bar/shifts/{shift['id']}/review", json={"accept": True, "note": "ok"}).json()
    assert done["review_status"] == "accepted" and done["reviewed_by"] == "Sena"


# ---------------------------------------------------------------- B2

def test_lines_follow_their_product_station_and_progress_in_order(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    as_user(sena)
    assert client.post(f"/pwa/bar/products/{products[0].id}/station", json={"station": "kitchen"}).json()["station"] == "kitchen"
    assert client.post(f"/pwa/bar/products/{products[0].id}/station", json={"station": "salon"}).status_code == 422
    as_user(awa)
    tab = _open(client)
    _add(client, tab, products[0], 1, "cle-k-000001")
    _add(client, tab, products[1], 1, "cle-b-000001")
    kitchen = client.get("/pwa/bar/tickets?station=kitchen").json()["tickets"]
    bar_t = client.get("/pwa/bar/tickets?station=bar").json()["tickets"]
    assert [l["name"] for l in kitchen[0]["lines"]] == [products[0].name] and [l["name"] for l in bar_t[0]["lines"]] == [products[1].name]
    line = kitchen[0]["lines"][0]["id"]
    # un autre poste (Koffi) peut faire avancer la ligne ; on ne saute pas d'étape
    as_user(koffi)
    assert client.post(f"/pwa/bar/lines/{line}/status", json={"status": "served"}).status_code == 409
    assert client.post(f"/pwa/bar/lines/{line}/status", json={"status": "preparing"}).json()["prep"] == "preparing"
    assert client.post(f"/pwa/bar/lines/{line}/status", json={"status": "ready"}).json()["prep"] == "ready"
    assert client.post(f"/pwa/bar/lines/{line}/status", json={"status": "preparing"}).json()["prep"] == "ready"  # pas de retour en arrière
    assert client.get("/pwa/bar/tickets?station=kitchen").json()["tickets"] == []
    as_user(awa)
    assert client.get("/pwa/bar/floor").json()["tables"][0]["tab"]["ready"] == 1
    served = client.post(f"/pwa/bar/tabs/{tab['id']}/serve").json()
    assert {l["prep"] for l in served["lines"] if l["name"] == products[0].name} == {"served"}


def test_voided_or_paid_lines_leave_the_tickets(env):
    client, db, shop, products, as_user, awa, koffi, sena = env
    tab = _open(client)
    first = _add(client, tab, products[0], 1, "cle-v-000001").json()["lines"][0]["id"]
    assert len(client.get("/pwa/bar/tickets?station=bar").json()["tickets"]) == 1
    as_user(sena)
    client.post(f"/pwa/bar/tabs/{tab['id']}/lines/{first}/void", json={"reason": "erreur"})
    assert client.get("/pwa/bar/tickets?station=bar").json()["tickets"] == []
    assert client.post(f"/pwa/bar/lines/{first}/status", json={"status": "preparing"}).status_code == 409
