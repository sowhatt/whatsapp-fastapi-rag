"""Lot A : fenêtre de date déclarée (M3) et garde-fou du script de rapprochement (C1)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.rbac import current_has_permission, has_permission, is_owner_or_internal
from app.services.payment_dates import check_declared_moment
from scripts.reconcile_customer_debt import main as reconcile


def db(role=None):
    info = {} if role is None else {"pwa_user_id": 1, "pwa_role": role}
    return SimpleNamespace(info=info)


def ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


def test_new_permissions_owner_manager_only():
    for perm in ("sale.backdate", "sale.price_override"):
        assert has_permission("OWNER", perm) and has_permission("MANAGER", perm)
        assert not has_permission("SELLER", perm)
    assert is_owner_or_internal(db()) and is_owner_or_internal(db("OWNER"))
    assert not is_owner_or_internal(db("MANAGER"))
    assert current_has_permission(db(), "sale.backdate")


def test_seller_window():
    check_declared_moment(db("SELLER"), ago(hours=71), "La date")
    check_declared_moment(db("SELLER"), ago(minutes=-4), "La date")
    with pytest.raises(HTTPException) as e:
        check_declared_moment(db("SELLER"), ago(days=10), "La date")
    assert e.value.status_code == 403 and "72 heures" in e.value.detail
    with pytest.raises(HTTPException) as e:
        check_declared_moment(db("SELLER"), ago(minutes=-10), "La date")
    assert e.value.status_code == 400


def test_owner_and_manager_may_backdate():
    check_declared_moment(db("OWNER"), ago(days=40), "La date")
    check_declared_moment(db("MANAGER"), ago(days=40), "La date")
    check_declared_moment(db(), ago(days=40), "La date")


def test_reconcile_refuses_other_database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u@h/vraie_base")
    assert reconcile(["--database-name", "autre_base"]) == 2
