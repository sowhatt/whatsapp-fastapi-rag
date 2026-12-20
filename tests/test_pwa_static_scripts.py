"""Chaque script de la PWA doit être servi : le serveur a une route par fichier."""
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.auth import router

PWA = Path("app/pwa")


def test_every_script_referenced_by_index_html_is_served():
    html = (PWA / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script src="/auth/([\w.-]+\.js)', html)
    assert "inventory.js" in scripts
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    missing = [name for name in scripts if client.get(f"/auth/{name}").status_code != 200]
    assert missing == []


def test_every_script_precached_by_the_service_worker_is_served():
    sw = (PWA / "sw.js").read_text(encoding="utf-8")
    scripts = re.findall(r"'/auth/([\w.-]+\.js)", sw)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    missing = [name for name in scripts if client.get(f"/auth/{name}").status_code != 200]
    assert missing == []
"""Chaque script de la PWA doit être servi : le serveur a une route par fichier."""
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.auth import router

PWA = Path("app/pwa")


def test_every_script_referenced_by_index_html_is_served():
    html = (PWA / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script src="/auth/([\w.-]+\.js)', html)
    assert "inventory.js" in scripts
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    missing = [name for name in scripts if client.get(f"/auth/{name}").status_code != 200]
    assert missing == []


def test_every_script_precached_by_the_service_worker_is_served():
    sw = (PWA / "sw.js").read_text(encoding="utf-8")
    scripts = re.findall(r"'/auth/([\w.-]+\.js)", sw)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    missing = [name for name in scripts if client.get(f"/auth/{name}").status_code != 200]
    assert missing == []
