"""Page du devis envoyée au client : il lit, accepte ou refuse, puis suit sa commande. Sans compte, lien secret."""
import json
from datetime import datetime
from html import escape
from urllib.parse import parse_qs, quote as quote_path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.merchant import Merchant
from app.models.service_desk import Quote, QuoteFollower
from app.models.shop import Shop
from app.services import push, service_desk as desk
from app.services.trades import config_for, readable_details, stages_of

router = APIRouter(tags=["devis"])

HEADERS = {
    "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
}
VISIBLE = ("sent", "accepted", "refused", "sold")
CSS = """:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f4f7f6;color:#17302d;
font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}main{max-width:560px;margin:0 auto;padding:20px 16px 48px}
.card{background:#fff;border:1px solid #dce8e5;border-radius:18px;padding:20px;margin:0 0 14px}h1{font-size:24px;line-height:1.2;margin:0 0 4px}
h2{font-size:17px;margin:0 0 10px}p{margin:0 0 8px}.muted{color:#566a67}.line{display:flex;justify-content:space-between;gap:16px;padding:12px 0;border-top:1px solid #e6eeec}
.line span:first-child{min-width:0;overflow-wrap:anywhere}.line span:last-child{white-space:nowrap;font-variant-numeric:tabular-nums}.total{font-weight:800;font-size:20px}
.state{border-radius:14px;padding:14px 16px;font-weight:700;margin:0 0 14px;background:#e8f3f1;color:#0c5f58}.state.no{background:#fdecea;color:#912018}
form{display:grid;gap:10px}button{min-height:52px;border-radius:14px;border:0;font:inherit;font-weight:750;background:#0f766e;color:#fff;width:100%}
button.no{background:#fff;color:#912018;border:1px solid #e3b7b2}button:focus-visible{outline:3px solid #17302d;outline-offset:2px}.go{display:flex;align-items:center;justify-content:center;min-height:52px;border-radius:14px;background:#e8f3f1;color:#0c5f58;font-weight:750;text-decoration:none}.notes{white-space:pre-line}[hidden]{display:none!important}
.when{font-size:20px;font-weight:800;margin:0 0 14px}.steps{list-style:none;margin:0;padding:0}.steps li{position:relative;padding:0 0 18px 34px;color:#566a67}.steps li:last-child{padding-bottom:0}
.steps li:before{content:"";position:absolute;left:3px;top:5px;width:12px;height:12px;border-radius:50%;border:2px solid #9db2ae;background:#fff}
.steps li:not(:last-child):after{content:"";position:absolute;left:10px;top:21px;bottom:-5px;width:2px;background:#d3e0dd}
.steps .past:before{background:#0f766e;border-color:#0f766e}.steps .past:after{background:#0f766e!important}
.steps .now{color:#17302d;font-weight:750}.steps .now:before{background:#0f766e;border-color:#0f766e;box-shadow:0 0 0 4px #d5eae6}.steps small{display:block;font-weight:500}"""
# Fichiers communs à toutes les commandes : sans donnée du client.
FOLLOW_JS = """(() => {
  const box = document.getElementById('prevenir'); if (!box) return;
  const button = box.querySelector('button'), say = (text) => { box.querySelector('[role=status]').textContent = text; };
  const apple = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const here = location.pathname, path = '/devis/';
  if (!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window)) {
    button.hidden = true;
    if (apple) say('Sur iPhone : touchez « Partager », puis « Sur l’écran d’accueil ». Ouvrez ensuite votre commande depuis cette icône pour recevoir l’alerte.');
    else box.hidden = true;
    return;
  }
  const on = () => { button.hidden = true; say('C’est activé : ce téléphone vous préviendra quand votre commande avance.'); };
  const send = async (sub) => {
    const { endpoint, keys } = sub.toJSON();
    const answer = await fetch(here + '/suivre', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ endpoint, keys }) });
    if (!answer.ok) throw new Error();
  };
  const bytes = (text) => { const raw = atob((text + '='.repeat((4 - text.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/')); return Uint8Array.from(raw, (c) => c.charCodeAt(0)); };
  button.addEventListener('click', async () => {
    button.disabled = true; say('');
    try {
      if (await Notification.requestPermission() !== 'granted') { say('Votre téléphone bloque les alertes. Vous pouvez les autoriser dans ses réglages.'); return; }
      await navigator.serviceWorker.register(path + 'sw.js', { scope: path });
      const reg = await navigator.serviceWorker.getRegistration(path);
      if (!reg.active) await new Promise((done) => { const w = reg.installing || reg.waiting; w.addEventListener('statechange', () => { if (w.state === 'activated') done(); }); });
      const sub = await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(box.dataset.key) });
      await send(sub); localStorage.setItem('suivi:' + here, '1'); on();
    } catch { say('L’alerte n’a pas pu être activée. Réessayez.'); } finally { button.disabled = false; }
  });
  try { if (Notification.permission === 'granted' && localStorage.getItem('suivi:' + here)) on(); } catch { /* mémoire du navigateur fermée */ }
})();"""
FOLLOW_SW = """self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('push', (event) => {
  let data = {}; try { data = event.data ? event.data.json() : {}; } catch { data = {}; }
  event.waitUntil(self.registration.showNotification(data.title || 'Votre commande', { body: data.body || '', tag: data.tag || undefined, icon: '/auth/metiers-icon.png', data: { url: data.url || '' } }));
});
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = event.notification.data?.url || '';
  if (url.startsWith('/devis/')) event.waitUntil(self.clients.openWindow(url));
});"""
MAX_FOLLOWERS = 5


