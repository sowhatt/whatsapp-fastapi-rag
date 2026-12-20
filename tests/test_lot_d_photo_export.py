"""Lot D : erreurs de lecture photo (422 / 503) et dates locales de l'export."""
import asyncio
import io
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import openai
import pytest
from fastapi import HTTPException, UploadFile

import app.routers.pwa_sale_photo as photo_router
import app.services.expense_scan_service as scan
from app.routers.pwa_exports import _local, _status_label
from app.services import sale_photo_service as svc

JPEG = b"\xff\xd8\xff" + b"0" * 64
REQ = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")


def _status(cls, code):
    return cls("x", response=httpx.Response(code, request=REQ), body=None)


class _Client:
    def __init__(self, exc=None, content=None):
        def create(**_):
            if exc is not None:
                raise exc
            msg = SimpleNamespace(content=content)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


UNAVAILABLE = [
    _status(openai.AuthenticationError, 401),
    _status(openai.RateLimitError, 429),
    _status(openai.InternalServerError, 500),
    _status(openai.APIStatusError, 503),
    openai.APIConnectionError(request=REQ),
    openai.APITimeoutError(request=REQ),
    scan.ExpenseScanError("OPENAI_API_KEY manquante"),
]


@pytest.mark.parametrize("exc", UNAVAILABLE, ids=lambda e: type(e).__name__)
def test_fournisseur_indisponible(monkeypatch, exc):
    monkeypatch.setattr(scan, "_get_client", lambda: _Client(exc=exc))
    with pytest.raises(svc.SalePhotoUnavailable):
        svc.analyze_sale_photo(JPEG, "image/jpeg")


@pytest.mark.parametrize("kwargs", [
    dict(content="pas du json"),
    dict(content='{"lines": "nope"}'),
    dict(exc=_status(openai.BadRequestError, 400)),
])
def test_photo_illisible(monkeypatch, kwargs):
    monkeypatch.setattr(scan, "_get_client", lambda: _Client(**kwargs))
    with pytest.raises(svc.SalePhotoError) as info:
        svc.analyze_sale_photo(JPEG, "image/jpeg")
    assert not isinstance(info.value, svc.SalePhotoUnavailable)


class _Query:
    def filter(self, *a, **k):
        return self

    def first(self):
        return SimpleNamespace(id=1)


def _call(monkeypatch, analyze):
    monkeypatch.setattr(photo_router, "get_current_merchant", lambda db: 1)
    monkeypatch.setattr(photo_router, "get_current_shop_id", lambda db: 1)
    monkeypatch.setattr(photo_router, "analyze_sale_photo", analyze)
    db = SimpleNamespace(query=lambda *a: _Query())
    upload = UploadFile(file=io.BytesIO(JPEG), filename="r.jpg")
    with pytest.raises(HTTPException) as info:
        asyncio.run(photo_router.extract_sale_photo(upload, db, None))
    return info.value


def _raise(exc):
    def analyze(*_):
        raise exc
    return analyze


def test_endpoint_503_service_indisponible(monkeypatch):
    err = _call(monkeypatch, _raise(svc.SalePhotoUnavailable("x")))
    assert err.status_code == 503
    assert "ta photo n'est pas en cause" in err.detail


def test_endpoint_422_photo_illisible(monkeypatch):
    err = _call(monkeypatch, _raise(svc.SalePhotoError("x")))
    assert err.status_code == 422
    assert err.detail == "Lecture impossible. Réessaie avec une photo plus nette."


def test_endpoint_422_sans_ligne(monkeypatch):
    err = _call(monkeypatch, lambda *_: svc.normalize_sale_photo({"lines": []}))
    assert err.status_code == 422


def test_date_locale_benin():
    tz = ZoneInfo("Africa/Porto-Novo")
    assert _local(datetime(2026, 11, 18, 22, 30), tz) == "2026-11-18 23:30"
    assert _local(datetime(2026, 11, 18, 23, 30), tz) == "2026-11-19 00:30"
    assert _local(None, tz) == ""


def test_statut_libelle():
    assert _status_label("paid") == "payée"
    assert _status_label("partial") == "partiellement payée"
    assert _status_label("credit") == "à crédit"
    assert _status_label("cancelled") == "annulée"
    assert _status_label("paid", is_sale=False) == "payé"
    assert _status_label("inconnu") == "inconnu"
