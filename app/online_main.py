import asyncio

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.db.session import SessionLocal, engine
from app.domains.core.internal.stock_schema import install_stock_reservation_schema
from app.domains.online.internal.cart_schema import install_online_cart_schema
from app.domains.online.internal.order_schema import install_online_order_schema
from app.domains.online.internal.gallery import install_gallery_schema
from app.domains.online.internal.photo_cutout import install_photo_cutout_schema, start_worker as start_photo_cutout_worker
from app.domains.online.internal.schema import install_online_schema
from app.domains.online.internal.whatsapp_alert import send_new_order_alert
from app.domains.online.public import seo_rollout
from app.domains.online.public.html_errors import is_shop_page, render_shop_error
from app.routers.health import router as health_router
from app.routers.online_admin import router as online_admin_router
from app.routers.online_admin_web import router as online_admin_web_router
from app.routers.online_public import router as online_public_router
from app.routers.online_storefront_web import router as online_storefront_web_router
from app.routers.merchant_pwa import router as merchant_pwa_router
from app.routers.merchant_api import router as merchant_api_router
from app.routers.merchant_login import router as merchant_login_router
from app.routers.shop_bridge import router as shop_bridge_router
from app.merchant.session_models import install_merchant_session_schema
from app.security import require_admin_token
from app.shared.notifications import background as notification_background
from app.shared.notifications.schema import install_online_notifications_schema
from app.shared.notifications.push_schema import install_web_push_schema
from app.shared.outbox.schema import install_outbox_schema
from app.shared.tenancy.rls import install_foundation_rls

app = FastAPI(title="Whatzabi Online")


@app.middleware("http")
async def merchant_private_responses(request, call_next):
    if not request.url.path.startswith("/merchant-api/"):
        return await call_next(request)
    try:
        response = await call_next(request)
    except Exception:
        response = JSONResponse({"detail": "Service temporairement indisponible."}, status_code=500)
    if response.status_code == 422:
        response = JSONResponse({"detail": "Requête invalide."}, status_code=422)
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Vary"] = "Cookie"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _shop_error(request, status: int, detail=None) -> HTMLResponse:
    page = render_shop_error(path=request.url.path, status=status, detail=detail)
    return HTMLResponse(page, status_code=status, headers={**seo_rollout.NOINDEX, "Cache-Control": "no-store"})


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    if is_shop_page(request.url.path) and exc.status_code != 405:
        return _shop_error(request, exc.status_code, exc.detail)
    return await http_exception_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    if is_shop_page(request.url.path):
        return _shop_error(request, 422)
    return await request_validation_exception_handler(request, exc)


@app.middleware("http")
async def hide_seo_host_by_default(request, call_next):
    """Sur l'adresse dédiée au référencement, seules les boutiques ouvertes sont visibles de Google."""
    response = await call_next(request)
    if seo_rollout.is_seo_host(request.headers.get("host")) and not getattr(request.state, "online_indexable", False):
        response.headers.update(seo_rollout.NOINDEX)
    return response


@app.on_event("startup")
def ensure_online_schema() -> None:
    # Online owns only additive Online/Core-foundation tables.
    # No legacy Shop migration or Shop router is executed here.
    with engine.begin() as connection:
        install_foundation_rls(connection)
        install_outbox_schema(connection)
        install_online_notifications_schema(connection)
        install_web_push_schema(connection)
        install_online_schema(connection)
        install_online_cart_schema(connection)
        install_online_order_schema(connection)
        install_stock_reservation_schema(connection)
        install_merchant_session_schema(connection)
        install_photo_cutout_schema(connection)
        install_gallery_schema(connection)


@app.on_event("startup")
async def start_notification_delivery() -> None:
    interval = notification_background.interval_seconds()
    if interval is not None:
        app.state.notification_task = asyncio.create_task(
            notification_background.run_forever(interval, on_new_order=send_new_order_alert))


@app.on_event("startup")
def start_photo_cutouts() -> None:
    app.state.photo_cutout_stop = start_photo_cutout_worker(SessionLocal)


@app.on_event("shutdown")
def stop_photo_cutouts() -> None:
    stop = getattr(app.state, "photo_cutout_stop", None)
    if stop is not None:
        stop.set()


@app.on_event("shutdown")
async def stop_notification_delivery() -> None:
    task = getattr(app.state, "notification_task", None)
    if task is not None:
        task.cancel()


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(merchant_pwa_router)
app.include_router(merchant_api_router)
app.include_router(merchant_login_router)
app.include_router(shop_bridge_router)
app.include_router(online_public_router)
app.include_router(online_storefront_web_router)
app.include_router(online_admin_web_router)
app.include_router(
    online_admin_router,
    dependencies=[Depends(require_admin_token)],
)
