import pytest
from pydantic import ValidationError

from app.schemas.payment import PaymentCreate
from app.services.payment_channels import PaymentChannelError, guess_channel, validate_channel


@pytest.mark.parametrize("raw,expected", [
    ("cash", "cash"), ("Espèces", "cash"), ("especes", "cash"),
    ("mtn_momo", "mobile_money"), ("moov_money", "mobile_money"), ("mobile_money", "mobile_money"),
    ("bank", "bank_transfer"), ("virement", "bank_transfer"), ("carte", "card"), ("card", "card"),
])
def test_alias_normalises(raw, expected):
    assert validate_channel(raw) == expected


def test_canal_inconnu_refuse():
    with pytest.raises(PaymentChannelError):
        validate_channel("n_importe_quoi")
    with pytest.raises(ValidationError, match="Moyen de paiement inconnu"):
        PaymentCreate(sale_id=1, amount=10, channel="n_importe_quoi")


def test_bot_texte_libre():
    assert guess_channel("payé par MTN") == "mobile_money"
    assert guess_channel("unknown") == "cash"
