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
.cart-head{display:flex;align-items:center;justify-content:space-between;padding:18px;border-bottom:1px solid #eee}.cart-head h2{margin:0;font-size:1.2rem}.cart-close{border:0;background:#f4f4f4;border-radius:999px;width:36px;height:36px;cursor:pointer}
.cart-body{padding:16px;overflow:auto;flex:1}.cart-empty{padding:40px 0;text-align:center;color:#777}.cart-item{display:grid;grid-template-columns:64px 1fr auto;gap:12px;padding:12px 0;border-bottom:1px solid #eee}.cart-thumb{width:64px;height:64px;border-radius:12px;object-fit:cover;background:#f2f2f2}.cart-item-name{font-weight:750}.cart-item-price{font-size:.9rem;color:#666;margin-top:4px}.qty-controls{display:flex;align-items:center;gap:8px;margin-top:10px}.qty-controls button{border:1px solid #ddd;background:#fff;width:30px;height:30px;border-radius:8px;cursor:pointer}.remove-item{border:0;background:none;color:#b42318;cursor:pointer;padding:4px}.cart-footer{border-top:1px solid #eee;padding:16px;background:#fff}.cart-total{display:flex;justify-content:space-between;font-weight:800;font-size:1.08rem;margin-bottom:14px}.checkout-panel{margin-top:16px;padding-top:16px;border-top:1px solid #eee}.checkout-panel h3{margin:0 0 12px}.checkout-grid{display:grid;gap:10px}.checkout-grid input,.checkout-grid select,.checkout-grid textarea{width:100%;padding:12px;border:1px solid #ddd;border-radius:10px;font:inherit}.checkout-grid textarea{min-height:72px;resize:vertical}.order-success{padding:20px;background:#f6f7f5;border-radius:14px}.order-reference{font-size:1.25rem;font-weight:850;margin:8px 0}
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
:root{--brand:#171717;--accent:#1a7f37;--on-brand:#fff}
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
.store-footer{padding:26px 16px 40px;text-align:center;color:#999;font-size:.8rem}
@media(max-width:700px){.cart-bar:not([hidden]){display:flex}.store-main{padding-bottom:96px}.toast{bottom:88px}.store-footer{padding-bottom:96px}.hero{border-radius:18px;min-height:130px}.hero.has-banner{min-height:170px}.hero h1{font-size:1.4rem}.hero-body{padding:16px 18px}.info-band{-webkit-mask-image:linear-gradient(90deg,#000 88%,transparent);mask-image:linear-gradient(90deg,#000 88%,transparent)}.product-meta{margin:8px 0}}
.product-image,.product-image *,.detail-media *{text-decoration:none}.product-placeholder span,.detail-placeholder span{color:#b9b9b1}
.catalog-toolbar input{min-width:0}.catalog-toolbar button{flex:none}
.back-link,.cart-button{white-space:nowrap}.store-header .back-link{flex:none}
.on-home .store-name{opacity:0;transition:opacity .2s ease}.past-hero .on-home .store-name{opacity:1}
@media(prefers-reduced-motion:reduce){.product-card{transition:none}.product-card:hover{transform:none}}
/* ---- pages enrichies pour la recherche ---- */
.trail,.product-facts,.related{grid-column:1/-1}.trail{font-size:.88rem;color:#666;margin-bottom:-26px}.trail a{color:#444}
.product-facts h2,.related h2{font-size:1.15rem;margin:0 0 12px}.product-facts dl{margin:0;background:#fff;border:1px solid #eee;border-radius:16px;padding:4px 18px}.product-facts dl div{display:flex;gap:16px;padding:11px 0;border-bottom:1px solid #f0f0f0}.product-facts dl div:last-child{border-bottom:0}.product-facts dt{flex:0 0 140px;color:#666}.product-facts dd{margin:0;font-weight:600}
.related ul{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.related a{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:48px;padding:10px 16px;background:#fff;border:1px solid #eee;border-radius:14px;color:#171717;text-decoration:none}.related strong{white-space:nowrap}
@media(max-width:900px){.trail{margin-bottom:0}}
@media(max-width:700px){.related ul{grid-template-columns:1fr}.product-facts dt{flex-basis:112px}}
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
    return new Intl.NumberFormat("fr-FR").format(Number(value || 0)) + " " + (currency || "XOF");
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
  async function problem(response,fallback){
    try{var body=await response.json();return body.detail||fallback;}catch(_){return fallback;}
  }
  async function ensureCart(){
    var token=localStorage.getItem(tokenKey);
    if(token)return token;
    var response=await fetch("/online/"+encodeURIComponent(slug)+"/cart",{method:"POST"});
    if(!response.ok)throw new Error(await problem(response,"Impossible de créer le panier."));
    var cart=await response.json();
    localStorage.setItem(tokenKey,cart.token);
    currentCart=cart;
    return cart.token;
  }
  async function loadCart(){
    var token=localStorage.getItem(tokenKey);
    if(!token){currentCart=null;if(count)count.textContent="0";return null;}
    var response=await fetch("/online/"+encodeURIComponent(slug)+"/cart/"+encodeURIComponent(token));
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
    var response=await fetch("/online/"+encodeURIComponent(slug)+"/cart/"+encodeURIComponent(token)+"/items",{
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
    var drawer=document.createElement("aside");
    drawer.id="cart-drawer";drawer.className="cart-drawer";drawer.hidden=true;
    drawer.innerHTML='<div class="cart-head"><h2>Votre panier</h2><button class="cart-close" aria-label="Fermer">×</button></div><div id="cart-body" class="cart-body"></div><div id="cart-footer" class="cart-footer"></div>';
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
        if(address)address.hidden=event.target.value!=="delivery";
      }
    });
    drawer.addEventListener("submit",submitCheckout);
  }
  function closeDrawer(){
    var drawer=document.getElementById("cart-drawer"),overlay=document.getElementById("cart-overlay");
    if(drawer)drawer.hidden=true;if(overlay)overlay.hidden=true;
  }
  async function openDrawer(){
    ensureDrawer();
    try{await loadCart();renderDrawer();document.getElementById("cart-drawer").hidden=false;document.getElementById("cart-overlay").hidden=false;}
    catch(error){show(error.message);}
  }
  function renderDrawer(){
    ensureDrawer();
    var body=document.getElementById("cart-body"),footer=document.getElementById("cart-footer");
    if(!currentCart||!(currentCart.items||[]).length){
      body.innerHTML='<div class="cart-empty">Votre panier est vide.</div>';
      footer.innerHTML="";return;
    }
    body.innerHTML=currentCart.items.map(function(item){
      var image=item.image_url?'<img class="cart-thumb" src="'+esc(item.image_url)+'" alt="">':'<div class="cart-thumb"></div>';
      return '<div class="cart-item">'+image+'<div><div class="cart-item-name">'+esc(item.name)+'</div><div class="cart-item-price">'+money(item.unit_price,currentCart.currency)+'</div><div class="qty-controls"><button data-cart-action="dec" data-product-id="'+item.product_id+'">−</button><strong>'+item.quantity+'</strong><button data-cart-action="inc" data-product-id="'+item.product_id+'">+</button></div></div><button class="remove-item" data-cart-action="remove" data-product-id="'+item.product_id+'">Suppr.</button></div>';
    }).join("");
    footer.innerHTML='<div class="cart-total"><span>Total</span><span>'+money(currentCart.subtotal,currentCart.currency)+'</span></div><div class="checkout-panel"><h3>Finaliser la commande</h3><form id="checkout-form" class="checkout-grid"><input name="customer_name" placeholder="Nom et prénom" required maxlength="150"><input name="customer_phone" placeholder="Téléphone" required maxlength="40"><select id="delivery-mode" name="delivery_mode"><option value="pickup">Retrait</option><option value="delivery">Livraison</option></select><select name="payment_method"><option value="cash_on_delivery">Paiement à la livraison / au retrait</option><option value="mobile_money">Mobile Money (à confirmer)</option></select><div id="delivery-address-wrap" hidden><input name="delivery_address" placeholder="Adresse de livraison" maxlength="500"></div><textarea name="notes" placeholder="Note pour le commerçant" maxlength="500"></textarea><button class="checkout-submit" type="submit">Commander</button></form></div>';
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
    button.disabled=true;
    try{
      var response=await fetch("/online/"+encodeURIComponent(slug)+"/cart/"+encodeURIComponent(token)+"/checkout",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)
      });
      if(!response.ok)throw new Error(await problem(response,"Impossible de créer la commande."));
      var order=await response.json();
      localStorage.removeItem(tokenKey);currentCart=null;if(count)count.textContent="0";
      updateBar();
      var trackingUrl="/shop/"+encodeURIComponent(slug)+"/order/"+encodeURIComponent(order.reference)+"?phone="+encodeURIComponent(payload.customer_phone);
      document.getElementById("cart-body").innerHTML='<div class="order-success"><strong>Commande enregistrée</strong><div class="order-reference">'+esc(order.reference)+'</div><div>Total : '+money(order.total,order.currency)+'</div><div>Statut : '+esc(order.status_label||order.status)+'</div><div>Paiement : '+esc(order.payment_status_label||order.payment_status)+'</div><p><a href="'+esc(trackingUrl)+'">Suivre ma commande</a></p></div>';
      document.getElementById("cart-footer").innerHTML="";
    }catch(error){show(error.message);}finally{button.disabled=false;}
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
        await setQuantity(productId,(existing?existing.quantity:0)+1);
        show("Produit ajouté au panier");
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