def _money(amount: int, currency: str) -> str:
    unit = {"XOF": "FCFA", "XAF": "FCFA", "EUR": "€"}.get(currency, currency)
    return f"{amount:,}".replace(",", "\u202f") + "\u00a0" + unit


def _load(db: Session, token: str, *, lock: bool = False) -> Quote:
    query = db.query(Quote).filter(Quote.public_token == token)
    quote = (query.with_for_update() if lock else query).first()
    if quote is None or quote.status not in VISIBLE:
        raise HTTPException(404, "Ce devis n’existe pas ou n’est plus disponible.")
    return quote


def _page(title: str, body: str, extra: str = "") -> str:
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            f"<title>{escape(title)}</title><style>{CSS}</style>{extra}</head><body><main>{body}</main></body></html>")


def _tracking(quote: Quote, token: str, place=None) -> str:
    """Où en est la commande : date prévue, étapes, et l'alerte sur le téléphone du client."""
    stages = stages_of(quote.trade)
    keys = [s["key"] for s in stages]
    if quote.stage not in keys or quote.status not in ("accepted", "sold"):
        return ""
    current, last = keys.index(quote.stage), len(keys) - 1
    when = ""
    if current == last:
        when = f'<p class="when">{escape(stages[last]["label"])}</p>'
    elif quote.due_date:
        when = f'<p class="when">Prévue pour le {desk.long_day(quote.due_date)}</p>'
    steps = "".join(
        f'<li class="{"past" if i < current else "now" if i == current else ""}"{" aria-current=step" if i == current else ""}>{escape(s["label"])}'
        + (f'<small>{escape(s["client"])}</small>' if i == current else "") + "</li>"
        for i, s in enumerate(stages))
    follow = (f'<div class="card" id="prevenir" data-key="{escape(push.public_key())}"><h2>Être prévenu</h2>'
              '<button type="button">Me prévenir sur ce téléphone</button><p class="muted" role="status"></p></div>'
              if push.enabled() and current < last else "")
    return f'<div class="card"><h2>Votre commande</h2>{when}<ol class="steps">{steps}</ol></div>{_find_us(place) if current < last else ""}{follow}'


def _find_us(place) -> str:
    """Repère et itinéraire, seulement si le commerçant a choisi de les montrer."""
    if place is None or not place.is_public:
        return ""
    url = desk.directions_url(place)
    return ('<div class="card"><h2>Nous trouver</h2>' + (f"<p>{escape(place.landmark)}</p>" if place.landmark else "")
            + (f'<a class="go" href="{escape(url)}" target="_blank" rel="noopener noreferrer">Itinéraire</a>' if url else "") + "</div>")


