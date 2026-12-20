"""La table des droits de la PWA doit rester identique à app/rbac.py."""
import re
from pathlib import Path

from app.rbac import ROLE_PERMISSIONS, has_permission


def _pwa_table() -> dict[str, set[str]]:
    src = Path("app/pwa/app.js").read_text(encoding="utf-8")
    block = re.search(r"const ROLE_PERMISSIONS = \{(.*?)\n\};", src, re.S).group(1)
    table = {}
    for role, body in re.findall(r"(\w+): \[(.*?)\]", block, re.S):
        table[role] = set(re.findall(r"'([^']+)'", body))
    return table


def test_pwa_et_serveur_identiques():
    assert _pwa_table() == {role: set(perms) for role, perms in ROLE_PERMISSIONS.items()}


def test_separation_des_droits():
    assert not has_permission("SELLER", "product.barcode")
    assert not has_permission("STOCK_MANAGER", "product.price")
    assert has_permission("STOCK_MANAGER", "stock.adjust")
    assert has_permission("STOCK_MANAGER", "product.barcode")
    for perm in ("product.price", "settings.update", "currency.update", "expense.create"):
        assert has_permission("MANAGER", perm)
        assert not has_permission("SELLER", perm)
