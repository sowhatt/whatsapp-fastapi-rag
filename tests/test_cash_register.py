from app.services.cash_register import expected_cash
from app.rbac import ROLE_PERMISSIONS


def test_expected_cash_formula():
    m = {"receipts": 10000, "other_income": 500, "expenses": 2000, "suppliers": 3000, "refunds": 1000}
    assert expected_cash(5000, m) == 5000 + 10000 + 500 - 2000 - 3000 - 1000


def test_cash_permissions_by_role():
    assert {"cash.open", "cash.close"} <= ROLE_PERMISSIONS["SELLER"]
    assert {"cash.open", "cash.close"} <= ROLE_PERMISSIONS["MANAGER"]
    # La validation d'un écart est réservée au propriétaire (qui a "*").
    for role in ("MANAGER", "SELLER", "STOCK_MANAGER", "ACCOUNTANT"):
        assert "cash.review" not in ROLE_PERMISSIONS[role]


def test_closing_message_helpers():
    from app.services.debt_reminder import money
    assert money(12500, "XOF") == "12 500 FCFA"
