"""Bot WhatsApp en lecture seule : il répond avec les données de l'app et n'écrit jamais."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.tenant import set_current_merchant
from app.models.customer import Customer
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.product import Product
from app.models.product_detail_link import ProductDetailLink
from app.models.sale import Sale
from app.models.shop import Shop
from app.models.shop_inventory import ShopInventory
from app.models.shop_operation import ShopOperation
from app.models.user_phone import UserPhone
from app.models.user_shop_membership import UserShopMembership
from app.services import whatsapp_read_only as bot
from app.services.merchant_service import resolve_authorized_merchant

OWNER, SELLER = "22997006001", "22997006002"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    merchant = Merchant(whatsapp_number="22997006000", shop_name="Chez Awa", country_code="BJ",
                        subscription_status="pilot", plan="pro")
    session.add(merchant)
    session.flush()
    shops = [Shop(merchant_id=merchant.id, name=name, code=code, currency_code="XOF", is_active=True,
                  business_timezone="Africa/Porto-Novo")
             for name, code in (("Chez Awa", "A"), ("Annexe Calavi", "B"))]
    session.add_all(shops)
    session.flush()
    for name, role, phone in (("Awa", "OWNER", OWNER), ("Koffi", "SELLER", SELLER)):
        user = MerchantUser(merchant_id=merchant.id, full_name=name, role=role, is_active=True)
        session.add(user)
        session.flush()
        session.add(UserPhone(merchant_id=merchant.id, user_id=user.id, shop_id=shops[0].id,
                              phone_number=phone, is_primary=True, is_active=True))
        session.add(UserShopMembership(user_id=user.id, shop_id=shops[0].id, role=role, is_active=True))
    products = [Product(merchant_id=merchant.id, name=name, unit=unit, price=price, purchase_price=1,
                        stock=0, initial_stock=0)
                for name, unit, price in (("Riz parfumé", "sac", 22000), ("Riz parfumé (kg)", "kg", 500),
                                          ("Sucre", "paquet", 700))]
    session.add_all(products)
    customer = Customer(merchant_id=merchant.id, name="Fataï", debt=3500)
    session.add(customer)
    session.flush()
    for product, stock, threshold in zip(products, (6, 0, 2), (0, 0, 5)):
        session.add(ShopInventory(merchant_id=merchant.id, shop_id=shops[0].id, product_id=product.id,
                                  stock=stock, threshold=threshold))
    session.add(ShopInventory(merchant_id=merchant.id, shop_id=shops[1].id, product_id=products[2].id,
                              stock=99, threshold=0))
    session.add(ProductDetailLink(merchant_id=merchant.id, product_id=products[1].id,
                                  parent_product_id=products[0].id, units_per_parent=50))
    sale = Sale(merchant_id=merchant.id, customer_id=customer.id, total_amount=5500, paid_amount=2000,
                remaining_amount=3500, status="credit")
    session.add(sale)
    session.flush()
    session.add(ShopOperation(merchant_id=merchant.id, shop_id=shops[0].id, entity_type="sale", entity_id=sale.id))
    session.commit()
    yield session
    session.close()


def ask(db, text, sender=OWNER):
    merchant = resolve_authorized_merchant(sender, db)
    set_current_merchant(db, merchant.id)
    result = bot.process_read_only_message(channel="whatsapp", sender_id=sender, message_type="text", text=text, db=db)
    assert result["action"] is None
    return result["reply_text"]


@pytest.fixture()
def overview(monkeypatch):
    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(other_currency_count=0, sales_total=10000, sales_count=3, sales_paid=6500,
                               customer_credit_generated=3500, expenses_total=0, unknown_cost_lines=0,
                               gross_margin=1700)

    monkeypatch.setattr(bot, "get_financial_overview", fake)
    return calls


def test_stock(db):
    reply = ask(db, "Mon stock")
    assert "Riz parfumé : *6* sac" in reply
    assert "Riz parfumé (kg) : *0* kg (300 en ouvrant le gros)" in reply
    assert "Sucre : *2* paquet 🔴" in reply
    one = ask(db, "combien de sucres il me reste ?")
    assert "Sucre" in one and "Riz" not in one
    low = ask(db, "stock bas")
    assert "Sucre" in low and "Riz" not in low
    assert "Je ne trouve pas « ciment »" in ask(db, "stock de ciment")


def test_owner_can_name_another_shop_but_seller_cannot(db):
    assert "*99*" in ask(db, "stock Annexe Calavi")
    assert "*99*" not in ask(db, "stock Annexe Calavi", SELLER)


@pytest.mark.parametrize("text", ["chiffre d’affaires du jour", "bilan", "CA", "combien j'ai vendu aujourd'hui ?"])
def test_revenue_uses_the_app_figures(db, overview, text):
    reply = ask(db, text)
    assert "*10 000 FCFA* (3 ventes)" in reply and "Marge : 1 700 FCFA" in reply
    assert overview[0]["shop_id"] == 1 and overview[0]["since"] == overview[0]["until"]


def test_roles_match_the_app(db, overview):
    assert "⛔" in ask(db, "chiffre d'affaires", SELLER)
    assert "⛔" in ask(db, "qui me doit de l'argent", SELLER)
    assert "700 FCFA" in ask(db, "prix du sucre", SELLER)
    assert not overview


def test_debts(db):
    assert "Fataï : 3 500 FCFA" in ask(db, "Qui me doit de l'argent ?")


@pytest.mark.parametrize("text", [
    "J'ai vendu 2 sucre à Awa cash", "vente 2 sacs de riz 44000", "ajoute 10 sacs de riz au stock",
    "annule la vente 3", "Awa a payé 3000", "modifie le prix du riz à 25000", "nom de la boutique : X", "oui",
])
def test_never_writes(db, text):
    writes = []
    event.listen(db.get_bind(), "before_cursor_execute",
                 lambda _c, _cur, sql, *_a: writes.append(sql) if not sql.lstrip().upper().startswith(
                     ("SELECT", "WITH", "PRAGMA")) else None)
    reply = ask(db, text)
    assert reply in (bot.REFUSAL, bot.HELP)
    assert not writes


def test_periods():
    today = date(2026, 12, 29)  # mardi
    assert bot._period("ventes d'hier", today)[:2] == (today - timedelta(1),) * 2
    assert bot._period("ca de la semaine derniere", today)[:2] == (date(2026, 12, 21), date(2026, 12, 27))
    assert bot._period("ca du mois dernier", today)[:2] == (date(2026, 11, 1), date(2026, 11, 30))
    assert bot._period("ventes du 24/12", today)[:2] == (date(2026, 12, 24),) * 2
    assert bot._period("ventes du 31/02", today) is None
