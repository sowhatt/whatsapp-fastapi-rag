"""Droits des rôles sur le canal WhatsApp : mêmes règles que dans l'application."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agents.intent_agent import AIIntent, _to_business_action
from app.db.base import Base
from app.db.tenant import set_current_merchant
from app.models.merchant import Merchant
from app.models.merchant_user import MerchantUser
from app.models.product import Product
from app.models.sale import Sale
from app.models.shop import Shop
from app.models.user_phone import UserPhone
from app.models.user_shop_membership import UserShopMembership
from app.services import message_orchestrator as mo
from app.services.channel_permissions import denial_for_action
from app.services.merchant_service import MerchantAccessError, resolve_authorized_merchant
from app.services.read_only_query_router import ReadOnlyQueryRoute
from app.state.pending_actions import pending_actions

OWNER = "+22997006001"
SELLER = "+22997006002"
MANAGER = "+22997006003"
SUSPENDED = "+22997006004"
LEGACY = "22997006000"


@pytest.fixture()
def db():
    pending_actions.clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    merchant = Merchant(whatsapp_number=LEGACY, shop_name="B", country_code="BJ",
                        subscription_status="pilot", plan="pro")
    session.add(merchant)
    session.flush()
    shop = Shop(merchant_id=merchant.id, name="B", code="W1", currency_code="XOF", is_active=True)
    session.add(shop)
    session.flush()

    def person(name, role, phone, membership_role=None, active=True, membership_active=True):
        user = MerchantUser(merchant_id=merchant.id, full_name=name, role=role, is_active=active)
        session.add(user)
        session.flush()
        session.add(UserPhone(merchant_id=merchant.id, user_id=user.id, shop_id=shop.id,
                              phone_number=phone, is_primary=True, is_active=True))
        session.add(UserShopMembership(user_id=user.id, shop_id=shop.id,
                                       role=membership_role or role, is_active=membership_active))
        return user

    person("Patron", "OWNER", OWNER)
    person("Awa", "SELLER", SELLER)
    # Compte « SELLER » promu gérant sur la boutique : le rôle de la boutique prime.
    person("Koffi", "SELLER", MANAGER, membership_role="MANAGER")
    person("Suspendu", "SELLER", SUSPENDED, membership_active=False)
    set_current_merchant(session, merchant.id)
    session.add(Product(name="Riz", unit="Sac", price=50000, purchase_price=40000, stock=50,
                        initial_stock=50, merchant_id=merchant.id))
    session.commit()
    yield session
    session.close()
    engine.dispose()


def message(db, sender, text, monkeypatch=None):
    resolve_authorized_merchant(sender, db)
    return mo.process_incoming_message(channel="whatsapp", sender_id=sender,
                                       message_type="text", text=text, db=db)


def price_intent(text, db):
    return _to_business_action(AIIntent(type="catalog_update_price", product="Riz", price=60000, confidence=0.9))


def test_le_role_de_la_boutique_prime_sur_celui_du_compte(db):
    resolve_authorized_merchant(MANAGER, db)
    assert db.info["pwa_role"] == "MANAGER"
    resolve_authorized_merchant(SELLER, db)
    assert db.info["pwa_role"] == "SELLER"
    resolve_authorized_merchant(OWNER, db)
    assert db.info["pwa_role"] == "OWNER"


def test_compte_suspendu_ou_affectation_desactivee_est_bloque(db):
    with pytest.raises(MerchantAccessError) as blocked:
        resolve_authorized_merchant(SUSPENDED, db)
    assert blocked.value.code == "suspended_user"
    user = db.query(MerchantUser).filter(MerchantUser.full_name == "Awa").first()
    user.is_active = False
    db.commit()
    with pytest.raises(MerchantAccessError):
        resolve_authorized_merchant(SELLER, db)


def test_lidentite_du_message_precedent_ne_reste_pas(db):
    resolve_authorized_merchant(SELLER, db)
    assert db.info["pwa_role"] == "SELLER"
    resolve_authorized_merchant(LEGACY, db)  # numéro historique du commerce
    assert "pwa_user_id" not in db.info and "pwa_role" not in db.info


def test_vendeur_ne_peut_pas_changer_un_prix_catalogue(db, monkeypatch):
    monkeypatch.setattr(mo, "detect_intent", price_intent)
    result = message(db, SELLER, "Change le prix du riz à 60000")
    assert "ne permet pas" in result["reply_text"]
    assert result["action"] is None
    assert SELLER not in pending_actions
    assert db.query(Product).filter(Product.name == "Riz").first().price == 50000


def test_gerant_peut_changer_un_prix_catalogue(db, monkeypatch):
    monkeypatch.setattr(mo, "detect_intent", price_intent)
    result = message(db, MANAGER, "Change le prix du riz à 60000")
    assert "ne permet pas" not in result["reply_text"]
    confirmed = message(db, MANAGER, "oui")
    assert "ne permet pas" not in confirmed["reply_text"]
    assert db.query(Product).filter(Product.name == "Riz").first().price == 60000


def test_vendeur_peut_toujours_vendre(db, monkeypatch):
    monkeypatch.setattr(mo, "detect_intent", lambda t, d: _to_business_action(
        AIIntent(type="sale", customer="Awa", product="Riz", unit="Sac", quantity=1,
                 amount=50000, payment="cash", confidence=0.9)))
    result = message(db, SELLER, "Vends un sac de riz à Awa, 50000 cash")
    assert "ne permet pas" not in result["reply_text"]
    assert SELLER in pending_actions


def test_vendeur_ne_peut_pas_enregistrer_un_achat(db, monkeypatch):
    monkeypatch.setattr(mo, "detect_intent", lambda t, d: _to_business_action(
        AIIntent(type="purchase", supplier="Soglo", product="Riz", unit="Sac", quantity=5,
                 amount=200000, payment="cash", confidence=0.9)))
    result = message(db, SELLER, "Achète cinq sacs de riz chez Soglo, 200000 cash")
    assert "ne permet pas" in result["reply_text"]
    assert SELLER not in pending_actions


def test_vendeur_ne_peut_pas_annuler_une_vente(db):
    db.add(Sale(merchant_id=db.query(Merchant).first().id, total_amount=50000, paid_amount=50000,
                remaining_amount=0, status="paid", sale_number=7))
    db.commit()
    result = message(db, SELLER, "annule la vente n°7")
    assert "ne permet pas" in result["reply_text"]
    assert db.query(Sale).filter(Sale.sale_number == 7).first().status == "paid"


def test_vendeur_ne_peut_pas_lire_la_rentabilite(db, monkeypatch):
    route = ReadOnlyQueryRoute(family="financial", query_type="product_profitability",
                               source="deterministic", confidence=1.0)
    monkeypatch.setattr(mo, "detect_read_only_query", lambda text: route)
    called = []
    monkeypatch.setattr(mo, "handle_read_only_query", lambda **kw: called.append(kw) or "chiffres")
    result = message(db, SELLER, "rentabilité par produit")
    assert "ne permet pas" in result["reply_text"]
    assert called == []
    owner = message(db, OWNER, "rentabilité par produit")
    assert owner["reply_text"] == "chiffres"


def test_dernier_verrou_a_lexecution(db):
    action = {"type": "catalog_update_price", "product": "Riz", "price": 60000, "_missing_fields": []}
    mo.mark_ready_for_confirmation(action)
    resolve_authorized_merchant(SELLER, db)
    reply = mo.execute_confirmed_action(action, db)
    assert "ne permet pas" in reply
    assert db.query(Product).filter(Product.name == "Riz").first().price == 50000


def test_numero_historique_garde_laccès_complet(db):
    resolve_authorized_merchant(LEGACY, db)
    assert denial_for_action(db, "catalog_update_price") is None
    assert denial_for_action(db, "type_inconnu") is None


def test_type_inconnu_refuse_pour_un_vendeur(db):
    resolve_authorized_merchant(SELLER, db)
    assert denial_for_action(db, "type_inconnu") is not None
    resolve_authorized_merchant(OWNER, db)
    assert denial_for_action(db, "type_inconnu") is None