@router.get("/devis/suivi.js", include_in_schema=False)
def follow_script():
    return Response(FOLLOW_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/devis/sw.js", include_in_schema=False)
def follow_worker():
    return Response(FOLLOW_SW, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/devis/{token}/suivi.webmanifest", include_in_schema=False)
def follow_manifest(token: str, db: Session = Depends(get_db)):
    """Sur iPhone, les alertes demandent l'icône sur l'écran d'accueil : elle rouvre cette commande."""
    quote = _load(db, token)
    name = db.query(Merchant.shop_name).filter(Merchant.id == quote.merchant_id).scalar() or "Ma commande"
    url = f"/devis/{quote_path(token)}"
    return Response(json.dumps({"name": f"Ma commande · {name}", "short_name": name[:12], "start_url": url, "id": url, "scope": "/devis/",
                                "display": "standalone", "background_color": "#f4f7f6", "theme_color": "#f4f7f6",
                                "icons": [{"src": "/auth/metiers-icon.png", "sizes": "any", "type": "image/png"}]}, ensure_ascii=False),
                    media_type="application/manifest+json", headers=HEADERS)


class _Keys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=255)
    auth: str = Field(min_length=4, max_length=255)


class FollowIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)
    keys: _Keys


@router.post("/devis/{token}/suivre", include_in_schema=False)
def follow(token: str, payload: FollowIn, db: Session = Depends(get_db)):
    if not push.enabled() or not push.known_endpoint(payload.endpoint):
        raise HTTPException(400, "Alerte impossible sur ce téléphone.")
    quote = _load(db, token, lock=True)
    if quote.stage is None or quote.stage == stages_of(quote.trade)[-1]["key"]:
        raise HTTPException(409, "Cette commande n’est plus en cours.")
    rows = db.query(QuoteFollower).filter(QuoteFollower.quote_id == quote.id).order_by(QuoteFollower.id).all()
    row = next((x for x in rows if x.endpoint == payload.endpoint), None)
    if row is None:
        if len(rows) >= MAX_FOLLOWERS:
            db.delete(rows[0])
        row = QuoteFollower(merchant_id=quote.merchant_id, quote_id=quote.id, endpoint=payload.endpoint)
        db.add(row)
    row.p256dh, row.auth, row.failures = payload.keys.p256dh, payload.keys.auth, 0
    db.commit()
    return {"following": True}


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
    tracking = _tracking(quote, token, desk.location_of(db, quote.shop_id))
    if tracking:
        state = ""  # le suivi dit déjà que la commande est acceptée
    body = (f'<div class="card"><p class="muted">Devis n° {quote.number}</p><h1>{escape(name)}</h1>'
            f"<p>Pour {escape(quote.customer_name)}</p>{"" if tracking else valid}</div>{state}{tracking}"
            f'<div class="card"><h2>Détail</h2>{lines}<div class="line total"><span>Total</span>'
            f"<span>{_money(quote.total_amount, cur)}</span></div>{deposit}</div>"
            + (f'<div class="card"><h2>Votre demande</h2>{details}</div>' if details else "")
            + (f'<div class="card"><h2>Précisions</h2><p class="notes">{escape(quote.notes)}</p></div>' if quote.notes else "")
            + answer)
    extra = (f'<link rel="manifest" href="/devis/{escape(token)}/suivi.webmanifest"><link rel="apple-touch-icon" href="/auth/metiers-icon.png">'
             '<script src="/devis/suivi.js" defer></script>') if tracking else ""
    return HTMLResponse(_page(f"Devis n° {quote.number} · {name}", body, extra), headers=HEADERS)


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
        if answer == "accepted":
            desk.start_job(quote)
        payload = {
            "title": f"Devis n° {quote.number} {'accepté' if answer == 'accepted' else 'refusé'}",
            "body": f"{quote.customer_name} · {_money(quote.total_amount, quote.currency_code)}",
            "url": "/auth/app", "tag": f"quote-{quote.id}",
        }
        merchant_id = quote.merchant_id
        db.commit()
        push.notify_background(merchant_id, payload)
    return RedirectResponse(f"/devis/{quote_path(token)}", 303, HEADERS)
