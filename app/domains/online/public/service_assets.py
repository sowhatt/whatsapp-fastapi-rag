"""Formulaires « Réserver » et « Demander un devis » de la page d'une prestation (les deux présentations)."""

SERVICE_VERSION = "20261231d"

SERVICE_CSS = r'''
#prestation [hidden]{display:none!important}
.service-actions{display:grid;gap:10px;margin-top:20px}.service-actions .second-action{background:#fff;color:var(--brand);border:1.5px solid var(--brand);border-radius:12px;min-height:52px;font:inherit;font-weight:700;cursor:pointer;width:100%}
.service-actions .primary-action{border:0;border-radius:12px;min-height:52px;font:inherit;font-weight:700;cursor:pointer;width:100%;margin:0;background:var(--brand);color:var(--on-brand)}
.service-actions [aria-expanded=true]{display:none}
.service-form{scroll-margin-top:130px;margin-top:20px;padding:20px;border:1px solid #d9d3ca;border-radius:16px;background:#fff}.service-form h2{font-size:1.25rem;margin:0 0 4px}.service-form form{display:grid;gap:16px;margin-top:16px}
.service-form h2:focus{outline:none}.service-form p{margin:0}.service-form .hint{color:#5f5850;font-size:.94rem}
.service-form label,.service-form legend{display:block;font-weight:650;margin:0 0 6px;padding:0}.service-form fieldset{border:0;padding:0;margin:0;min-width:0}
.service-form input:not([type=radio]),.service-form select,.service-form textarea{box-sizing:border-box;width:100%;min-height:48px;border:1px solid #8d857b;border-radius:10px;padding:10px 14px;font:inherit;font-size:16px;background:#fff;color:inherit}
.service-form textarea{min-height:84px;resize:vertical}
.service-days{display:flex;gap:8px;overflow-x:auto;padding:3px;margin:0 -3px;scrollbar-width:thin}.service-times{display:grid;grid-template-columns:repeat(auto-fill,minmax(76px,1fr));gap:8px}
.service-form .choice{position:relative;margin:0;flex:none}.service-form .choice input{position:absolute;opacity:0;inset:0;width:100%;height:100%;margin:0;cursor:pointer}
.service-form .choice span{display:flex;align-items:center;justify-content:center;min-height:46px;padding:0 14px;border:1px solid #8d857b;border-radius:10px;font-weight:600;white-space:nowrap}
.service-form .choice input:checked+span{background:var(--brand);border-color:var(--brand);color:var(--on-brand)}.service-form .choice input:focus-visible+span{outline:3px solid #1d1a17;outline-offset:2px}
.service-places{display:flex;flex-wrap:wrap;gap:8px}
.service-form .send{border:0;border-radius:12px;min-height:52px;background:var(--brand);color:var(--on-brand);font:inherit;font-weight:700;cursor:pointer}.service-form .send:disabled{opacity:.6;cursor:default}
.service-form .error{color:#a3200f;font-weight:600}.service-form .done{display:grid;gap:10px}.service-form .done h2:focus{outline:none}
.service-form .done a{display:inline-flex;align-items:center;justify-content:center;min-height:50px;border-radius:12px;background:#15703a;color:#fff;font-weight:700;text-decoration:none;padding:0 18px}
.service-facts{display:flex;flex-wrap:wrap;gap:6px 14px;margin:10px 0 0;padding:0;list-style:none;font-weight:600}
.service-link{display:flex;align-items:center;justify-content:center;min-height:44px;border-radius:10px;background:var(--brand);color:var(--on-brand);font-weight:700;text-decoration:none}
.home-agenda{scroll-margin-top:120px;margin:0 0 28px}.home-agenda .service-form{margin:0}.home-agenda .service-form h2{font-size:1.5rem}@media(min-width:900px){.home-agenda form{grid-template-columns:1fr 1fr;align-items:start}.home-agenda form>.send,.home-agenda form>.error{grid-column:1/-1}}
#prestation-info{margin-top:8px;font-weight:600}
.models{margin:0 0 28px}.models h2{font-size:1.5rem;margin:0 0 14px}
.model-strip{display:flex;gap:14px;overflow-x:auto;scroll-snap-type:x proximity;scroll-padding:4px;margin:0 -4px;padding:4px 4px 12px;list-style:none;scrollbar-width:thin}
.model-strip li{flex:0 0 min(68vw,230px);scroll-snap-align:start;display:flex;flex-direction:column;gap:6px}.model-strip h3{margin:4px 0 0;font-size:1.05rem;overflow-wrap:anywhere}.model-strip .hint{margin:0;color:#5f5850;font-size:.94rem}
.model-shot{display:grid;place-items:center;aspect-ratio:4/5;border-radius:14px;overflow:hidden;background:var(--tint,#f1efec)}.model-shot img{width:100%;height:100%;object-fit:cover;display:block}
.video-only{background:var(--brand);color:var(--on-brand);text-decoration:none;font-size:2.6rem}
.model-video{display:inline-flex;align-items:center;min-height:44px;color:var(--brand);font-weight:650}.model-strip .service-link{margin-top:auto;padding:0 12px;text-align:center}
.model-chosen{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 8px 8px 14px;border-radius:10px;background:var(--tint,#f1efec);font-weight:600}.service-form .model-chosen button{min-height:44px;border:0;background:none;color:var(--brand);font:inherit;font-weight:700;text-decoration:underline;cursor:pointer}
#photo-modele{border:0;padding:0;background:none;max-width:min(94vw,640px);max-height:92vh}#photo-modele::backdrop{background:rgba(15,12,10,.86)}#photo-modele img{display:block;max-width:100%;max-height:78vh;margin:auto;border-radius:12px}#photo-modele button{display:block;margin:14px auto 0;min-height:48px;padding:0 26px;border:0;border-radius:12px;background:#fff;color:#1d1a17;font:inherit;font-weight:700;cursor:pointer}
.practical a.way{display:flex;width:fit-content;align-items:center;min-height:48px;margin-top:8px;padding:0 20px;border-radius:12px;border:1.5px solid currentColor;font-weight:700;text-decoration:none}.practical{margin-top:40px;max-width:720px}.practical h2{font-size:1.5rem;margin:0 0 4px}.practical .facts{margin-top:12px}.practical .facts a{color:var(--brand)}
.service-time{margin:0 0 8px;color:#5f5850;font-size:.94rem}
'''

