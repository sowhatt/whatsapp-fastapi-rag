/* Run with node and Playwright installed; all network responses are synthetic. */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const widget = fs.readFileSync(path.join(root, 'app/pwa/shop-timezone.js'), 'utf8');
const activation = fs.readFileSync(path.join(root, 'app/pwa/activation.html'), 'utf8');
const zones = ['Africa/Porto-Novo', 'Africa/Dakar', 'Europe/Paris', 'America/Guadeloupe'];
(async () => {
  const browser = await chromium.launch({headless:true});
  const results = [];
  try {
    for (const [country,zone] of [['BJ',zones[0]],['SN',zones[1]],['FR',zones[2]]]) {
      const page = await browser.newPage({timezoneId:'Pacific/Honolulu'});
      const submitted = [];
      await page.route('**/*', async route => {
        const url = new URL(route.request().url());
        if(url.pathname === '/auth/activation')return route.fulfill({contentType:'text/html',body:activation});
        if(url.pathname === '/auth/shop-timezone.js')return route.fulfill({contentType:'text/javascript',body:widget});
        if(url.pathname === '/auth/activation-context')return route.fulfill({json:{activated:false,shops:[{shop_id:1,name:'Synthetic',country_code:country,business_timezone:null,previous_country_code:null}],timezones:zones}});
        if(url.pathname === '/auth/activate'){
          submitted.push(route.request().postDataJSON());
          return route.fulfill({json:{activated:true}});
        }
        return route.abort();
      });
      await page.goto('http://whatzabi.test/auth/activation#token=synthetic-invitation-1234567890');
      assert.equal(await page.locator('[data-timezone=country]').inputValue(),country);
      assert.equal(await page.locator('[data-timezone=choice]').inputValue(),zone);
      assert.equal(await page.locator('[data-timezone=confirmation]').isChecked(),false);
      await page.fill('#password','Synthetic-password!');
      await page.fill('#confirmation','Synthetic-password!');
      await page.click('#submit');
      assert.equal(submitted.length,0,'Confirmation is mandatory');
      await page.check('[data-timezone=confirmation]');
      await page.click('#submit');
      await page.locator('#success-section').waitFor({state:'visible'});
      assert.equal(submitted[0].shop_timezones[0].country_code,country);
      assert.equal(submitted[0].shop_timezones[0].business_timezone,zone);
      assert.equal(submitted[0].shop_timezones[0].confirmed,true);
      assert(!page.url().includes('token='));
      results.push('activation '+country+' '+zone);
      await page.close();
    }
    const page = await browser.newPage({timezoneId:'Europe/Paris'});
    await page.setContent('<section id="setup"></section>');
    await page.addScriptTag({content:widget});
    await page.evaluate(zones => {
      window.saved=0;window.writes=0;
      window.settings={active_shop_id:1,active_shop_name:'Existing',role:'OWNER',country_code:null,shop_country_code:null,business_timezone:null};
      window.api=async (url,options)=>{
        if(url.endsWith('/timezones'))return {timezones:zones};
        if(options?.method==='PATCH'){
          window.writes++;
          const payload=JSON.parse(options.body);
          Object.assign(settings,{business_timezone:payload.business_timezone,shop_country_code:payload.country_code});
          // Simulate successful persistence with a lost response.
          throw new Error('Response lost');
        }
        return {...settings};
      };
      window.mount=()=>ShopTimezone.mount(document.querySelector('#setup'),{api,current:()=>true,saved:async()=>{window.saved++;await mount();}});
      return mount();
    },zones);
    assert.equal(await page.locator('[data-timezone=choice]').inputValue(),'','No browser timezone assignment');
    assert.equal(await page.evaluate(()=>writes),0,'Reading settings never writes');
    await page.selectOption('[data-timezone=country]','BJ');
    assert.equal(await page.locator('[data-timezone=choice]').inputValue(),zones[0]);
    await page.check('[data-timezone=confirmation]');
    await page.selectOption('[data-timezone=country]','SN');
    assert.equal(await page.locator('[data-timezone=confirmation]').isChecked(),false);
    assert.equal(await page.locator('[data-timezone=choice]').inputValue(),zones[1]);
    await page.selectOption('[data-timezone=country]','FR');
    await page.selectOption('[data-timezone=choice]','America/Guadeloupe');
    await page.check('[data-timezone=confirmation]');
    await page.getByRole('button',{name:'Confirmer et enregistrer le fuseau'}).click();
    await page.getByText('FR · America/Guadeloupe · Configuration enregistrée.').waitFor();
    assert.equal(await page.evaluate(()=>saved),1);
    assert.equal(await page.evaluate(()=>writes),1);
    await page.evaluate(()=>mount());
    assert.equal(await page.locator('[data-timezone=confirmation]').count(),0,'No confirmation prompt after persistence/reload');
    await page.getByRole('button',{name:'Modifier le pays ou le fuseau'}).click();
    assert.equal(await page.locator('[data-timezone=choice]').inputValue(),'America/Guadeloupe');
    assert.equal(await page.locator('[data-timezone=confirmation]').isChecked(),false);
    results.push('existing shop: no implicit assignment, defaults change with country, IANA override, response recovery, one-time confirmation, explicit edit');
    await page.evaluate(async()=>{settings.role='CASHIER';settings.business_timezone=null;await mount();});
    await page.getByText(/Contactez le responsable/).waitFor();
    assert.equal(await page.locator('form').count(),0);
    results.push('cashier: no configuration write');
    await page.evaluate(async()=>{settings.role='MANAGER';await mount();});
    assert.equal(await page.locator('form').count(),1);
    results.push('manager: existing configuration permission preserved');
    console.log(JSON.stringify({passed:results.length,results},null,2));
    await page.close();
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
