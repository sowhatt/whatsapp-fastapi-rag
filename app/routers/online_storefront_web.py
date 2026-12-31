import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domains.online.public import read_public_catalog, read_public_product_by_slug, read_public_store
from app.domains.online.public.storefront import store_has_new_look
from app.domains.online.public.checkout import read_public_order
from app.domains.online.public.seo_discovery import list_indexable_paths
from app.domains.online.public import seo_rollout
from app.domains.online.public.seo_content import currency_label
from app.domains.online.public.html_storefront import render_product_page, render_store_page
from app.domains.online.public.html_vitrine import category_slug, render_vitrine, render_vitrine_product
from app.domains.online.public.service_assets import SERVICE_CSS, SERVICE_JS
from app.domains.online.public.vitrine_assets import VITRINE_CSS, VITRINE_JS
from app.domains.online.public.html_order_tracking import render_order_tracking_page
from app.domains.online.public.storefront_assets import STOREFRONT_CSS, STOREFRONT_JS

router = APIRouter(tags=["online-storefront-web"])

def _page(html: str, *, slug: str, request: Request, new_look: bool = False) -> HTMLResponse:
    """Boutique ouverte à Google : aucune consigne. Nouvelle présentation non ouverte : cachée partout."""
    if seo_rollout.is_indexable(slug):
        request.state.online_indexable = True
    elif new_look:
        return HTMLResponse(html, headers=seo_rollout.NOINDEX)
    return HTMLResponse(html)


def _store_base_url(slug: str, request: Request) -> str:
    """Une boutique enrichie a une seule adresse officielle, quel que soit le domaine visité."""
    if seo_rollout.is_enriched(slug):
        return seo_rollout.seo_base_url() or _base_url(request)
    return _base_url(request)


