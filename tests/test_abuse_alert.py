"""Alerte de scraping : seuil, anti-spam, clé par compte, push optionnel, jamais bloquant."""
import jwt
import pytest

from app.services import abuse_alert as a


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    a.reset()
    monkeypatch.setenv("SCRAPE_ALERT_MAX_REQUESTS", "5")
    monkeypatch.setenv("SCRAPE_ALERT_WINDOW_SECONDS", "60")
    monkeypatch.setenv("SCRAPE_ALERT_COOLDOWN_SECONDS", "600")
    monkeypatch.delenv("SCRAPE_ALERT_ENABLED", raising=False)
    yield
    a.reset()


def test_alerte_au_seuil_puis_silence_pendant_le_delai():
    infos = [a.record("ip:1.2.3.4", "/pwa/products/7", "1.2.3.4", now=i) for i in range(5)]
    assert infos[:4] == [None] * 4
    assert infos[4]["count"] == 5 and infos[4]["top_paths"][0] == ("/pwa/products/{id}", 5)
    assert all(a.record("ip:1.2.3.4", "/pwa/products/8", "1.2.3.4", now=10 + i) is None for i in range(20))
    assert a.record("ip:1.2.3.4", "/pwa/products/9", "1.2.3.4", now=700) is None  # fenêtre vidée
    assert len(a.recent_alerts) == 1


def test_trafic_normal_et_lent_ne_declenche_rien():
    assert all(a.record("compte:1:2", "/pwa/sales", "9.9.9.9", now=i * 20) is None for i in range(50))


def test_desactivation(monkeypatch):
    monkeypatch.setenv("SCRAPE_ALERT_ENABLED", "0")
    assert not a.enabled()
    assert all(a.record("ip:x", "/p", "x", now=i) is None for i in range(30))


def test_statique_et_sante_ne_comptent_pas():
    assert not a.should_count("GET", "/auth/app.js")
    assert not a.should_count("GET", "/health/db")
    assert not a.should_count("OPTIONS", "/pwa/sales")
    assert a.should_count("GET", "/pwa/sales")


def test_cle_par_compte_ou_ip():
    tok = jwt.encode({"merchant_id": 4, "sub": "4", "user_id": 9}, "x", algorithm="HS256")
    assert a.account_key(f"Bearer {tok}", "1.1.1.1") == "compte:commerçant 4:utilisateur 9"
    assert a.account_key("Bearer n'importe quoi", "1.1.1.1") == "ip:1.1.1.1"
    assert a.account_key(None, "1.1.1.1") == "ip:1.1.1.1"
    assert a.client_ip({"x-forwarded-for": "5.6.7.8, 10.0.0.1"}, "10.0.0.1") == "5.6.7.8"


def test_push_seulement_si_commercant_configure(monkeypatch):
    sent = []
    from app.services import push
    monkeypatch.setattr(push, "notify_background", lambda mid, payload, exclude_user_id=None: sent.append((mid, payload)))
    info = {"key": "ip:1", "count": 9, "window_seconds": 300, "top_paths": [("/pwa/x", 9)]}
    a.push_alert(info)
    assert sent == []
    monkeypatch.setenv("SCRAPE_ALERT_MERCHANT_ID", "3")
    a.push_alert(info)
    assert sent[0][0] == 3 and "9 requêtes" in sent[0][1]["body"]
