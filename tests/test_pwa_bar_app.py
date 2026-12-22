"""Whatzabi Bar : une application distincte (nom, icône, manifeste) servie par le même serveur."""
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.auth import router


def _client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_bar_app_has_its_own_identity_and_shop_app_is_unchanged():
    c = _client()
    bar = c.get("/auth/bar")
    assert bar.status_code == 200
    assert "<title>Whatzabi Bar</title>" in bar.text
    assert '<body data-app="bar">' in bar.text
    assert "/auth/bar-manifest.webmanifest" in bar.text and "/auth/manifest.webmanifest" not in bar.text
    shop = c.get("/auth/app").text
    assert "<title>Whatzabi</title>" in shop and "data-app" not in shop.split("<body", 1)[1][:30]


def test_bar_manifest_installs_as_a_separate_app():
    c = _client()
    bar = c.get("/auth/bar-manifest.webmanifest").json()
    shop = c.get("/auth/manifest.webmanifest").json()
    assert bar["name"] == "Whatzabi Bar" and bar["start_url"] == "/auth/bar" and bar["id"] == "/auth/bar"
    assert bar["start_url"] != shop["start_url"] and bar["icons"][0]["src"] != shop["icons"][0]["src"]
    assert c.get(bar["icons"][0]["src"]).status_code == 200


def test_service_worker_precaches_the_bar_entry():
    sw = Path("app/pwa/sw.js").read_text(encoding="utf-8")
    for url in ("/auth/bar'", "/auth/bar-manifest.webmanifest'", "/auth/bar-icon.svg'"):
        assert url in sw


def test_no_merge_conflict_markers_in_shipped_files():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    bad = []
    for folder in ("app", "migrations", "tests"):
        for path in (root / folder).rglob("*"):
            if path.suffix in {".py", ".js", ".html", ".css", ".sql", ".webmanifest", ".svg"} and path.is_file():
                for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if line.startswith(("<<<<<<< ", ">>>>>>> ")) or line == "=======" :
                        bad.append(f"{path.relative_to(root)}:{n}")
    assert not bad, bad
