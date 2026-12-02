/* Shared activation/settings controls. Suggestions are never persisted on read. */
window.ShopTimezone = {
  fields(container, shop, zones) {
    container.replaceChildren();
    const title=document.createElement('p');
    title.textContent=shop.name+' · Boutique #'+shop.shop_id+(shop.country_code?' · Pays renseigné : '+shop.country_code:'')+(shop.address?' · Ville / adresse : '+shop.address:'');
    const countryLabel=document.createElement('label');countryLabel.textContent='Pays de cette boutique';
    const country=document.createElement('select');country.required=true;country.dataset.timezone='country';
    for(const [code,name] of [['','Choisir un pays…'],['BJ','Bénin'],['SN','Sénégal'],['FR','France'],['CI','Côte d’Ivoire'],['TG','Togo'],['BF','Burkina Faso'],['ML','Mali'],['NE','Niger']])country.append(new Option(name,code));
    if(shop.country_code && !Array.from(country.options).some(option=>option.value===shop.country_code))country.append(new Option(shop.country_code,shop.country_code));
    country.value=shop.country_code || '';countryLabel.append(country);
    const label=document.createElement('label');label.textContent='Fuseau métier de cette boutique';
    const select=document.createElement('select');select.required=true;select.dataset.timezone='choice';
    select.append(new Option('Choisir un fuseau…',''));
    for(const zone of zones) select.append(new Option(zone.replaceAll('_',' ')+' — '+zone,zone));
    const defaults={BJ:'Africa/Porto-Novo',SN:'Africa/Dakar',FR:'Europe/Paris'};
    const suggestion=defaults[country.value];
    const proposed=shop.business_timezone || suggestion || '';
    select.value=zones.includes(proposed)?proposed:'';
    label.append(select);
    const hint=document.createElement('p');
    hint.textContent=shop.business_timezone?'Fuseau enregistré : '+shop.business_timezone:
      suggestion?'Suggestion à confirmer'+(shop.country_code==='FR'?' pour la France métropolitaine ; choisissez un autre fuseau pour un autre territoire':'')+' : '+suggestion:
      'Choisissez selon le lieu de la boutique.';
    const effect=document.createElement('p');effect.textContent='Ce réglage détermine les jours des périodes et exports. Une modification change le regroupement par dates, sans modifier les opérations, leurs dates ni leurs montants.';
    const confirmation=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.required=true;check.dataset.timezone='confirmation';check.style.width='auto';check.style.height='auto';
    confirmation.append(check,document.createTextNode(' Je confirme le pays et le fuseau de cette boutique, ainsi que son effet sur le regroupement par dates.'));
    country.onchange=()=>{
      const proposed=defaults[country.value] || '';
      select.value=zones.includes(proposed)?proposed:'';
      check.checked=false;
      hint.textContent=proposed?'Suggestion à confirmer : '+proposed+(country.value==='FR'?' (France métropolitaine ; adaptez pour un autre territoire).':'.'):'Choisissez selon le lieu de la boutique.';
    };
    select.onchange=()=>{check.checked=false;};container.append(title,countryLabel,label,hint,effect,confirmation);
    return ()=>({shop_id:shop.shop_id,country_code:country.value,previous_country_code:shop.previous_country_code || null,business_timezone:select.value,confirmed:check.checked,previous_timezone:shop.business_timezone || null});
  },
  async mount(container, {api, current, saved, edit=false}) {
    container.hidden=false;container.textContent='Chargement de la configuration…';
    try {
      const settings=await api('/pwa/settings/commerce');
      if(!current())return;
      container.replaceChildren();
      const title=document.createElement('h2');title.textContent=settings.business_timezone?'Fuseau de la boutique':'Terminez la configuration de cette boutique';container.append(title);
      if(settings.business_timezone && !edit){
        const note=document.createElement('p');note.textContent=(settings.shop_country_code || settings.country_code || '')+' · '+settings.business_timezone+' · Configuration enregistrée.';container.append(note);
        if(['OWNER','MANAGER'].includes(settings.role)){
          const change=document.createElement('button');change.type='button';change.textContent='Modifier le pays ou le fuseau';
          change.onclick=()=>this.mount(container,{api,current,saved,edit:true});container.append(change);
        }
        return;
      }
      if(!['OWNER','MANAGER'].includes(settings.role)){
        const note=document.createElement('p');note.textContent='Contactez le responsable de cette boutique : le propriétaire ou le manager doit confirmer le fuseau. Les autres fonctions restent disponibles.';container.append(note);return;
      }
      const catalog=await api('/pwa/settings/timezones');if(!current())return;
      const form=document.createElement('form'),fields=document.createElement('div');
      const choice=this.fields(fields,{shop_id:settings.active_shop_id,name:settings.active_shop_name,address:settings.active_shop_address,country_code:settings.shop_country_code || settings.country_code,previous_country_code:settings.shop_country_code,business_timezone:settings.business_timezone},catalog.timezones);
      const submit=document.createElement('button');submit.type='submit';submit.textContent='Confirmer et enregistrer le fuseau';
      const read=document.createElement('button');read.type='button';read.textContent='Relire la configuration enregistrée';
      const status=document.createElement('p');status.setAttribute('role','status');
      form.append(fields,submit,read,status);container.append(form);
      read.onclick=()=>this.mount(container,{api,current,saved,edit});
      form.onsubmit=async event=>{
        event.preventDefault();if(!current())return;
        const payload=choice();submit.disabled=true;status.textContent='Enregistrement…';
        try {
          let data;
          try {data=await api('/pwa/settings/commerce/timezone',{method:'PATCH',body:JSON.stringify(payload)});}
          catch(error){
            if(!current())return;
            if(error.status && error.status<500)throw error;
            // Recovery reads the durable configuration; never creates a shop or retries activation.
            const actual=await api('/pwa/settings/commerce');
            if(actual.active_shop_id!==payload.shop_id || actual.business_timezone!==payload.business_timezone || actual.shop_country_code!==payload.country_code)throw error;
            data=actual;
          }
          if(!current() || data.active_shop_id!==payload.shop_id)return;
          status.textContent='Fuseau confirmé et enregistré.';
          await saved(data);
        }catch(error){if(current())status.textContent=error.message+' Vous pouvez relire la configuration puis réessayer.';}
        finally{if(current())submit.disabled=false;}
      };
    }catch(error){if(current())container.textContent='Configuration indisponible : '+error.message+'. Actualisez pour réessayer.';}
  }
};
