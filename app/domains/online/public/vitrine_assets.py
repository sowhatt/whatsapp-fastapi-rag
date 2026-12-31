"""Habillage des boutiques enrichies, chargé après storefront.css (jamais par les autres boutiques)."""

VITRINE_VERSION = "20261231b"

VITRINE_CSS = r'''
body.vitrine{--ink:#1d1a17;--soft:#6a635b;--line:#e6e1da;background:#fff;color:var(--ink);line-height:1.5}
.vitrine h1,.vitrine h2{letter-spacing:-.022em;text-wrap:balance}
.vitrine :focus-visible{outline:3px solid var(--ink);outline-offset:3px}
.vitrine .front :focus-visible{outline-color:#fff}
.demo-strip{margin:0;padding:8px 16px;text-align:center;font-size:.85rem;background:#1d1a17;color:#fff}
.vitrine .store-header{backdrop-filter:none;background:#fff;border-color:var(--line)}
.vitrine .header-inner{max-width:1240px;gap:20px;padding:12px 24px}
.vitrine a.store-name{color:var(--ink);text-decoration:none;font-size:1.15rem}
.search{box-sizing:border-box;min-width:0;display:flex;flex:1;max-width:420px;margin-left:auto}.search input{flex:1 1 0;width:0;min-width:0;min-height:44px;border:1px solid #8d857b;border-right:0;border-radius:10px 0 0 10px;padding:0 14px;font:inherit}.search button{border:0;border-radius:0 10px 10px 0;padding:0 16px;background:var(--brand);color:var(--on-brand);font:inherit;font-weight:650;cursor:pointer}
.vitrine .cart-button{margin-left:0;min-height:44px;border-radius:10px;font:inherit;font-weight:700}
.wrap{max-width:1240px;margin:auto;padding:0 24px 72px}
.front{display:grid;grid-template-columns:1fr 1.05fr;margin:20px 0 28px;border-radius:20px;overflow:hidden;background:var(--deep);color:#fff}
.front-text{padding:52px 48px;align-self:center}.front.no-photo .front-text{padding:36px 40px}.front h1{font-size:clamp(2.1rem,4.6vw,3.7rem);line-height:1.03;margin:0 0 16px}
.front p{margin:0 0 14px;max-width:44ch;font-size:1.06rem}.front .place{font-weight:650;opacity:.92}
.front .path{font-size:.92rem;margin-bottom:22px}.front .path a{color:#fff}
.actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:24px}.btn{display:inline-flex;align-items:center;justify-content:center;gap:9px;min-height:48px;padding:0 20px;border-radius:12px;font-weight:700;text-decoration:none}
.btn-light{background:#fff;color:#1d1a17}.btn-line{border:1.5px solid rgba(255,255,255,.75);color:#fff}
.front-photos{display:grid;gap:4px;min-height:380px;grid-template-columns:1.45fr 1fr;grid-template-rows:1fr 1fr}.front-photos img{width:100%;height:100%;min-height:0;object-fit:cover;display:block}.front-photos img:first-child{grid-row:1/3}
.front-photos.n1{grid-template-columns:1fr;grid-template-rows:1fr}.front-photos.n1 img:first-child{grid-row:auto}.front-photos.n2{grid-template-rows:1fr}.front-photos.n2 img:first-child{grid-row:auto}
.front.no-photo{grid-template-columns:1fr}
/* Cases carrées, comme dans la liste : la photo d'un produit reste entière, son fond blanc se fond dans la teinte. */
.front-photos.whole{background:var(--tint);min-height:0;height:auto;align-self:stretch;align-content:center;grid-template-columns:2fr 1fr;grid-template-rows:none}.front-photos.whole img{object-fit:contain;height:auto;aspect-ratio:1;mix-blend-mode:multiply}
.front-photos.whole.n1{grid-template-columns:1fr}.front-photos.whole.n1 img{width:min(100%,460px);margin:auto}.front-photos.whole.n2{grid-template-columns:1fr 1fr}
.shelf{display:flex;align-items:center;flex-wrap:wrap;gap:12px 20px;margin-bottom:20px;padding-bottom:16px;border-bottom:1px solid var(--line)}
.shelf nav{display:flex;gap:8px;overflow-x:auto;flex:1 1 auto;scrollbar-width:none;padding:3px}.shelf nav a{flex:none;display:flex;align-items:center;min-height:44px;padding:0 16px;border:1px solid #c9c2b8;border-radius:10px;color:var(--ink);text-decoration:none;font-weight:600}.shelf nav a[aria-current]{background:var(--brand);border-color:var(--brand);color:var(--on-brand)}
.tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px 18px}.tools label{display:flex;align-items:center;gap:8px;min-height:44px}.tools input{width:20px;height:20px;accent-color:var(--brand)}.tools select{min-height:44px;border:1px solid #8d857b;border-radius:10px;background:#fff;padding:0 10px;font:inherit;color:inherit}
.vitrine .catalog-grid{gap:32px 20px}
.vitrine .product-card{display:flex;flex-direction:column;border:0;border-radius:0;box-shadow:none;background:none;overflow:visible}.vitrine .product-card:hover{box-shadow:none;transform:none}
.vitrine .product-image{border-radius:14px;overflow:hidden;background:#f4f1ec}.vitrine .product-image img{transition:transform .35s ease}.vitrine .product-card:hover .product-image img{transform:scale(1.035)}
.vitrine .product-body{display:flex;flex-direction:column;flex:1;padding:12px 0 0}.vitrine .product-name{min-height:0;font-weight:600;font-size:1rem;color:var(--ink)}
.vitrine .product-meta{margin:4px 0 12px}.vitrine .product-price{font-size:1.18rem}.vitrine .card-actions{margin-top:auto}
.vitrine .add-to-cart{min-height:46px;font:inherit;font-weight:700}.vitrine .product-placeholder,.vitrine .detail-placeholder{background:var(--tint)}.vitrine .product-placeholder span,.vitrine .detail-placeholder span{color:var(--brand);opacity:.45}
.vitrine .badge{border-radius:6px}
.product{display:grid;grid-template-columns:1.1fr .9fr;gap:52px;margin:18px 0 56px}.trail{padding-top:18px;font-size:.92rem;color:var(--soft)}.trail a{color:var(--ink)}
.vitrine .detail-media{border:0;border-radius:20px;background:#f4f1ec}.buy{align-self:center}
.buy h1{font-size:clamp(1.8rem,3.4vw,2.7rem);line-height:1.08;margin:0 0 12px}.buy .price{font-size:2rem;font-weight:800;letter-spacing:-.02em;margin:0 0 10px}.buy .text{font-size:1.06rem;max-width:52ch;margin:18px 0 22px}
.buy .primary-action{min-height:54px;font-size:1.05rem}.vitrine .second-action{margin-top:10px;min-height:52px;background:#fff;color:var(--ink);border:1.5px solid var(--ink)}
.unit{margin:-4px 0 12px;color:var(--soft)}
.pick{margin:0 0 18px}.pick label{display:block;font-weight:650;margin-bottom:6px}.pick div{display:inline-flex;border:1px solid #8d857b;border-radius:12px;overflow:hidden}.pick button{width:50px;height:48px;border:0;background:#f4f1ec;color:var(--ink);font-size:1.3rem;cursor:pointer}.pick input{width:64px;border:0;text-align:center;font:inherit;font-weight:700;-moz-appearance:textfield;appearance:textfield}.pick input::-webkit-inner-spin-button{appearance:none}
.links{display:flex;flex-wrap:wrap;gap:4px 22px;margin-top:14px}.links a,.links button{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:0;border:0;background:none;font:inherit;font-weight:650;color:var(--ink);text-decoration:underline;text-underline-offset:4px;cursor:pointer}
.slides{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none}.slides::-webkit-scrollbar{display:none}.slides img{flex:0 0 100%;width:100%;height:100%;object-fit:cover;scroll-snap-align:start}
.gallery{min-width:0}.thumbs{display:flex;gap:10px;margin-top:12px}.thumbs button{width:76px;height:76px;padding:0;border:2px solid transparent;border-radius:12px;overflow:hidden;background:none;cursor:pointer}.thumbs button[aria-current]{border-color:var(--ink)}.thumbs img{width:100%;height:100%;object-fit:cover;display:block}
.facts{margin:26px 0 0;border-top:1px solid var(--line)}.facts div{display:flex;gap:16px;padding:11px 0;border-bottom:1px solid var(--line)}.facts dt{flex:0 0 116px;color:var(--soft)}.facts dd{margin:0;font-weight:600}
.more h2{font-size:1.5rem;margin:0 0 18px}
.wa-float{position:fixed;right:20px;bottom:20px;z-index:19;display:grid;place-items:center;width:58px;height:58px;border-radius:50%;background:#15703a;color:#fff;box-shadow:0 6px 20px rgba(0,0,0,.25)}
.vitrine .store-footer{color:var(--soft);border-top:1px solid var(--line)}
.credits{margin:14px auto 0;max-width:520px}.credits summary{cursor:pointer;min-height:32px}.credits ul{list-style:none;padding:0;margin:0;line-height:1.9}.credits a{color:inherit}
@media(max-width:900px){.front{grid-template-columns:1fr}.front-photos{order:-1;min-height:0;height:min(62vw,380px)}.front-photos.whole{height:auto}.front-photos.whole.n1 img{width:min(68vw,380px)}.front-text,.front.no-photo .front-text{padding:28px 24px 30px}.product{grid-template-columns:1fr;gap:22px}.buy{align-self:start}}
@media(max-width:640px){.vitrine .header-inner{flex-wrap:wrap;gap:10px;padding:10px 16px}.vitrine a.store-name{flex:1 1 0}.vitrine .cart-button{margin-left:auto}.search{order:3;flex:1 0 100%;width:100%;min-width:0;max-width:none}.wrap{padding:0 16px 40px}.front{margin:14px 0 20px;border-radius:16px}.actions .btn{flex:1 1 auto}.shelf nav{flex-basis:100%;margin:0 -16px;padding:3px 16px}.tools{width:100%;justify-content:space-between;flex-wrap:nowrap}.tools select{min-width:0;max-width:44vw}.tools label{min-width:0}.vitrine .catalog-grid{gap:26px 12px}.vitrine .product-meta{flex-direction:column;align-items:flex-start;gap:6px}.wa-float{position:static;order:2;flex:none;width:44px;height:44px;box-shadow:none}.wa-float svg{width:24px;height:24px}.vitrine .cart-button{order:1}}
@media(prefers-reduced-motion:reduce){.vitrine .product-image img{transition:none}.vitrine .product-card:hover .product-image img{transform:none}}
'''

