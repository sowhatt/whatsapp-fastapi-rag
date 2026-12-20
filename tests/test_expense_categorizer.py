import json
from types import SimpleNamespace

import pytest

from app.services import expense_scan_service
from app.services.expense_categorizer import categorize, guess_from_text, normalize_category


@pytest.mark.parametrize("raw,expected", [
    ("restauration", "restauration"), ("Restauration", "restauration"), ("RESTAURATION ", "restauration"),
    ("restaurant", "restauration"), ("Repas", "restauration"), ("Électricité", "electricite"),
    ("electricity", "electricite"), ("Fuel", "carburant"), ("inconnu", None), (None, None),
])
def test_normalize_category(raw, expected):
    assert normalize_category(raw) == expected


@pytest.mark.parametrize("text,expected", [
    ("Facture restaurant Le Bénin Royal", "restauration"),
    ("Repas équipe au maquis", "restauration"),
    ("Déjeuner client", "restauration"),
    ("Taxi moto zémidjan Dantokpa", "transport"),
    ("Gozem course", "transport"),
    ("Plein d'essence station Oryx", "carburant"),
    ("Plein d’essence", "carburant"),
    ("Recharge SBEE prépayé", "electricite"),
    ("Facture SONEB octobre", "eau"),
    ("Loyer boutique novembre", "loyer"),
    ("Salaire vendeuse", "salaire"),
    ("Patente mairie 2026", "taxes"),
    ("Livreur commande Akpakpa", "livraison"),
    ("Sachets et emballages", "fournitures"),
    ("Achat divers", None),
])
def test_guess_from_text(text, expected):
    assert guess_from_text(text) == expected


def test_categorize_keeps_precise_model_answer_and_falls_back_on_text():
    assert categorize("transport", "Facture restaurant") == "transport"
    assert categorize("autre", "Facture restaurant") == "restauration"
    assert categorize("Restaurant") == "restauration"
    assert categorize(None, "rien de connu") == "autre"


@pytest.mark.parametrize("model_category,merchant,note", [
    ("Restauration", "Maquis Chez Tanti", None),   # majuscule : rejetée avant
    ("autre", "Restaurant La Teranga", "Addition table 4"),  # modèle hésitant
    ("restaurant", None, "Repas"),                  # synonyme
])
def test_scan_recognizes_restaurant_invoice(monkeypatch, model_category, merchant, note):
    payload = {"merchant_name": merchant, "amount": 18500, "currency": "XOF",
               "category": model_category, "note": note, "confidence": 0.9}
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]))))
    monkeypatch.setattr(expense_scan_service, "_get_client", lambda: fake)
    result = expense_scan_service.analyze_expense_image(b"img", "image/jpeg")
    assert result.category == "restauration"
