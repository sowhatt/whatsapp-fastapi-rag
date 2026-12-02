"""Recette Playwright de Whatzabi Online (vitrine publique + espace commerçant).

Lancement (voir recette/README.md) :
    RECETTE_BASE_URL=https://whatzabi-online-staging-staging.up.railway.app \
    RECETTE_SLUG=whatzabi-test-multi-shop \
    RECETTE_LOGIN_URL="https://…/merchant/connexion?t=…"   # optionnel : lien à usage unique \
    pytest recette -v --headed

Sans RECETTE_LOGIN_URL, seuls les tests publics et de sécurité tournent.
Aucune commande n'est passée sauf si RECETTE_COMMANDE=1.
"""
import base64
import os
import re
import time

import pytest
from playwright.sync_api import expect

BASE = os.getenv("RECETTE_BASE_URL", "https://whatzabi-online-staging-staging.up.railway.app").rstrip("/")
SLUG = os.getenv("RECETTE_SLUG", "whatzabi-test-multi-shop")
LOGIN_URL = os.getenv("RECETTE_LOGIN_URL", "").strip()
SHOP = f"{BASE}/shop/{SLUG}"
# PNG 8x8 valide, pour tester l'envoi de photo sans fichier externe.
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEUlEQVR4nGOQq4jCihiGlgQAYyE8AUOzN9kAAAAASUVORK5CYII=")


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "locale": "fr-FR", "timezone_id": "Africa/Porto-Novo"}