def _base_url(request: Request) -> str:
    explicit_base_url = (os.getenv("ONLINE_PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if explicit_base_url:
        return explicit_base_url

    base_url = str(request.base_url).rstrip("/")
    _, rest = base_url.split("://", 1)

    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    if forwarded_proto in {"http", "https"}:
        return f"{forwarded_proto}://{rest}"

    forwarded = request.headers.get("forwarded") or ""
    for part in forwarded.split(";"):
        key, sep, value = part.strip().partition("=")
        if sep and key.lower() == "proto":
            proto = value.strip().strip('"').lower()
            if proto in {"http", "https"}:
                return f"{proto}://{rest}"

    if (os.getenv("APP_ENV") or "").strip().lower() in {"staging", "production", "prod"}:
        return f"https://{rest}"

    return base_url

@router.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def online_home(request: Request):
    """L'adresse des boutiques sans nom de boutique mène au site de Whatzabi (temporaire : 302)."""
    target = seo_rollout.home_redirect_url()
    if target is None or not seo_rollout.is_seo_host(request.headers.get("host")):
        raise HTTPException(404)
    return RedirectResponse(target, status_code=302)


@router.get("/shop/media/{name}")
def shop_media(name: str):
    """Photos de boutique servies par l'application (le bucket reste privé). Les noms sont des UUID non devinables."""
    from app.domains.online.internal import media_storage
    from app.domains.online.internal.media_service import KEY_RE

    storage = media_storage.get_storage()
    if storage is None or not KEY_RE.match(name):
        raise HTTPException(404)
    try:
        found = storage.get(name)
    except media_storage.StorageError:
        raise HTTPException(503) from None
    if found is None:
        raise HTTPException(404)
    body, content_type = found
    return Response(body, media_type=content_type if content_type.startswith("image/") else "application/octet-stream",
                    headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@router.get("/shop/{slug}", response_class=HTMLResponse)
def online_store_page(slug: str, request: Request, q: str | None = Query(default=None, max_length=100), db: Session = Depends(get_db)):
    try:
        payload = read_public_catalog(slug=slug, db=db, query=q, limit=48, offset=0)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if payload is None:
        raise HTTPException(status_code=404, detail="Boutique introuvable")
    slug = payload["store"]["slug"]
    if store_has_new_look(slug=slug, db=db):
        products = payload["products"]
        everything = read_public_catalog(slug=slug, db=db, limit=200)["products"] if q else products
        return _page(render_vitrine(
            store=payload["store"], products=products, categories=_categories(everything),
            base_url=_store_base_url(slug, request), query=q), slug=slug, request=request, new_look=True)
    return _page(render_store_page(
        store=payload["store"], products=payload["products"], base_url=_base_url(request)), slug=slug, request=request)


def _categories(products: list[dict]) -> list[str]:
    return list(dict.fromkeys(p["category"] for p in products if p.get("category")))


@router.get("/shop/{slug}/rayon/{name}", response_class=HTMLResponse)
def online_category_page(slug: str, name: str, request: Request, db: Session = Depends(get_db)):
    """Page d'un rayon : réservée aux boutiques à la nouvelle présentation."""
    if read_public_store(slug=slug, db=db) is None:
        raise HTTPException(status_code=404, detail="Boutique introuvable")
    if not store_has_new_look(slug=slug, db=db):
        raise HTTPException(status_code=404, detail="Rayon introuvable")
    try:
        payload = read_public_catalog(slug=slug, db=db, limit=200)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    categories = _categories(payload["products"]) if payload else []
    category = next((c for c in categories if category_slug(c) == name), None)
    if category is None:
        raise HTTPException(status_code=404, detail="Rayon introuvable")
    return _page(render_vitrine(
        store=payload["store"], products=[p for p in payload["products"] if p.get("category") == category],
        categories=categories, category=category, base_url=_store_base_url(slug, request)), slug=slug, request=request, new_look=True)

@router.get("/shop/{slug}/p/{product_slug}", response_class=HTMLResponse)
def online_product_page(slug: str, product_slug: str, request: Request, db: Session = Depends(get_db)):
    store = read_public_store(slug=slug, db=db)
    if store is None:
        raise HTTPException(status_code=404, detail="Boutique introuvable")
    try:
        product = read_public_product_by_slug(slug=slug, product_slug=product_slug, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if product is None:
        raise HTTPException(status_code=404, detail="Produit introuvable")
    slug = store["slug"]
    if store_has_new_look(slug=slug, db=db):
        others = read_public_catalog(slug=slug, db=db, limit=12)["products"]
        return _page(render_vitrine_product(
            store=store, product=product, others=others, base_url=_store_base_url(slug, request)), slug=slug, request=request, new_look=True)
    return _page(render_product_page(store=store, product=product, base_url=_base_url(request)), slug=slug, request=request)

@router.get("/shop/assets/storefront.css")
def online_storefront_css():
    return Response(content=STOREFRONT_CSS, media_type="text/css", headers={"Cache-Control":"public, max-age=3600"})

@router.get("/shop/assets/vitrine.css")
def online_vitrine_css():
    return Response(content=VITRINE_CSS, media_type="text/css", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/shop/assets/vitrine.js")
def online_vitrine_js():
    return Response(content=VITRINE_JS, media_type="application/javascript", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/shop/assets/services.css")
def online_services_css():
    return Response(content=SERVICE_CSS, media_type="text/css", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/shop/assets/services.js")
def online_services_js():
    return Response(content=SERVICE_JS, media_type="application/javascript", headers={"Cache-Control": "public, max-age=3600"})


_DEMO_IMAGES = {path.stem: path for path in (Path(__file__).parents[1] / "domains/online/public/demo_images").glob("*.jpg")}


@router.get("/shop/assets/demo/{name}.jpg")
def online_demo_image(name: str):
    """Photos de la boutique de démonstration (auteurs des photos libres dans demo_credits)."""
    if name not in _DEMO_IMAGES:
        raise HTTPException(404)
    return Response(content=_DEMO_IMAGES[name].read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/shop/assets/storefront.js")
def online_storefront_js():
    return Response(content=STOREFRONT_JS, media_type="application/javascript", headers={"Cache-Control":"public, max-age=3600"})


@router.get("/sitemap.xml")
def online_sitemap(request: Request, db: Session = Depends(get_db)):
    base_url = _base_url(request)
    enriched = seo_rollout.enriched_slugs()
    if seo_rollout.is_seo_host(request.headers.get("host")):
        base_url = seo_rollout.seo_base_url()
        paths = list_indexable_paths(db=db, only=frozenset(s for s in enriched if seo_rollout.is_indexable(s)))
    else:
        paths = list_indexable_paths(db=db, without=enriched, before=seo_rollout.new_look_since())
    urls = [
        f"<url><loc>{base_url}{path}</loc></url>"
        for path in paths
    ]
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(urls)
        + "</urlset>"
    )
    return Response(
        content=xml,
        media_type="application/xml",
        headers={"Cache-Control": "public, max-age=900"},
    )


@router.get("/robots.txt")
def online_robots(request: Request):
    base_url = _base_url(request)
    if seo_rollout.is_seo_host(request.headers.get("host")):
        base_url = seo_rollout.seo_base_url()
    content = (
        "User-agent: *\n"
        "Allow: /shop/\n"
        "Disallow: /online-admin/\n"
        "Disallow: /online/\n"
        f"Sitemap: {base_url}/sitemap.xml\n"
    )
    return Response(
        content=content,
        media_type="text/plain",
        headers={"Cache-Control": "public, max-age=900"},
    )



@router.get("/shop/{slug}/order/{reference}", response_class=HTMLResponse)
def online_order_tracking_page(
    slug: str,
    reference: str,
    phone: str = Query(min_length=3, max_length=40),
    db: Session = Depends(get_db),
):
    store = read_public_store(slug=slug, db=db)
    if store is None:
        raise HTTPException(status_code=404, detail="Boutique introuvable")
    try:
        order = read_public_order(
            slug=slug,
            reference=reference,
            phone=phone,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if order is None:
        raise HTTPException(status_code=404, detail="Commande introuvable")
    return HTMLResponse(
        render_order_tracking_page(
            store=store,
            order={**order, "customer_phone": phone, "currency": currency_label(str(order["currency"]))},
        ),
        headers={
            "Cache-Control": "private, no-store",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )
