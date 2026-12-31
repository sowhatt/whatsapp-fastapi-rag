"""Whatzabi Services : une application distincte (nom, icône, couleur) servie par le même serveur."""
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.auth import router
from app.services.pwa_apps import SERVICES_COLOR, recolor

PWA = Path(__file__).resolve().parents[1] / "app" / "pwa"


def _client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _assets(html):
    return set(re.findall(r'"(/auth/[^"]+\.(?:js|css|webmanifest|svg|png)[^"]*)"', html))


def test_services_app_has_its_own_identity_and_the_shop_app_is_unchanged():
    c = _client()
    page, shop = c.get("/auth/metiers").text, c.get("/auth/app").text
    assert "<title>Whatzabi Services</title>" in page and '<body data-app="services">' in page
    assert "/auth/metiers.webmanifest" in page and "/auth/manifest.webmanifest" not in page
    assert shop == (PWA / "index.html").read_text(encoding="utf-8")
    assert "<title>Whatzabi</title>" in shop and "<body>" in shop


def test_every_asset_exists_and_opens_offline():
    c, sw = _client(), (PWA / "sw.js").read_text(encoding="utf-8")
    assets = _assets(c.get("/auth/metiers").text)
    assert len(assets) > 25
    for url in assets:
        assert c.get(url).status_code == 200, url
        if not url.endswith(".png"):  # icône lue par le téléphone à l'installation seulement
            assert f"'{url}'" in sw, url
    assert "'/auth/metiers'," in sw


def test_manifest_installs_as_a_separate_app():
    c = _client()
    ours, shop = c.get("/auth/metiers.webmanifest").json(), c.get("/auth/manifest.webmanifest").json()
    assert ours["start_url"] == ours["id"] == "/auth/metiers" != shop["start_url"]
    assert ours["theme_color"] == SERVICES_COLOR
    for icon in ours["icons"]:
        assert c.get(icon["src"]).status_code == 200


def test_only_the_whatzabi_green_changes():
    assert "#0f766e" not in recolor("a{color:#0f766e}")
    kept = "a{color:#fff;background:#b42318;border:1px solid #25d366;box-shadow:0 0 1px rgba(0,0,0,.2)}"
    assert recolor(kept) == kept
    c = _client()
    assert c.get("/auth/styles.css").text == (PWA / "styles.css").read_text(encoding="utf-8")
    assert "#0f766e" not in c.get("/auth/styles.css?app=metiers").text
