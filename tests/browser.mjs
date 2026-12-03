import assert from 'node:assert/strict';
import {mkdirSync} from 'node:fs';
import {chromium,firefox,webkit} from 'playwright';
import {AxeBuilder} from '@axe-core/playwright';
const base=(process.env.BASE_URL||'http://127.0.0.1:8097/').replace(/\/?$/,'/');
const output=process.env.REVIEW_OUTPUT_DIR;
if(output)mkdirSync(output,{recursive:true});
const browser=await ({chromium,firefox,webkit})[process.env.BROWSER||'chromium'].launch();
const errors=[],checks=[];
try{
 for(let attempt=0;attempt<50;attempt++){
  if(await fetch(base+'health').then(r=>r.ok).catch(()=>false))break;
  await new Promise(resolve=>setTimeout(resolve,200));
 }
 const context=await browser.newContext({viewport:{width:1440,height:1000},acceptDownloads:true});
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 await page.goto(base+'?advanced=1',{waitUntil:'networkidle'});
 const ready=()=>page.waitForFunction(()=>document.querySelectorAll('#products [data-buy]').length===10&&!document.querySelector('#products [data-buy]').disabled);
 await ready();
 const check=async(name,fn)=>{await fn();checks.push(name);console.log('PASS',name)};
 const nav=tab=>page.locator(`[data-tab="${tab}"]`).click();
 const reset=async()=>{await page.locator('#reset').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('Новая демосессия'));await ready()};
 const buy=async sku=>{await nav('store');await page.locator(`#products [data-buy="${sku}"]`).click();await page.locator('#checkout').waitFor({state:'visible'})};
 const pay=async action=>{await page.locator(`[data-payment="${action}"]`).click();await page.locator('#checkout').waitFor({state:'hidden'})};
 const snapshot=()=>page.evaluate(async base=>(await (await fetch(base+'api/state')).json()).state,base);
 const shot=async label=>{if(output)await page.screenshot({path:`${output}/${label}.png`})};
 await check('catalog and honest payment simulation',async()=>{
  assert.equal(await page.locator('.product-card').count(),10);
  assert.match(await page.locator('.demo-banner').innerText(),/Тестовая оплата Stars/);
  assert.equal((await snapshot()).stats.orders,0);await shot('desktop-store');
 });
 await check('purchase delivers a real protected ZIP',async()=>{
  await buy('brief');await shot('checkout');await pay('success');
  assert.match(await page.locator('#status').innerText(),/Оплата подтверждена/);
  const [download]=await Promise.all([page.waitForEvent('download'),page.locator('[data-download]').click()]);
  assert.equal(download.suggestedFilename(),'brief-templates.zip');assert.equal(await download.failure(),null);
  const chunks=[];for await(const chunk of await download.createReadStream())chunks.push(chunk);
  assert.equal(Buffer.concat(chunks).subarray(0,2).toString(),'PK');
  const state=await snapshot();assert.equal(state.stats.grants,1);assert.equal(state.stats.paid,1);await shot('delivered');
 });
 await check('seller shares the order and duplicate event does not extend access',async()=>{
  await nav('seller');assert.equal(await page.locator('#orders-table tbody tr').count(),1);
  await page.locator('[data-repeat]').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('Повтор принят'));
  const state=await snapshot();assert.equal(state.stats.grants,1);assert.equal(state.stats.stars,49);await shot('seller');
 });
 await check('failed and cancelled payments issue no materials',async()=>{
  for(const action of ['failed','cancelled']){await buy('project');await pay(action)}
  const state=await snapshot();assert.equal(state.stats.orders,3);assert.equal(state.stats.grants,1);
  assert.equal(state.orders.filter(o=>o.access).length,1);
 });
 await check('expired invoice rejects payment and offers a new invoice',async()=>{
  await buy('project');await page.locator('#checkout [data-advance="16m"]').click();
  await page.locator('#checkout').waitFor({state:'hidden'});
  assert.equal((await snapshot()).orders[0].status,'expired');
  assert.match(await page.locator('#purchases').innerText(),/Счёт истёк/);
 });
 await check('subscription renewal and expiry are checked by the server',async()=>{
  await reset();await buy('library');await pay('success');
  const first=(await snapshot()).orders[0];
  await buy('library');await pay('success');
  const second=(await snapshot()).orders[0];
  assert.equal(new Date(second.access_until)-new Date(first.access_until),30*86400000);
  await reset();await buy('library');await pay('success');
  const order=(await snapshot()).orders[0];await page.locator('[data-advance="31d"]').click();
  await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('Время демосессии'));
  assert.equal(await page.locator('[data-download]').count(),0);
  const response=await context.request.get(base+`api/orders/${order.id}/download`);assert.equal(response.status(),403);
  await shot('access-expired');
 });
 await check('browser sessions are isolated',async()=>{
  const other=await browser.newContext();
  const order=(await snapshot()).orders[0];
  const response=await other.request.get(base+`api/orders/${order.id}/download`);
  assert.equal(response.status(),404);await other.close();
 });
 await check('reset invalidates in-flight creates and stale generations',async()=>{
  await reset();const old=(await snapshot()).generation;
  await page.route('**/api/orders',async route=>{await new Promise(r=>setTimeout(r,500));await route.continue()});
  await page.locator('#products [data-buy="brief"]').click();await page.locator('#reset').click();
  await page.waitForTimeout(1000);await page.unroute('**/api/orders');
  assert.equal((await snapshot()).stats.orders,0);assert.ok((await snapshot()).generation>old);
  assert.equal(await page.locator('#checkout').isVisible(),false);
 });
 await check('responsive layouts and all navigation panels',async()=>{
  await reset();
  for(const [width,height]of[[1440,900],[390,844],[320,700],[844,390]]){
   await page.setViewportSize({width,height});
   for(const tab of['store','purchases','seller','bot']){
    await nav(tab);
    const geometry=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,bottom:document.querySelector('#main-content').getBoundingClientRect().bottom,status:document.querySelector('#status').getBoundingClientRect().top}));
    assert.equal(geometry.width,geometry.scroll);assert.ok(geometry.bottom<=geometry.status+1);assert.ok(await page.locator('#reset').isVisible());
   }
   await nav('store');await shot(`store-${width}x${height}`);
   await buy('brief');await pay('success');await shot(`purchased-${width}x${height}`);await reset();
  }
 });
 await check('WCAG A/AA on store, checkout, purchases and seller',async()=>{
  await page.setViewportSize({width:1440,height:1000});await nav('store');
  for(const tab of['store','purchases','seller','bot']){
   await nav(tab);const result=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21aa']).analyze();
   assert.deepEqual(result.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})),[],tab);
  }
  await buy('brief');
  const result=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21aa']).analyze();
  assert.deepEqual(result.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})),[],'checkout');
 });
 await check('embedded layout exposes the first purchase on the initial screen',async()=>{
  await page.goto(base+'?embedded=1&advanced=1',{waitUntil:'networkidle'});await ready();
  for(const [width,height]of[[1180,626],[368,620],[298,620]]){
   await page.setViewportSize({width,height});
   const geometry=await page.locator('#products [data-buy]').first().evaluate(button=>({button:button.getBoundingClientRect().bottom,main:document.querySelector('#main-content').getBoundingClientRect().bottom}));
   assert.ok(geometry.button<=geometry.main+1,JSON.stringify({width,height,...geometry}));
  }
 });
 assert.deepEqual(errors,[]);console.log(`${checks.length} browser checks passed; no JavaScript errors`);
}finally{await browser.close()}
