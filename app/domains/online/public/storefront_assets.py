STOREFRONT_CSS = r'''
:root{font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#171717;background:#fafafa}
*{box-sizing:border-box}body{margin:0}.store-header{position:sticky;top:0;z-index:10;background:rgba(255,255,255,.96);border-bottom:1px solid #ececec;backdrop-filter:blur(10px)}
.header-inner{max-width:1200px;margin:auto;padding:18px 24px;display:flex;align-items:center;gap:16px}.header-inner h1{font-size:1.35rem;margin:0}.header-inner p{margin:3px 0 0;color:#666}
.store-logo{width:52px;height:52px;border-radius:14px;object-fit:cover}.cart-button{margin-left:auto;border:0;border-radius:999px;padding:11px 16px;background:#171717;color:#fff;font-weight:700;cursor:pointer}
.store-main{max-width:1200px;margin:auto;padding:28px 24px}.catalog-toolbar{margin-bottom:24px}.catalog-toolbar form{display:flex;gap:10px;max-width:620px}.catalog-toolbar input{flex:1;border:1px solid #ddd;border-radius:12px;padding:13px 15px;font-size:1rem}.catalog-toolbar button{border:0;border-radius:12px;padding:13px 18px;background:#171717;color:#fff}
.catalog-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:20px}.product-card{background:#fff;border:1px solid #eee;border-radius:18px;overflow:hidden;box-shadow:0 6px 20px rgba(0,0,0,.04)}
.product-image{display:block;aspect-ratio:1/1;background:#f1f1f1}.product-image img{width:100%;height:100%;object-fit:cover}.product-placeholder,.detail-placeholder{height:100%;display:grid;place-items:center;color:#888;padding:20px;text-align:center}
.product-body{padding:16px}.product-name{display:block;text-decoration:none;color:#171717;font-weight:750;min-height:42px}.product-meta{display:flex;justify-content:space-between;align-items:center;margin:12px 0;gap:8px}.product-price{font-weight:800}.availability{font-size:.8rem;color:#666}
.add-to-cart,.primary-action,.checkout-submit{width:100%;border:0;border-radius:12px;padding:12px;background:#111;color:#fff;font-weight:750;cursor:pointer}.add-to-cart:disabled,.checkout-submit:disabled{opacity:.4;cursor:not-allowed}
.product-detail{max-width:1100px;margin:40px auto;padding:0 24px;display:grid;grid-template-columns:1.1fr .9fr;gap:50px}.detail-media{aspect-ratio:1/1;background:#fff;border-radius:24px;overflow:hidden;border:1px solid #eee}.detail-image{width:100%;height:100%;object-fit:cover}.detail-content{align-self:center}.detail-content h1{font-size:2.2rem;line-height:1.08;margin:0 0 16px}.detail-price{font-size:1.7rem;font-weight:850;margin-bottom:10px}.detail-stock{color:#555;margin-bottom:24px}.detail-content p{line-height:1.6;color:#555}.back-link{text-decoration:none;color:#222;font-weight:700}.store-name{font-weight:800}.toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:#171717;color:#fff;padding:12px 18px;border-radius:999px;z-index:40}
.cart-overlay{position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:29}.cart-drawer{position:fixed;top:0;right:0;width:min(430px,100%);height:100dvh;background:#fff;z-index:30;box-shadow:-20px 0 40px rgba(0,0,0,.14);display:flex;flex-direction:column}
.cart-head{display:flex;align-items:center;justify-content:space-between;padding:18px;border-bottom:1px solid #eee}.cart-head h2{margin:0;font-size:1.2rem}.cart-close{border:0;background:#f4f4f4;border-radius:999px;width:44px;height:44px;font-size:1.3rem;cursor:pointer}
.cart-body{padding:16px;overflow:auto;flex:1}.cart-empty{padding:40px 0;text-align:center;color:#666}.cart-item{display:grid;grid-template-columns:64px 1fr auto;gap:12px;padding:12px 0;border-bottom:1px solid #eee}.cart-thumb{width:64px;height:64px;border-radius:12px;object-fit:cover;background:#f2f2f2}.cart-item-name{font-weight:750}.cart-item-price{font-size:.9rem;color:#666;margin-top:4px}.qty-controls{display:flex;align-items:center;gap:8px;margin-top:10px}.qty-controls button{border:1px solid #ddd;background:#fff;width:44px;height:44px;border-radius:10px;cursor:pointer}.remove-item{border:0;background:none;color:#b42318;cursor:pointer;padding:4px;min-height:44px;align-self:start;font:inherit;font-size:.9rem}.cart-footer{border-top:1px solid #eee;padding:16px;background:#fff}.cart-total{display:flex;justify-content:space-between;font-weight:800;font-size:1.08rem;margin-bottom:14px}.checkout-panel{margin-top:16px;padding-top:16px;border-top:1px solid #eee}.checkout-panel h3{margin:0 0 12px}.checkout-grid{display:grid;gap:10px}.checkout-grid input,.checkout-grid select,.checkout-grid textarea{width:100%;padding:12px;border:1px solid #ddd;border-radius:10px;font:inherit}.checkout-grid textarea{min-height:72px;resize:vertical}.order-success{padding:20px;background:#f6f7f5;border-radius:14px}.order-reference{font-size:1.25rem;font-weight:850;margin:8px 0}
@media(max-width:900px){.catalog-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.product-detail{grid-template-columns:1fr;gap:24px}.detail-content h1{font-size:1.8rem}}
@media(max-width:520px){.header-inner{padding:14px 16px}.store-main{padding:20px 16px}.catalog-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.product-body{padding:12px}.product-name{font-size:.92rem}.product-meta{align-items:flex-start;flex-direction:column}.product-detail{margin:20px auto;padding:0 16px}}
[hidden]{display:none!important}
.info-chat a{color:#15803d;font-weight:600;text-decoration:none}.ask-whatsapp{display:block;margin-top:12px;text-align:center;padding:12px;border:1px solid #15803d;border-radius:10px;color:#15803d;font-weight:600;text-decoration:none}
.info-band{list-style:none;margin:0 0 18px;padding:0;display:flex;flex-wrap:wrap;gap:8px}.info-band li{background:#fff;border:1px solid #e7e7e7;border-radius:999px;padding:7px 13px;font-size:.84rem;color:#444}
.rayons{display:flex;gap:8px;overflow-x:auto;padding:2px 0 16px;margin-bottom:4px;scrollbar-width:none}.rayons::-webkit-scrollbar{display:none}.rayon{flex:0 0 auto;border:1px solid #ddd;background:#fff;border-radius:999px;padding:9px 15px;font:inherit;font-size:.9rem;cursor:pointer}.rayon.active{background:#171717;color:#fff;border-color:#171717}
.badge{display:inline-block;border-radius:999px;padding:3px 9px;font-size:.76rem;font-weight:700;white-space:nowrap}.badge-ok{background:#e8f5ec;color:#1a7f37}.badge-low{background:#fff4d6;color:#8a5a00}.badge-out{background:#fdecea;color:#b42318}
.stock-note{margin:10px 0 0;font-size:.9rem;color:#8a5a00}
.qty-stepper{display:flex;align-items:center;justify-content:space-between;border:1.5px solid #111;border-radius:12px;overflow:hidden}.qty-stepper button{border:0;background:#111;color:#fff;width:46px;height:44px;font-size:1.25rem;font-weight:700;cursor:pointer}.qty-stepper button:disabled{opacity:.5}.qty-value{font-weight:800;min-width:34px;text-align:center}
@media(max-width:520px){.info-band{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none}.info-band::-webkit-scrollbar{display:none}.info-band li{white-space:nowrap}.qty-stepper button{height:46px}}

/* ---- v2 : habillage mobile d'abord (couleurs de la boutique via --brand / --on-brand) ---- */
:root{--brand:#171717;--accent:#1a7f37;--on-brand:#fff;--deep:#171717;--tint:#f1f1f1}
:focus-visible{outline:3px solid var(--brand);outline-offset:2px}
.header-inner{padding:10px 20px}.store-logo{width:40px;height:40px;border-radius:12px}
.store-name{font-weight:800;font-size:1.05rem;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cart-button,.add-to-cart,.primary-action,.checkout-submit,.catalog-toolbar button,.qty-stepper button,.rayon.active{background:var(--brand);color:var(--on-brand)}
.rayon.active{border-color:var(--brand)}.qty-stepper{border-color:var(--brand)}.qty-value{color:var(--ink,#171717)}
.hero{position:relative;display:flex;align-items:flex-end;min-height:150px;margin:0 0 18px;border-radius:22px;overflow:hidden;color:var(--on-brand);background:var(--brand);background:linear-gradient(135deg,var(--brand),color-mix(in srgb,var(--brand) 62%,#000))}
.hero-img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.hero.has-banner{min-height:190px;color:#fff}.hero.has-banner::after{content:"";position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.66),rgba(0,0,0,.08))}
.hero-body{position:relative;z-index:1;padding:20px 22px;max-width:760px}.hero h1{margin:0 0 6px;font-size:1.65rem;line-height:1.1}
.hero-desc{margin:0 0 8px;opacity:.95;line-height:1.45}.hero-meta{margin:0;font-size:.86rem;opacity:.85}
.product-placeholder,.detail-placeholder{background:linear-gradient(135deg,#f4f4f1,#e8e8e3);color:#b9b9b1;font-size:2.8rem;font-weight:800;text-decoration:none}
.product-card{transition:box-shadow .15s ease,transform .15s ease}.product-card:hover{box-shadow:0 10px 26px rgba(0,0,0,.09);transform:translateY(-2px)}
.product-name{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:2.7em;line-height:1.35}
.catalog-empty{grid-column:1/-1;padding:40px 12px;text-align:center;color:#777}
.cart-bar{position:fixed;left:12px;right:12px;bottom:max(12px,env(safe-area-inset-bottom));z-index:20;display:none;align-items:center;justify-content:space-between;gap:10px;border:0;border-radius:16px;padding:14px 16px;background:var(--brand);color:var(--on-brand);font:inherit;font-weight:750;box-shadow:0 10px 30px rgba(0,0,0,.28);cursor:pointer}
.store-footer{padding:26px 16px 40px;text-align:center;color:#666;font-size:.8rem}
@media(max-width:700px){.cart-bar:not([hidden]){display:flex}.store-main{padding-bottom:96px}.toast{bottom:88px}.store-footer{padding-bottom:96px}.hero{border-radius:18px;min-height:130px}.hero.has-banner{min-height:170px}.hero h1{font-size:1.4rem}.hero-body{padding:16px 18px}.info-band{-webkit-mask-image:linear-gradient(90deg,#000 88%,transparent);mask-image:linear-gradient(90deg,#000 88%,transparent)}.product-meta{margin:8px 0}}
.product-image,.product-image *,.detail-media *{text-decoration:none}.product-placeholder span,.detail-placeholder span{color:#b9b9b1}
.catalog-toolbar input{min-width:0}.catalog-toolbar button{flex:none}
.back-link,.cart-button{white-space:nowrap}.store-header .back-link{flex:none}
.on-home .store-name{opacity:0;transition:opacity .2s ease}.past-hero .on-home .store-name{opacity:1}
@media(prefers-reduced-motion:reduce){.product-card{transition:none}.product-card:hover{transform:none}}
.checkout-grid label{display:block;font-weight:650;margin-bottom:5px}.checkout-grid input,.checkout-grid select,.checkout-grid textarea{border-color:#8a8a8a;min-height:48px;background:#fff}.checkout-grid small{display:block;margin-top:6px;color:#555;line-height:1.4}.checkout-submit{min-height:50px;font:inherit;font-weight:750}
.qty-controls button{font-size:1.25rem}.page-message button{font:inherit;font-weight:750;min-height:48px}
.checkout-error{margin:0;color:#b42318;font-weight:600;line-height:1.4}.order-success:focus{outline:none}
.my-orders{margin-top:20px;border-top:1px solid #e5e5e5;padding-top:16px}.my-orders h3{margin:0 0 8px;font-size:1rem}.my-orders a{display:flex;justify-content:space-between;gap:12px;align-items:center;min-height:48px;color:#171717;text-decoration:none}.my-orders strong{text-decoration:underline;text-underline-offset:3px}
.cart-drawer{overflow-y:auto}.cart-head{position:sticky;top:0;background:#fff;z-index:1}.cart-body{overflow:visible;flex:1 0 auto}.cart-footer{flex:none}
.tracking{max-width:560px;margin:0 auto;padding:32px 20px 48px;line-height:1.5}.tracking h1{font-size:1.9rem;line-height:1.15;margin:0 0 8px}.tracking h2{font-size:1.05rem;margin:26px 0 6px}.tracking p{margin:0 0 6px}.tracking .tracking-shop{font-weight:700;margin-bottom:18px}
.tracking-items{list-style:none;margin:0;padding:0}.tracking-items li,.tracking .tracking-total{display:flex;justify-content:space-between;gap:16px;padding:10px 0;border-bottom:1px solid #e3e3e3}.tracking-items li span:last-child,.tracking-total strong{white-space:nowrap}.tracking .tracking-total{font-size:1.2rem;font-weight:750;border:0;margin-top:4px}
.tracking dl{margin:22px 0}.tracking dl div{display:flex;gap:16px;padding:10px 0;border-bottom:1px solid #e3e3e3}.tracking dt{flex:0 0 96px;color:#555}.tracking dd{margin:0;font-weight:600;overflow-wrap:anywhere}
.tracking-actions{display:grid;gap:10px}.tracking-actions a,.tracking-actions button{display:flex;align-items:center;justify-content:center;min-height:48px;border-radius:12px;border:1.5px solid var(--brand);background:#fff;color:#171717;font:inherit;font-weight:700;text-decoration:none;cursor:pointer}.tracking-actions .tracking-chat{background:#15703a;border-color:#15703a;color:#fff}
.page-message{max-width:460px;margin:0 auto;padding:72px 20px 40px;line-height:1.5}.page-message h1{margin:0 0 10px;font-size:1.8rem;line-height:1.15}.page-message form{display:grid;gap:8px;margin:20px 0}.page-message label{font-weight:650}.page-message input{min-height:48px;border:1px solid #8a8a8a;border-radius:10px;padding:0 14px;font:inherit}.page-back{display:inline-flex;align-items:center;min-height:48px;font-weight:700;color:#171717}
'''