SERVICE_JS = r'''
(function(){
  document.addEventListener("click",function(event){
    var link=event.target.closest("[data-zoom]");if(!link||!window.HTMLDialogElement||event.metaKey||event.ctrlKey)return;
    event.preventDefault();
    var box=document.createElement("dialog"),img=document.createElement("img"),close=document.createElement("button");
    box.id="photo-modele";img.src=link.href;img.alt=link.querySelector("img").alt;close.type="button";close.textContent="Fermer";
    box.append(img,close);document.body.append(box);
    box.addEventListener("click",function(){box.close();});box.addEventListener("close",function(){box.remove();link.focus();});box.showModal();
  });
  var root=document.getElementById("prestation");if(!root)return;
  var pick=document.getElementById("prestation-choisie"),turn=0;
  function base(){return "/online/"+encodeURIComponent(document.body.dataset.storeSlug)+"/services/"+encodeURIComponent(root.dataset.productId);}
  var me="whatzabi_client",days=null;
  function $(id){return document.getElementById(id);}
  function el(tag,attrs,text){var n=document.createElement(tag);Object.keys(attrs||{}).forEach(function(k){n.setAttribute(k,attrs[k]);});if(text!=null)n.textContent=text;return n;}
  async function call(path,body){
    var response;
    try{response=await fetch(base()+path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});}
    catch(_){throw new Error("Connexion coupée. Vérifiez votre réseau puis réessayez : votre demande ne sera pas envoyée deux fois.");}
    var data={};try{data=await response.json();}catch(_){}
    if(!response.ok){var e=new Error(typeof data.detail==="string"?data.detail:"Vérifiez ce que vous avez écrit puis réessayez.");e.status=response.status;throw e;}
    return data;
  }
  function choice(name,value,label,checked){
    var box=el("label",{"class":"choice"}),input=el("input",{type:"radio",name:name,value:value,required:""});
    if(checked)input.checked=true;box.append(input,el("span",{},label));return box;
  }
  function times(date){
    var day=days.filter(function(d){return d.date===date;})[0],box=$("creneaux");box.replaceChildren();
    if(day)day.slots.forEach(function(t){box.append(choice("time",t,t,false));});
    $("heures").hidden=!day;
  }
  async function loadDays(){
    var current=++turn,note=$("jours-note"),list=$("jours");note.textContent="Recherche des créneaux libres…";note.hidden=false;
    try{var found=(await call("/slots")).days;if(current!==turn)return;days=found;}
    catch(e){if(current!==turn)return;days=null;note.textContent=e.message;list.replaceChildren();$("heures").hidden=true;return;}
    list.replaceChildren();
    if(!days.length){note.textContent="Aucun créneau libre dans les trois prochaines semaines. Écrivez à la boutique.";$("heures").hidden=true;return;}
    note.hidden=true;
    days.forEach(function(d,i){list.append(choice("date",d.date,d.label,i===0));});
    times(days[0].date);
  }
  function fill(form){
    try{var saved=JSON.parse(localStorage.getItem(me)||"{}");["customer_name","customer_phone"].forEach(function(k){if(!form.elements[k].value)form.elements[k].value=saved[k]||"";});}catch(_){}
  }
  function address(){
    var box=$("adresse");if(!box)return;var picked=document.querySelector("#rdv-form [name=place]:checked");
    var both=root.dataset.place==="both",home=(both&&picked?picked.value:root.dataset.place)==="home",where=$("lieux");
    if(where){where.hidden=!both;where.disabled=!both;}box.hidden=!home;box.querySelector("input").required=home;
  }
  function open(kind){
    ["rdv","devis"].forEach(function(id){
      var panel=$(id),button=root.querySelector('[aria-controls="'+id+'"]');if(!panel)return;
      panel.hidden=id!==kind;button.setAttribute("aria-expanded",String(id===kind));
    });
    fill($(kind).querySelector("form"));
    if(kind==="rdv"){address();if(!days)loadDays();}
    $(kind).scrollIntoView({block:"start"});$(kind).querySelector("h2").focus({preventScroll:true});
  }
  root.querySelectorAll("[aria-controls]").forEach(function(b){b.addEventListener("click",function(){open(b.getAttribute("aria-controls"));});});
  function choose(){
    var option=pick.selectedOptions[0];root.dataset.productId=pick.value;root.dataset.place=option.dataset.place;$("prestation-info").textContent=option.dataset.info;
    days=null;$("jours").replaceChildren();$("heures").hidden=true;address();loadDays();
  }
  if(pick){fill($("rdv-form"));choose();pick.addEventListener("change",choose);}
  else if(location.hash==="#rdv"&&$("rdv"))open("rdv");
  var model=null;
  function showModel(){
    root.querySelectorAll(".model-chosen").forEach(function(n){n.remove();});if(!model)return;
    root.querySelectorAll(".service-form form").forEach(function(form){
      var line=el("p",{"class":"model-chosen"}),drop=el("button",{type:"button"},"Retirer");
      line.append(el("span",{},"Votre choix : "+model.title),drop);drop.addEventListener("click",function(){model=null;showModel();});form.prepend(line);
    });
  }
  function want(link){
    model={id:Number(link.dataset.model),title:link.dataset.title};showModel();
    if(!pick){open(link.dataset.panel);return;}
    if(link.dataset.product&&pick.value!==link.dataset.product){pick.value=link.dataset.product;choose();}
    $("rdv").scrollIntoView({block:"start"});$("rdv").querySelector("h2").focus({preventScroll:true});
  }
  document.addEventListener("click",function(event){
    var link=event.target.closest("a[data-model]");if(!link||!root.querySelector(".service-form form"))return;
    event.preventDefault();want(link);
  });
  var asked=new URLSearchParams(location.search).get("modele"),wanted=asked&&/^\d+$/.test(asked)&&document.querySelector('a[data-model="'+asked+'"]');
  if(wanted)want(wanted);
  root.addEventListener("change",function(event){
    if(event.target.name==="date")times(event.target.value);
    if(event.target.name==="place")address();
  });
  root.addEventListener("submit",async function(event){
    event.preventDefault();
    var form=event.target,panel=form.closest(".service-form"),booking=panel.id==="rdv",button=form.querySelector(".send"),error=form.querySelector(".error");
    var data=new FormData(form),body={customer_name:data.get("customer_name"),customer_phone:data.get("customer_phone"),notes:data.get("notes")||null,model_id:model?model.id:null};
    error.hidden=true;
    if(booking){
      if(!data.get("date")||!data.get("time")){error.textContent="Choisissez un jour et une heure.";error.hidden=false;return;}
      body.starts_at=data.get("date")+"T"+data.get("time");body.place=data.get("place")||null;body.address=data.get("address")||null;
    }else{
      body.details={};form.querySelectorAll("[data-field]").forEach(function(f){if(f.value.trim())body.details[f.dataset.field]=f.value;});
    }
    button.disabled=true;
    try{
      var result=await call(booking?"/appointments":"/quotes",body);
      try{localStorage.setItem(me,JSON.stringify({customer_name:body.customer_name,customer_phone:body.customer_phone}));}catch(_){}
      var done=el("div",{"class":"done",role:"status"}),title=el("h2",{tabindex:"-1"},booking?"Demande envoyée":"Demande de devis envoyée");
      done.append(title,el("p",{},booking?result.kind+" : "+result.service+", "+result.when+(result.model?", modèle « "+result.model+" »":"")+".":"Votre demande concerne « "+result.service+" »."),
        el("p",{"class":"hint"},booking?"La boutique doit encore confirmer ce rendez-vous. Elle vous répond au "+body.customer_phone+".":"La boutique prépare le prix et vous répond au "+body.customer_phone+"."));
      if(result.merchant_whatsapp_url)done.append(el("a",{href:result.merchant_whatsapp_url,target:"_blank",rel:"noopener"},"Prévenir la boutique sur WhatsApp"));
      panel.replaceChildren(done);var actions=root.querySelector(".service-actions");if(actions)actions.hidden=true;model=null;title.focus();panel.scrollIntoView({block:"nearest"});
    }catch(e){
      error.textContent=e.message;error.hidden=false;
      if(booking&&e.status===409)await loadDays();
    }finally{button.disabled=false;}
  });
})();
'''
