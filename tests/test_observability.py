import sentry_sdk

from app.core import observability


def test_sentry_disabled_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.setattr(observability, "_initialized", False)
    assert observability.init_sentry("test") is False
    # Ne doit rien faire ni lever d'erreur quand Sentry est inactif.
    observability.capture_exception(RuntimeError("boom"))


def test_sentry_enabled_with_dsn(monkeypatch):
    calls = {}
    monkeypatch.setenv("SENTRY_DSN", "https://public@example.ingest.sentry.io/1")
    monkeypatch.setenv("APP_ENV", "recette")
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "abc")
    monkeypatch.setattr(observability, "_initialized", False)
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.update(kw))
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda *a: None)
    try:
        assert observability.init_sentry("test") is True
    finally:
        monkeypatch.setattr(observability, "_initialized", False)
    assert calls["environment"] == "recette"
    assert calls["send_default_pii"] is False
    assert calls["traces_sample_rate"] == 0.1


def test_scrub_event_removes_sensitive_data():
    event = {
        "request": {
            "headers": {"Authorization": "Bearer x", "Cookie": "s=1", "Accept": "json"},
            "cookies": {"s": "1"},
            "data": {"phone": "22990000000"},
            "query_string": "hub.verify_token=secret",
        }
    }
    out = observability._scrub_event(event, None)
    req = out["request"]
    assert req["headers"]["Authorization"] == "[Filtered]"
    assert req["headers"]["Cookie"] == "[Filtered]"
    assert req["headers"]["Accept"] == "json"
    assert "cookies" not in req and "data" not in req and "query_string" not in req
