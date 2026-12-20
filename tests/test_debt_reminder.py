from datetime import date

from app.services.debt_reminder import reminder_message, whatsapp_number, whatsapp_url


def test_numeros_benin_et_international():
    assert whatsapp_number("0197123456", "BJ") == "2290197123456"
    assert whatsapp_number("97 12 34 56", "BJ") == "22997123456"
    assert whatsapp_number("+229 01 97 12 34 56", "BJ") == "2290197123456"
    assert whatsapp_number("0022997123456", "BJ") == "22997123456"
    assert whatsapp_number("22997123456", "BJ") == "22997123456"
    assert whatsapp_number("06 12 34 56 78", "FR") == "33612345678"
    assert whatsapp_number("", "BJ") is None
    assert whatsapp_number("123", "BJ") is None


def test_message_selon_echeance():
    common = dict(customer_name="Awa", shop_name="Chez Jo", sale_date=date(2026, 11, 10),
                  remaining=12500, currency="XOF", today=date(2026, 11, 21))
    late = reminder_message(due_date=date(2026, 11, 18), **common)
    assert late.startswith("Bonjour Awa,")
    assert "500 FCFA" in late and "votre achat du 10 novembre 2026" in late
    assert "n°" not in late
    assert "était à régler le 18 novembre 2026" in late
    assert "aujourd’hui" in reminder_message(due_date=date(2026, 11, 21), **common)
    assert "est à régler le 2 décembre 2026" in reminder_message(due_date=date(2026, 12, 2), **common)
    assert "reste à régler" in reminder_message(due_date=None, **common)
    sans_date = reminder_message(due_date=None, **{**common, "sale_date": None})
    assert "sur votre achat," in sans_date and "n°" not in sans_date


def test_url_encodee():
    url = whatsapp_url("22997123456", "Bonjour Awa,\nmerci & à bientôt")
    assert url.startswith("https://wa.me/22997123456?text=Bonjour%20Awa%2C%0A")
    assert "%26" in url
