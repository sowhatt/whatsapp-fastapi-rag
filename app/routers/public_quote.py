"""Page du devis envoyée au client : il lit, accepte ou refuse. Sans compte, lien secret."""
from datetime import datetime
from html import escape
from urllib.parse import parse_qs, quote as quote_path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.service_desk import Quote
from app.models.shop import Shop
from app.services import push, service_desk as desk
from app.services.trades import config_for, readable_details

router = APIRouter(tags=["devis"])

HEADERS = {
    "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
}
VISIBLE = ("sent", "accepted", "refused", "sold")
CSS = """:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f4f7f6;color:#17302d;
font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}main{max-width:560px;margin:0 auto;padding:20px 16px 48px}
.card{background:#fff;border:1px solid #dce8e5;border-radius:18px;padding:20px;margin:0 0 14px}h1{font-size:24px;line-height:1.2;margin:0 0 4px}
h2{font-size:17px;margin:0 0 10px}p{margin:0 0 8px}.muted{color:#566a67}.line{display:flex;justify-content:space-between;gap:16px;padding:12px 0;border-top:1px solid #e6eeec}
.line span:first-child{min-width:0;overflow-wrap:anywhere}.line span:last-child{white-space:nowrap;font-variant-numeric:tabular-nums}.total{font-weight:800;font-size:20px}
.state{border-radius:14px;padding:14px 16px;font-weight:700;margin:0 0 14px;background:#e8f3f1;color:#0c5f58}.state.no{background:#fdecea;color:#912018}
form{display:grid;gap:10px}button{min-height:52px;border-radius:14px;border:0;font:inherit;font-weight:750;background:#0f766e;color:#fff;width:100%}
button.no{background:#fff;color:#912018;border:1px solid #e3b7b2}button:focus-visible{outline:3px solid #17302d;outline-offset:2px}.notes{white-space:pre-line}"""


def _money(amount: int, currency: str) -> str:
    unit = {"XOF": "FCFA", "XAF": "FCFA", "EUR": "€"}.get(currency, currency)
    return f"{amount:,}".replace(",", "\u202f") + "\u00a0" + unit


def _load(db: Session, token: str, *, lock: bool = False) -> Quote:
    query = db.query(Quote).filter(Quote.public_token == token)
    quote = (query.with_for_update() if lock else query).first()
    if quote is None or quote.status not in VISIBLE:
        raise HTTPException(404, "Ce devis n’existe pas ou n’est plus disponible.")
    return quote


def _page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            f"<title>{escape(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>")


@router.get("/devis/{token}", response_class=HTMLResponse, include_in_schema=False)
def show_quote(token: str, db: Session = Depends(get_db)):
    try:
        quote = _load(db, token)
    except HTTPException as exc:
        return HTMLResponse(_page("Devis introuvable", f'<div class="card"><h1>Devis introuvable</h1><p>{exc.detail} '
                                  "Demandez un nouveau lien au commerçant.</p></div>"), 404, HEADERS)
    shop = db.query(Shop).filter(Shop.id == quote.shop_id).first()
    merchant = db.query(Merchant).filter(Merchant.id == quote.merchant_id).first()
    name = merchant.shop_name or shop.name
    cur = quote.currency_code
    expired = desk.quote_expired(quote, desk.shop_now(db, quote.shop_id).date())
    state = {
        "accepted": '<p class="state">Vous avez accepté ce devis. Le commerçant est prévenu.</p>',
        "sold": '<p class="state">Ce devis est accepté et enregistré par le commerçant.</p>',
        "refused": '<p class="state no">Vous avez refusé ce devis.</p>',
    }.get(quote.status, '<p class="state no">Ce devis n’est plus valable. Demandez-en un nouveau.</p>' if expired else "")
    lines = "".join(
        f'<div class="line"><span>{escape(line["label"])}'
        + (f'<br><small class="muted">{line["quantity"]} × {_money(line["unit_price"], cur)}</small>' if line["quantity"] > 1 else "")
        + f'</span><span>{_money(line["quantity"] * line["unit_price"], cur)}</span></div>'
        for line in quote.items)
    details = "".join(f'<div class="line"><span class="muted">{escape(label)}</span><span style="white-space:normal;text-align:right">'
                      f"{escape(value)}</span></div>"
                      for label, value in readable_details(quote.details, config_for(quote.trade)["quote_fields"]))
    deposit = (f'<div class="line"><span>Acompte demandé</span><span>{_money(quote.deposit_amount, cur)}</span></div>'
               if quote.deposit_amount else "")
    valid = f'<p class="muted">Valable jusqu’au {quote.valid_until:%d/%m/%Y}.</p>' if quote.valid_until else ""
    answer = (f'<div class="card"><h2>Votre réponse</h2><form method="post" action="/devis/{escape(token)}">'
              '<button name="answer" value="accepted">J’accepte ce devis</button>'
              '<button class="no" name="answer" value="refused">Je refuse</button></form></div>'
              if quote.status == "sent" and not expired else "")
    body = (f'<div class="card"><p class="muted">Devis n° {quote.number}</p><h1>{escape(name)}</h1>'
            f"<p>Pour {escape(quote.customer_name)}</p>{valid}</div>{state}"
            f'<div class="card"><h2>Détail</h2>{lines}<div class="line total"><span>Total</span>'
            f"<span>{_money(quote.total_amount, cur)}</span></div>{deposit}</div>"
            + (f'<div class="card"><h2>Votre demande</h2>{details}</div>' if details else "")
            + (f'<div class="card"><h2>Précisions</h2><p class="notes">{escape(quote.notes)}</p></div>' if quote.notes else "")
            + answer)
    return HTMLResponse(_page(f"Devis n° {quote.number} · {name}", body), headers=HEADERS)


@router.post("/devis/{token}", include_in_schema=False)
async def answer_quote(token: str, request: Request, db: Session = Depends(get_db)):
    answer = (parse_qs((await request.body())[:200].decode("ascii", "ignore")).get("answer") or [""])[0]
    if answer not in ("accepted", "refused"):
        raise HTTPException(422, "Réponse inconnue")
    try:
        quote = _load(db, token, lock=True)
    except HTTPException:
        return RedirectResponse(f"/devis/{quote_path(token)}", 303, HEADERS)
    # Déjà répondu, vendu ou expiré : la page dit pourquoi, rien ne change.
    if quote.status == "sent" and not desk.quote_expired(quote, desk.shop_now(db, quote.shop_id).date()):
        quote.status, quote.decided_at = answer, datetime.utcnow()
        payload = {
            "title": f"Devis n° {quote.number} {'accepté' if answer == 'accepted' else 'refusé'}",
            "body": f"{quote.customer_name} · {_money(quote.total_amount, quote.currency_code)}",
            "url": "/auth/app", "tag": f"quote-{quote.id}",
        }
        merchant_id = quote.merchant_id
        db.commit()
        push.notify_background(merchant_id, payload)
    return RedirectResponse(f"/devis/{quote_path(token)}", 303, HEADERS)