VITRINE_JS = r'''
(function(){
  var field=document.getElementById("quantite");
  if(field)document.querySelectorAll(".pick [data-step]").forEach(function(button){
    button.addEventListener("click",function(){
      field.value=Math.min(999,Math.max(1,(Math.floor(Number(field.value))||1)+Number(button.dataset.step)));
    });
  });
  var slides=document.querySelector(".slides"),thumbs=Array.prototype.slice.call(document.querySelectorAll(".thumbs button"));
  if(slides){
    thumbs.forEach(function(thumb,index){thumb.addEventListener("click",function(){slides.scrollTo({left:index*slides.clientWidth});});});
    slides.addEventListener("scroll",function(){
      var current=Math.round(slides.scrollLeft/slides.clientWidth);
      thumbs.forEach(function(thumb,index){if(index===current)thumb.setAttribute("aria-current","true");else thumb.removeAttribute("aria-current");});
    },{passive:true});
  }
  var share=document.getElementById("partager");
  if(share)share.addEventListener("click",async function(){
    var url=share.dataset.url;
    if(navigator.share){try{await navigator.share({title:document.title,url:url});}catch(_){}return;}
    try{await navigator.clipboard.writeText(url);share.textContent="Lien copié";}catch(_){share.textContent=url;}
  });
})();
(function(){
  var grid=document.getElementById("produits"),sort=document.getElementById("tri"),only=document.getElementById("dispo");
  if(!grid||!sort||!only)return;
  var cards=Array.prototype.slice.call(grid.querySelectorAll(".product-card")),none=document.getElementById("aucun");
  function price(card){return card.dataset.price===""?Infinity:Number(card.dataset.price);}
  function apply(){
    var list=cards.slice(),shown=0;
    if(sort.value==="asc")list.sort(function(a,b){return price(a)-price(b);});
    if(sort.value==="desc")list.sort(function(a,b){return (price(b)===Infinity?-1:price(b))-(price(a)===Infinity?-1:price(a));});
    list.forEach(function(card){card.hidden=only.checked&&card.dataset.available!=="1";if(!card.hidden)shown++;grid.appendChild(card);});
    if(none)none.hidden=shown>0;
  }
  sort.addEventListener("change",apply);only.addEventListener("change",apply);apply();
})();
'''
