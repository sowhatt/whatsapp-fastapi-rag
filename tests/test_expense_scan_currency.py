"""Un ticket en euros dans une boutique en FCFA est converti (parité fixe)."""
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import schema as _schema  # noqa: F401
from app.routers.pwa_expenses import _convert_scan_to_shop_currency
from app.schemas.expense_scan import ExpenseScanResult
from app.services.currency_service import seed_currencies

DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL.startswith("postgresql"), reason="PostgreSQL requis"
)


@pytest.fixture()
def db():
    engine = create_engine(DATABASE_URL)
    session = sessionmaker(bind=engine)()
    seed_currencies(session)
    yield session
    session.rollback()
    session.close()
    engine.dispose()


def test_82_euros_deviennent_53787_fcfa(db):
    result = ExpenseScanResult(amount=82, currency="EUR")
    _convert_scan_to_shop_currency(result, "XOF", db)
    assert result.amount == 53788  # 82 × 655,957 = 53 788,474 → arrondi
    assert result.currency == "XOF"
    assert (result.original_amount, result.original_currency) == (82, "EUR")


def test_meme_devise_ne_change_rien(db):
    result = ExpenseScanResult(amount=5000, currency="XOF")
    _convert_scan_to_shop_currency(result, "XOF", db)
    assert result.amount == 5000 and result.original_currency is None


def test_devise_inconnue_est_signalee_sans_modifier_le_montant(db):
    result = ExpenseScanResult(amount=10, currency="ZZZ")
    _convert_scan_to_shop_currency(result, "XOF", db)
    assert result.amount == 10 and result.conversion_failed is True


def test_5_20_euros_deviennent_3411_fcfa_et_pas_341098(db):
    result = ExpenseScanResult(amount=5.2, currency="EUR")
    _convert_scan_to_shop_currency(result, "XOF", db)
    assert result.amount == 3411  # 5,20 × 655,957 = 3 411,0
    assert result.original_amount == 5.2


def test_lecture_du_montant_garde_les_decimales():
    from app.services.expense_scan_service import _normalize_amount

    assert _normalize_amount("5,20") == 5.2
    assert _normalize_amount(5.2) == 5.2
    assert _normalize_amount("12 500") == 12500
    assert _normalize_amount(0) is None
    assert _normalize_amount("abc") is None
