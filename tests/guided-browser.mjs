import assert from 'node:assert/strict';
import {chromium,webkit} from 'playwright';
import {AxeBuilder} from '@axe-core/playwright';
import {mkdirSync} from 'node:fs';
const base=(process.env.BASE_URL||'http://127.0.0.1:8097/').replace(/\/?$/,'/');
const out=process.env.REVIEW_OUTPUT_DIR;if(out)mkdirSync(out,{recursive:true});
const browser=await ({chromium,webkit})[process.env.BROWSER||'chromium'].launch();
const errors=[];const checks=[];
try {
 const context=await browser.newContext({viewport:{width:390,height:844},acceptDownloads:true});
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 const check=async(name,fn)=>{await fn();checks.push(name);console.log('PASS',name)};
 const state=()=>page.evaluate(async base=>(await(await fetch(base+'api/state')).json()).state,base);
 const shot=async label=>{if(out)await page.screenshot({path:out+'/'+label+'.png',fullPage:true})};
 await page.goto(base+'?guided=1&embedded=1',{waitUntil:'networkidle'});
 await check('one obvious purchase action with no registration or real payment',async()=>{
  await page.getByRole('button',{name:'Купить курс',exact:true}).waitFor();
  assert.equal(await page.locator('.demo-badge').count(),1);
  assert.match(await page.locator('.demo-badge').innerText(),/Демо · без списаний/);
  assert.equal(await page.locator('#seller').isVisible(),false);
  assert.equal((await state()).stats.orders,0);assert.equal(await page.locator('#curriculum li').count(),3);await shot('course');
 });
 await check('double click creates one order and reload resumes checkout',async()=>{
  await page.locator('#buy').evaluate(button=>{button.click();button.click()});
  await page.getByRole('heading',{name:'Ваш заказ'}).waitFor();
  assert.equal((await state()).stats.orders,1);
  await page.reload({waitUntil:'networkidle'});
  await page.getByRole('button',{name:'Подтвердить покупку'}).waitFor();await shot('confirm');
 });
 await check('paid course opens real video with captions and matching seller order',async()=>{
  const pending=(await state()).orders[0];
  assert.equal((await page.request.get(base+'api/orders/'+pending.id+'/lessons/1')).status(),403);
  await page.getByRole('button',{name:'Подтвердить покупку'}).click();
  await page.getByRole('heading',{name:'Доступ к курсу открыт'}).waitFor();
  await page.getByRole('button',{name:'Смотреть первый урок'}).click();
  await page.waitForFunction(()=>document.querySelector('#player').currentTime>.1&&document.querySelector('#player').duration>31);
  assert.equal(await page.locator('#player track[kind="captions"]').count(),1);
  await page.getByText('Что увидел продавец',{exact:true}).click();
  const snapshot=await state();
  assert.equal(snapshot.stats.paid,1);assert.equal(snapshot.stats.grants,1);
  assert.ok((await page.locator('#seller-order').innerText()).includes(snapshot.orders[0].number));
  await shot('lesson');await page.reload({waitUntil:'networkidle'});
  await page.getByRole('heading',{name:'Доступ к курсу открыт'}).waitFor();
  await page.locator('[data-lesson="2"]').click();
  await page.waitForFunction(()=>document.querySelector('#player').currentTime>.1);
  assert.match(await page.locator('#lesson-title').innerText(),/Чистый фон/);
 });
 await check('reset and cancellation never grant access',async()=>{
  await page.evaluate(()=>window.dispatchEvent(new MessageEvent('message',{source:parent,origin:location.origin,data:{type:'access-shop:reset'}})));
  await page.locator('#buy').waitFor({state:'visible'});await page.locator('#buy').click();
  await page.getByRole('button',{name:'Вернуться к курсу'}).click();
  await page.locator('#buy').waitFor({state:'visible'});
  assert.equal((await state()).stats.paid,0);assert.equal((await state()).stats.grants,0);
 });
 await check('product, checkout and files remain readable with WCAG A/AA',async()=>{
  for(const [width,height]of [[320,700],[390,844],[1100,800]]){
   await page.setViewportSize({width,height});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
  }
  for(const step of ['choose','checkout','done']){
   if(step==='checkout')await page.locator('#buy').click();
   if(step==='done'){await page.locator('#confirm').click();await page.locator('#watch').click();}
   await page.locator('#'+step).waitFor({state:'visible'});
   const report=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21aa']).analyze();
   assert.deepEqual(report.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)})),[]);
  }
 });
 await check('failed initial load offers a working retry',async()=>{
  await page.route('**/api/state',route=>route.abort());
  await page.reload({waitUntil:'networkidle'});await page.locator('#retry').waitFor({state:'visible'});
  await page.unroute('**/api/state');await page.locator('#retry').click();
  await page.locator('#done').waitFor({state:'visible'});
 });
 await check('both additional courses have distinct checkout, playback and retained access',async()=>{
  for(const [sku,title,lesson,price] of [
   ['video-course','Видео товара на телефон','Ролик из трёх кадров',79],
   ['listing-course','Карточка товара с нуля','Карточка, которая отвечает на вопросы',69],
  ]){
   await page.locator(`[data-course="${sku}"]`).click();
   assert.equal(await page.locator('#choose-title').innerText(),title);
   await page.locator('#buy').click();await page.locator('#checkout').waitFor({state:'visible'});
   assert.equal(await page.locator('#order-title').innerText(),title);
   assert.equal(await page.locator('#checkout-total').innerText(),price+' Stars');
   const pending=(await state()).orders.find(order=>order.sku===sku);
   assert.equal((await page.request.get(base+'api/orders/'+pending.id+'/lessons/1')).status(),403);
   await page.reload({waitUntil:'networkidle'});
   await page.locator('#confirm').click();
   await page.getByRole('button',{name:'Смотреть урок',exact:true}).click();
   await page.waitForFunction(()=>document.querySelector('#player').currentTime>.1);
   assert.equal(await page.locator('#lesson-title').innerText(),lesson);
   assert.equal((await page.request.get(base+'api/orders/'+pending.id+'/lessons/2')).status(),404);
  }
  assert.equal((await state()).stats.grants,3);
  await page.locator('[data-course="photo-course"]').click();
  await page.locator('#watch').waitFor({state:'visible'});
  assert.equal(await page.locator('#delivery-title').innerText(),'Фото товара на телефон');
 });
 assert.deepEqual(errors,[]);console.log(checks.length+' guided buyer checks passed');
} finally {await browser.close()}
