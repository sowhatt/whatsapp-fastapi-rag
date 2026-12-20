"""Garde-fou : le stock ne s'écrit que par app/services/stock_ledger.py.

Si ce test échoue, un nouveau code modifie le stock ou crée un mouvement sans passer
par l'écrivain unique : le journal cesserait d'expliquer le stock, et l'inventaire
ne pourrait plus distinguer une erreur d'un vol. Passer par `apply_stock_movement`
ou `set_stock_level`.
"""
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
ALLOWED = {
    "services/stock_ledger.py",          # l'écrivain unique
    "services/shop_context_service.py",  # définition de adjust_stock (bas niveau)
    "models/stock_movement.py",          # définition du modèle
}
FORBIDDEN = re.compile(r"\b(adjust_stock|set_shop_stock|StockMovement)\s*\(")


def test_le_stock_ne_s_ecrit_que_par_l_ecrivain_unique():
    violations = []
    for path in APP.rglob("*.py"):
        relative = path.relative_to(APP).as_posix()
        if relative in ALLOWED:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if FORBIDDEN.search(code) and not code.lstrip().startswith(("def ", "class ")):
                violations.append(f"app/{relative}:{number}: {line.strip()}")
    assert not violations, "Écriture directe du stock :\n" + "\n".join(violations)
