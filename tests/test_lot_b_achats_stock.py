"""Lot B : règles d'achat (montants, devise, CMUP), feu de stock et parité CFA."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import purchase_rules
from app.services.currency_service import fixed_parity_rate
from app.services.inventory_intelligence_service import traffic_light
from app.services.purchase_rules import (
    check_currency,
    check_line_total,
    reverse_weighted_average_cost,
    weighted_average_cost,
)


def test_line_total_incoherent_refuse():
    with pytest.raises(HTTPException) as exc:
        check_line_total(10, 9000, 1000)
    assert exc.value.status_code == 400


def test_line_total_arrondi_du_cout_unitaire_accepte():
    # 3 unités pour 1 000 : coût unitaire arrondi à 333.
    check_line_total(3, 333, 1000)
    check_line_total(10, 9000, 90000)


def test_cmup():
    assert weighted_average_cost(10, 1000, 10, 15000) == 1250
    assert weighted_average_cost(0, 1000, 4, 6000) == 1500
    assert weighted_average_cost(-2, 1000, 4, 6000) == 1500
    assert weighted_average_cost(1, 1000, 2, 2001) == 1000  # 3001 / 3 → 1000


def test_cmup_inverse_a_l_annulation():
    assert reverse_weighted_average_cost(20, 1250, 10, 15000) == 1000
    assert reverse_weighted_average_cost(10, 1250, 10, 15000) == 1250  # stock vidé
    assert reverse_weighted_average_cost(12, 100, 10, 15000) == 100  # ventes intercalées


def _payload(**kw):
    base = dict(exchange_rate=None, original_amount=None, original_currency="XOF")
    base.update(kw)
    return SimpleNamespace(**base)


def test_devise(monkeypatch):
    monkeypatch.setattr(purchase_rules, "operation_currency", lambda db: "XOF")
    check_currency(None, _payload(original_amount=100, original_currency="EUR",
                                  exchange_rate=Decimal("655.957")), 65596)
    with pytest.raises(HTTPException):
        check_currency(None, _payload(original_amount=100, original_currency="EUR",
                                      exchange_rate=Decimal("655.957")), 50000)
    for rate in (Decimal("0"), Decimal("-1")):
        with pytest.raises(HTTPException):
            check_currency(None, _payload(original_amount=100, original_currency="EUR",
                                          exchange_rate=rate), 0)
    check_currency(None, _payload(original_amount=5000), 5000)


def test_feu_unique():
    assert traffic_light(stock=0, threshold=0, days_of_cover=None, recommended_quantity=0) == "red"
    assert traffic_light(stock=3, threshold=0, days_of_cover=1.5, recommended_quantity=5) == "red"
    assert traffic_light(stock=30, threshold=0, days_of_cover=20, recommended_quantity=14) == "orange"
    assert traffic_light(stock=3, threshold=3, days_of_cover=None, recommended_quantity=0) == "orange"
    assert traffic_light(stock=50, threshold=3, days_of_cover=60, recommended_quantity=0) == "green"


def test_parite_fixe_cfa():
    assert fixed_parity_rate("EUR", "XOF") == Decimal("655.957")
    assert fixed_parity_rate("eur", "XAF") == Decimal("655.957")
    assert fixed_parity_rate("XOF", "XAF") == Decimal("1")
    assert abs(fixed_parity_rate("XOF", "EUR") * Decimal("655.957") - 1) < Decimal("1e-9")
    assert fixed_parity_rate("USD", "XOF") is None