STOREFRONT_JS = r'''
(function () {
  var slug = document.body.dataset.storeSlug;
  if (!slug) return;

  var tokenKey = "whatzabi_cart_" + slug;
  var toast = document.getElementById("toast");
  var count = document.getElementById("cart-count");
  var currentCart = null;

  function money(value, currency){
    return new Intl.NumberFormat("fr-FR").format(Number(value || 0)) + " " + (document.body.dataset.currencyLabel || currency || "XOF");
  }
  function esc(value){
    return String(value == null ? "" : value).replace(/[&<>"']/g,function(c){return({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c];});
  }
  function show(message){
    if(!toast)return;
    toast.textContent=message;
    toast.hidden=false;
    clearTimeout(window.__wzToast);
    window.__wzToast=setTimeout(function(){toast.hidden=true;},2400);
  }
  // Sans réseau, le navigateur répond « Failed to fetch » : on dit plutôt ce qui se passe et quoi faire.
  async function send(url,options,offline){
    try{return await fetch(url,options);}
    catch(_){throw new Error(offline||"Connexion impossible. Vérifiez votre réseau puis réessayez.");}
  }
  // Commandes passées sur ce téléphone, gardées 30 jours pour retrouver le lien de suivi.
  var ordersKey="whatzabi_orders_"+slug;
  function savedOrders(){
    try{return JSON.parse(localStorage.getItem(ordersKey)||"[]").filter(function(o){return o&&o.reference&&o.phone&&Date.now()-o.at<30*864e5;}).slice(0,5);}
    catch(_){return [];}
  }
  function saveOrder(reference,phone){
    var list=[{reference:reference,phone:phone,at:Date.now()}].concat(savedOrders().filter(function(o){return o.reference!==reference;}));
    try{localStorage.setItem(ordersKey,JSON.stringify(list.slice(0,5)));}catch(_){}
  }
  function trackingUrl(order){return "/shop/"+encodeURIComponent(slug)+"/order/"+encodeURIComponent(order.reference)+"?phone="+encodeURIComponent(order.phone);}
  function ordersHtml(){
    var list=savedOrders();
    if(!list.length)return "";
    return '<div class="my-orders"><h3>'+(list.length>1?"Vos commandes récentes":"Votre commande récente")+'</h3>'+list.map(function(o){
      return '<a href="'+esc(trackingUrl(o))+'"><span>'+esc(o.reference)+'</span><strong>Suivre ma commande</strong></a>';}).join("")+'</div>';
  }
  async function problem(response,fallback){
    try{var body=await response.json();return body.detail||fallback;}catch(_){return fallback;}
  }
  async function ensureCart(){
    var token=localStorage.getItem(tokenKey);
    if(token)return token;
    var response=await send("/online/"+encodeURIComponent(slug)+"/cart",{method:"POST"});
    if(!response.ok)throw new Error(await problem(response,"Impossible de créer le panier."));
    var cart=await response.json();
    localStorage.setItem(tokenKey,cart.token);
    currentCart=cart;
    return cart.token;
  }
  async function loadCart(){
    var token=localStorage.getItem(tokenKey);
    if(!token){currentCart=null;if(count)count.textContent="0";return null;}
    var response=await send("/online/"+encodeURIComponent(slug)+"/cart/"+encodeURIComponent(token));
    if(!response.ok){
      if(response.status===404){localStorage.removeItem(tokenKey);currentCart=null;if(count)count.textContent="0";return null;}
      throw new Error(await problem(response,"Impossible de lire le panier."));
    }
    currentCart=await response.json();
    if(count)count.textContent=String(currentCart.quantity_total||0);
    return currentCart;
  }
  async function setQuantity(productId,quantity){
    var token=await ensureCart();
    var response=await send("/online/"+encodeURIComponent(slug)+"/cart/"+encodeURIComponent(token)+"/items",{
      method:"PUT",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({product_id:Number(productId),quantity:Number(quantity)})
    });
    if(!response.ok)throw new Error(await problem(response,"Impossible de mettre à jour le panier."));
    currentCart=await response.json();
    if(count)count.textContent=String(currentCart.quantity_total||0);
    renderDrawer();
    return currentCart;
  }

  function ensureDrawer(){
    if(document.getElementById("cart-drawer"))return;
    var overlay=document.createElement("div");
    overlay.id="cart-overlay";overlay.className="cart-overlay";overlay.hidden=true;
    var drawer=document.createElement("div");
    drawer.id="cart-drawer";drawer.className="cart-drawer";drawer.hidden=true;
    drawer.setAttribute("role","dialog");drawer.setAttribute("aria-modal","true");drawer.setAttribute("aria-labelledby","cart-title");
    drawer.innerHTML='<div class="cart-head"><h2 id="cart-title">Votre panier</h2><button type="button" class="cart-close" aria-label="Fermer le panier">×</button></div><div id="cart-body" class="cart-body"></div><div id="cart-footer" class="cart-footer"></div>';
    document.body.appendChild(overlay);document.body.appendChild(drawer);
    overlay.addEventListener("click",closeDrawer);
    drawer.querySelector(".cart-close").addEventListener("click",closeDrawer);
    drawer.addEventListener("click",async function(event){
      var button=event.target.closest("[data-cart-action]");
      if(!button)return;
      var id=Number(button.dataset.productId);
      var item=(currentCart&&currentCart.items||[]).find(function(x){return x.product_id===id;});
      if(!item)return;
      try{
        if(button.dataset.cartAction==="inc")await setQuantity(id,item.quantity+1);
        if(button.dataset.cartAction==="dec")await setQuantity(id,Math.max(0,item.quantity-1));
        if(button.dataset.cartAction==="remove")await setQuantity(id,0);
      }catch(error){show(error.message);}
    });
    drawer.addEventListener("change",function(event){
      if(event.target.id==="delivery-mode"){
        var address=document.getElementById("delivery-address-wrap");
        var delivery=event.target.value==="delivery";
        if(address){address.hidden=!delivery;address.querySelector("input").required=delivery;}
      }
    });
    drawer.addEventListener("keydown",function(event){
      if(event.key==="Escape"){closeDrawer();return;}
      if(event.key!=="Tab")return;
      var list=Array.prototype.filter.call(drawer.querySelectorAll("a[href],button,input,select,textarea"),function(n){return !n.disabled&&n.offsetParent!==null;});
      var first=list[0],last=list[list.length-1];
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
    });
    drawer.addEventListener("submit",submitCheckout);
  }
  var opener=null;
  function closeDrawer(){
    var drawer=document.getElementById("cart-drawer"),overlay=document.getElementById("cart-overlay");
    if(drawer)drawer.hidden=true;if(overlay)overlay.hidden=true;
    if(opener&&opener.offsetParent!==null)opener.focus();
    opener=null;
  }
  async function openDrawer(){
    ensureDrawer();
    var from=document.activeElement;
    try{await loadCart();renderDrawer();opener=from;document.getElementById("cart-drawer").hidden=false;document.getElementById("cart-overlay").hidden=false;document.querySelector("#cart-drawer .cart-close").focus();}
    catch(error){show(error.message);}
  }
  function renderDrawer(){
    ensureDrawer();
    var body=document.getElementById("cart-body"),footer=document.getElementById("cart-footer");
    if(!currentCart||!(currentCart.items||[]).length){
      body.innerHTML='<div class="cart-empty">Votre panier est vide.</div>'+ordersHtml();
      footer.innerHTML="";return;
    }
    var active=document.activeElement,again=body.contains(active)&&active.dataset.cartAction?'[data-cart-action="'+active.dataset.cartAction+'"][data-product-id="'+active.dataset.productId+'"]':null;
    body.innerHTML=currentCart.items.map(function(item){
      var image=item.image_url?'<img class="cart-thumb" src="'+esc(item.image_url)+'" alt="">':'<div class="cart-thumb"></div>';
      return '<div class="cart-item">'+image+'<div><div class="cart-item-name">'+esc(item.name)+'</div><div class="cart-item-price">'+money(item.unit_price,currentCart.currency)+'</div><div class="qty-controls"><button type="button" data-cart-action="dec" data-product-id="'+item.product_id+'" aria-label="Retirer une unité de '+esc(item.name)+'">−</button><strong>'+item.quantity+'</strong><button type="button" data-cart-action="inc" data-product-id="'+item.product_id+'" aria-label="Ajouter une unité de '+esc(item.name)+'">+</button></div></div><button type="button" class="remove-item" data-cart-action="remove" data-product-id="'+item.product_id+'" aria-label="Retirer '+esc(item.name)+' du panier">Retirer</button></div>';
    }).join("");
    if(again)(body.querySelector(again)||document.querySelector("#cart-drawer .cart-close")).focus();
    var total=money(currentCart.subtotal,currentCart.currency);
    // Le formulaire déjà affiché garde ce que l'acheteur a écrit : seul le total change.
    if(document.getElementById("checkout-form")){document.getElementById("cart-total").textContent=total;return;}
    footer.innerHTML='<div class="cart-total"><span>Total</span><span id="cart-total">'+total+'</span></div><div class="checkout-panel"><h3>Finaliser la commande</h3><form id="checkout-form" class="checkout-grid">'
      +'<div><label for="co-name">Nom et prénom</label><input id="co-name" name="customer_name" autocomplete="name" required maxlength="150"></div>'
      +'<div><label for="co-phone">Téléphone</label><input id="co-phone" name="customer_phone" type="tel" autocomplete="tel" placeholder="Ex. 01 97 00 00 00" required maxlength="40"></div>'
      +'<div><label for="delivery-mode">Comment recevoir la commande ?</label><select id="delivery-mode" name="delivery_mode"><option value="pickup">Retrait en boutique</option><option value="delivery">Livraison</option></select></div>'
      +'<div id="delivery-address-wrap" hidden><label for="co-address">Adresse de livraison</label><input id="co-address" name="delivery_address" autocomplete="street-address" maxlength="500"><small>Frais de livraison non compris : le commerçant vous les confirme avant l\'envoi.</small></div>'
      +'<div><label for="co-pay">Paiement</label><select id="co-pay" name="payment_method"><option value="cash_on_delivery">À la livraison ou au retrait</option><option value="mobile_money">Mobile Money (à confirmer)</option></select></div>'
      +'<div><label for="co-notes">Note pour le commerçant (facultatif)</label><textarea id="co-notes" name="notes" maxlength="500"></textarea></div>'
      +'<p id="checkout-error" class="checkout-error" role="alert" hidden></p><button class="checkout-submit" type="submit">Commander</button></form></div>';
  }
  async function submitCheckout(event){
    if(event.target.id!=="checkout-form")return;
    event.preventDefault();
    var form=event.target,button=form.querySelector("button[type=submit]");
    var token=localStorage.getItem(tokenKey);
    if(!token)return;
    var data=new FormData(form);
    var payload={
      customer_name:data.get("customer_name"),
      customer_phone:data.get("customer_phone"),
      delivery_mode:data.get("delivery_mode"),
      payment_method:data.get("payment_method")||"cash_on_delivery",
      delivery_address:data.get("delivery_address")||null,
      notes:data.get("notes")||null
    };
    var problemBox=document.getElementById("checkout-error");problemBox.hidden=true;
    button.disabled=true;
    try{
      var response=await send("/online/"+encodeURIComponent(slug)+"/cart/"+encodeURIComponent(token)+"/checkout",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)
      },"Connexion coupée : votre commande n'est pas confirmée. Vérifiez votre réseau puis touchez à nouveau « Commander ». Elle ne sera pas comptée deux fois.");
      if(!response.ok)throw new Error(await problem(response,"Impossible de créer la commande."));
      var order=await response.json();
      localStorage.removeItem(tokenKey);currentCart=null;if(count)count.textContent="0";
      updateBar();
      saveOrder(order.reference,payload.customer_phone);
      document.getElementById("cart-body").innerHTML='<div class="order-success" tabindex="-1"><strong>Commande enregistrée</strong><div class="order-reference">'+esc(order.reference)+'</div><div>Total : '+money(order.total,order.currency)+'</div><div>Statut : '+esc(order.status_label||order.status)+'</div><div>Paiement : '+esc(order.payment_status_label||order.payment_status)+'</div>'+(order.merchant_whatsapp_url?'<p><a class="ask-whatsapp" href="'+esc(order.merchant_whatsapp_url)+'" target="_blank" rel="noopener">Prévenir le commerçant sur WhatsApp</a></p>':'')+'<p><a href="'+esc(trackingUrl({reference:order.reference,phone:payload.customer_phone}))+'">Suivre ma commande</a></p></div>';
      document.getElementById("cart-footer").innerHTML="";
      document.querySelector("#cart-body .order-success").focus();
    }catch(error){problemBox.textContent=error.message;problemBox.hidden=false;}finally{button.disabled=false;}
  }


  function syncCards(){
    updateBar();
    document.querySelectorAll(".card-actions").forEach(function(box){
      var id=Number(box.dataset.productId);
      var item=(currentCart&&currentCart.items||[]).find(function(x){return x.product_id===id;});
      var qty=item?item.quantity:0;
      var add=box.querySelector(".add-to-cart"),step=box.querySelector(".qty-stepper");
      if(!add||!step)return;
      add.hidden=qty>0;step.hidden=qty<=0;
      step.querySelector(".qty-value").textContent=String(qty);
    });
  }
  function updateBar(){
    var bar=document.getElementById("cart-bar");
    if(!bar)return;
    var qty=currentCart?Number(currentCart.quantity_total||0):0;
    bar.hidden=qty<=0;
    if(qty>0){
      document.getElementById("cart-bar-count").textContent=qty+(qty>1?" articles":" article");
      document.getElementById("cart-bar-total").textContent=money(currentCart.subtotal,currentCart.currency);
    }
  }
  var _loadCart=loadCart;loadCart=async function(){try{return await _loadCart();}finally{syncCards();}};
  var _setQuantity=setQuantity;setQuantity=async function(productId,quantity){var cart=await _setQuantity(productId,quantity);syncCards();return cart;};
  document.addEventListener("click",async function(event){
    var button=event.target.closest?event.target.closest(".qty-minus,.qty-plus"):null;
    if(!button)return;
    var box=button.closest(".card-actions");
    var id=Number(box.dataset.productId);
    var item=(currentCart&&currentCart.items||[]).find(function(x){return x.product_id===id;});
    var qty=item?item.quantity:0;
    var next=button.classList.contains("qty-plus")?qty+1:Math.max(0,qty-1);
    button.disabled=true;
    try{await setQuantity(id,next);}catch(error){show(error.message||"Une erreur est survenue.");}
    finally{button.disabled=false;}
  });
  document.querySelectorAll(".rayon").forEach(function(chip){
    chip.addEventListener("click",function(){
      document.querySelectorAll(".rayon").forEach(function(c){c.classList.toggle("active",c===chip);});
      var category=chip.dataset.category||"";
      document.querySelectorAll(".product-card").forEach(function(card){card.hidden=category!==""&&card.dataset.category!==category;});
    });
  });

  document.querySelectorAll(".add-to-cart").forEach(function(button){
    button.addEventListener("click",async function(){
      button.disabled=true;
      try{
        await loadCart();
        var productId=Number(button.dataset.productId);
        var existing=(currentCart&&currentCart.items||[]).find(function(x){return x.product_id===productId;});
        var chosen=document.getElementById(button.dataset.quantityFrom||"");
        var added=chosen?Math.max(1,Math.floor(Number(chosen.value)||1)):1;
        await setQuantity(productId,(existing?existing.quantity:0)+added);
        if(button.dataset.openCart)await openDrawer();
        else show("Produit ajouté au panier");
      }catch(error){show(error.message||"Une erreur est survenue.");}
      finally{button.disabled=false;}
    });
  });

  var cartButton=document.getElementById("cart-button");
  if(cartButton)cartButton.addEventListener("click",openDrawer);
  var hero=document.querySelector(".hero");
  if(hero&&"IntersectionObserver" in window){
    new IntersectionObserver(function(entries){document.body.classList.toggle("past-hero",!entries[0].isIntersecting);}).observe(hero);
  }
  var cartBar=document.getElementById("cart-bar");
  if(cartBar)cartBar.addEventListener("click",openDrawer);
  loadCart().catch(function(){});
})();
'''