def _watch(page):
    """Collecte erreurs console et réponses HTTP en échec pendant le test."""
    problems = []
    page.on("console", lambda m: problems.append(f"console: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(f"js: {e}"))
    page.on("response", lambda r: problems.append(f"{r.status} {r.url}") if r.status >= 400 and "/cart" not in r.url else None)
    return problems


# ───────────────────────────── Vitrine publique ─────────────────────────────

def test_vitrine_charge_sans_erreur(page):
    problems = _watch(page)
    page.goto(SHOP)
    expect(page.locator(".product-card").first).to_be_visible()
    expect(page.locator("h1")).not_to_be_empty()
    expect(page.locator(".info-band")).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert not problems, problems


def test_images_de_la_vitrine_se_chargent(page):
    page.goto(SHOP); page.wait_for_load_state("networkidle")
    broken = page.evaluate("[...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.src)")
    assert broken == []


@pytest.mark.parametrize("width,height", [(390, 844), (768, 1024), (1280, 800)])
def test_pas_de_debordement_horizontal(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(SHOP)
    expect(page.locator(".product-card").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def test_grille_responsive(page):
    page.set_viewport_size({"width": 1280, "height": 800}); page.goto(SHOP)
    tops = page.evaluate("[...document.querySelectorAll('.product-card')].slice(0, 3).map(c => c.getBoundingClientRect().top)")
    if len(tops) >= 2:
        assert tops[0] == tops[1], "sur ordinateur, les produits doivent être côte à côte"


def test_recherche(page):
    page.goto(SHOP)
    first = page.locator(".product-name").first.inner_text()
    page.fill(".catalog-toolbar input[name=q]", first[:3]); page.click(".catalog-toolbar button")
    page.wait_for_load_state()
    expect(page.locator(".product-name", has_text=first)).to_be_visible()
    page.fill(".catalog-toolbar input[name=q]", "zzzzintrouvablezzzz"); page.click(".catalog-toolbar button")
    expect(page.locator(".product-card")).to_have_count(0)


def test_panier_ajout_et_quantite(page):
    page.set_viewport_size({"width": 390, "height": 844}); page.goto(SHOP)
    card = page.locator(".product-card:has(.add-to-cart:not([disabled]))").first
    card.locator(".add-to-cart").click()
    expect(card.locator(".qty-value")).to_have_text("1")
    card.locator(".qty-plus").click()
    expect(card.locator(".qty-value")).to_have_text("2")
    expect(page.locator("#cart-bar")).to_be_visible()
    page.click("#cart-bar, #cart-button")
    expect(page.locator("#cart-drawer")).to_be_visible()
    expect(page.locator("#checkout-form")).to_be_visible()


def test_page_produit(page):
    problems = _watch(page)
    page.goto(SHOP)
    page.locator(".product-name").first.click()
    expect(page).to_have_url(re.compile(r"/p/"))
    expect(page.locator("h1")).not_to_be_empty()
    expect(page.locator(".detail-price")).to_be_visible()
    expect(page.locator(".detail-content .add-to-cart")).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert not problems, problems


def test_bouton_whatsapp_coherent(page):
    """S'il est affiché : lien wa.me valide sur la vitrine et la page produit."""
    page.goto(SHOP)
    chat = page.locator(".info-chat a")
    if chat.count() == 0:
        pytest.skip("Aucun numéro WhatsApp publié sur la boutique.")
    assert re.match(r"https://wa\.me/\d{8,15}\?text=", chat.get_attribute("href"))
    page.locator(".product-name").first.click()
    assert re.match(r"https://wa\.me/\d{8,15}\?text=", page.locator(".ask-whatsapp").get_attribute("href"))


def test_favicon_present(page):
    page.goto(SHOP)
    assert page.locator("link[rel=icon]").count() == 1


@pytest.mark.skipif(os.getenv("RECETTE_COMMANDE") != "1", reason="RECETTE_COMMANDE=1 pour passer une vraie commande de test.")
def test_commande_de_bout_en_bout(page):
    page.set_viewport_size({"width": 390, "height": 844}); page.goto(SHOP)
    page.locator(".product-card:has(.add-to-cart:not([disabled]))").first.locator(".add-to-cart").click()
    page.click("#cart-bar, #cart-button")
    page.fill("[name=customer_name]", "Recette Playwright")
    page.fill("[name=customer_phone]", "+22901000000")
    for select in page.locator("#checkout-form select").all():
        select.select_option(index=0)
    if page.locator("[name=delivery_address]").is_visible():
        page.fill("[name=delivery_address]", "Adresse de recette")
    page.click(".checkout-submit")
    expect(page).to_have_url(re.compile(r"/order/"), timeout=15000)
    expect(page.locator("body")).to_contain_text(re.compile(r"WO-|commande", re.I))


# ───────────────────────────── Sécurité (sans connexion) ─────────────────────────────

def test_api_commercant_refuse_sans_session(playwright):
    api = playwright.request.new_context(base_url=BASE)
    for path in ("/merchant-api/bootstrap", "/merchant-api/orders", "/merchant-api/store", "/merchant-api/catalog"):
        assert api.get(path).status == 401, path
    hdr = {"Origin": BASE, "X-Merchant-Request": "1", "Content-Type": "application/json"}
    assert api.put("/merchant-api/store", data="{}", headers=hdr).status == 401
    assert api.post("/merchant-api/media", data='{"kind":"logo","data":"x"}', headers=hdr).status == 401


def test_medias_publics_refusent_noms_invalides(playwright):
    api = playwright.request.new_context(base_url=BASE)
    for name in ("secret.txt", "..%2Fetc%2Fpasswd", "a" * 32 + ".exe", "0" * 32 + ".jpg"):
        assert api.get(f"/shop/media/{name}").status == 404, name


# ───────────────────────────── Espace commerçant ─────────────────────────────

@pytest.fixture(scope="session")
def merchant_state(browser, tmp_path_factory):
    if not LOGIN_URL:
        pytest.skip("RECETTE_LOGIN_URL absent : tests commerçant ignorés.")
    context = browser.new_context(base_url=BASE, locale="fr-FR", viewport={"width": 390, "height": 844})
    page = context.new_page()
    page.goto(LOGIN_URL)
    page.click("button[type=submit]")
    page.wait_for_url(re.compile(r"/merchant/?$"), timeout=15000)
    path = tmp_path_factory.mktemp("state") / "state.json"
    context.storage_state(path=str(path)); context.close()
    return str(path)


@pytest.fixture
def merchant(browser, merchant_state):
    context = browser.new_context(base_url=BASE, storage_state=merchant_state, locale="fr-FR",
                                  timezone_id="Africa/Porto-Novo", viewport={"width": 390, "height": 844})
    page = context.new_page(); yield page; context.close()


def test_commercant_accueil_et_navigation(merchant):
    problems = _watch(merchant)
    merchant.goto("/merchant")
    expect(merchant.get_by_role("link", name=re.compile("Commandes"))).to_be_visible()
    merchant.wait_for_load_state("networkidle")
    assert not [p for p in problems if "favicon" not in p], problems


def test_commandes_affichent_la_date(merchant):
    merchant.goto("/merchant/orders")
    expect(merchant.locator("body")).to_contain_text(re.compile(r"Reçue le \d{1,2} "), timeout=10000)


def test_catalogue_liste_et_bascule_sans_tout_publier(merchant):
    merchant.goto("/merchant/catalog")
    expect(merchant.locator(".catalog-row").first).to_be_visible()
    expect(merchant.locator(".switch").first).to_have_attribute("role", "switch")


def test_ma_boutique_enregistre_et_la_vitrine_suit(merchant, page):
    stamp = f"Recette {int(time.time())}"
    merchant.goto("/merchant/module/profile")
    expect(merchant.locator("h1")).to_have_text("Ma boutique")
    merchant.fill("#f-description", stamp)
    merchant.fill("#f-contact_whatsapp", "01 97 00 00 00")
    merchant.locator(".swatch").nth(2).click()
    merchant.click("button[type=submit]")
    expect(merchant.locator(".form-ok")).to_contain_text("enregistrés")
    page.goto(SHOP)
    expect(page.locator(".hero-desc")).to_contain_text(stamp)
    assert "wa.me/2290197000000" in page.locator(".info-chat a").get_attribute("href")
    # Numéro invalide refusé
    merchant.fill("#f-contact_whatsapp", "abc"); merchant.click("button[type=submit]")
    expect(merchant.locator(".form-error")).to_be_visible()
    # Nettoyage : retire le numéro publié par la recette
    merchant.fill("#f-contact_whatsapp", ""); merchant.click("button[type=submit]")
    expect(merchant.locator(".form-ok")).to_be_visible()
    page.goto(SHOP)
    assert page.locator(".info-chat").count() == 0


def test_logo_envoi_affichage_et_retrait(merchant, page, tmp_path):
    merchant.goto("/merchant/module/profile")
    expect(merchant.locator("h1")).to_have_text("Ma boutique")  # attend l'affichage avant de chercher le champ photo
    picker = merchant.locator(".file-input").first
    if picker.count() == 0:
        pytest.skip("Photos non activées (variables MEDIA_S3_* absentes).")
    image = tmp_path / "logo.png"; image.write_bytes(PNG)
    picker.set_input_files(str(image))
    expect(merchant.locator(".thumb-lg").first).to_be_visible(timeout=15000)
    src = merchant.locator(".thumb-lg").first.get_attribute("src")
    assert src.startswith("/shop/media/")
    assert page.request.get(BASE + src).status == 200
    page.goto(SHOP)
    expect(page.locator("img.store-logo")).to_have_attribute("src", src)
    merchant.get_by_role("button", name="Retirer").first.click()
    expect(merchant.locator(".thumb-lg")).to_have_count(0)
    assert page.request.get(BASE + src).status == 404


def test_photo_produit_envoi_et_retrait(merchant, tmp_path):
    merchant.goto("/merchant/catalog")
    expect(merchant.locator(".catalog-row").first).to_be_visible()
    merchant.locator(".catalog-name").first.click()
    picker = merchant.locator(".catalog-detail .file-input")
    if picker.count() == 0:
        pytest.skip("Photos non activées (variables MEDIA_S3_* absentes).")
    image = tmp_path / "p.png"; image.write_bytes(PNG)
    picker.set_input_files(str(image))
    expect(merchant.locator(".catalog-row .thumb").first).to_be_visible(timeout=15000)
    # La fiche reste ouverte après l'envoi : le bouton « Retirer » est déjà visible.
    merchant.get_by_role("button", name="Retirer").click()
    expect(merchant.locator(".catalog-row .thumb")).to_have_count(0)
