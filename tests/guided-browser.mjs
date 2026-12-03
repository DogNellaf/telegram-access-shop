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
  await page.getByRole('button',{name:'Купить в демо',exact:true}).waitFor();
  assert.match(await page.locator('.safe').innerText(),/Деньги и Stars не списываются/);
  assert.equal(await page.locator('#seller').isVisible(),false);
  assert.equal((await state()).stats.orders,0);await shot('product');
 });
 await check('double click creates one order and reload resumes checkout',async()=>{
  await page.locator('#buy').evaluate(button=>{button.click();button.click()});
  await page.getByRole('heading',{name:'Подтвердите покупку'}).waitFor();
  assert.equal((await state()).stats.orders,1);
  await page.reload({waitUntil:'networkidle'});
  await page.getByRole('button',{name:'Подтвердить демо-покупку'}).waitFor();await shot('confirm');
 });
 await check('confirmation produces a real download and the same seller order',async()=>{
  await page.getByRole('button',{name:'Подтвердить демо-покупку'}).click();
  await page.getByRole('heading',{name:'Ваши файлы готовы'}).waitFor();
  const [file]=await Promise.all([page.waitForEvent('download'),page.getByRole('link',{name:'Скачать материалы'}).click()]);
  assert.equal(file.suggestedFilename(),'brief-templates.zip');assert.equal(await file.failure(),null);
  await page.getByText('Что увидел продавец',{exact:true}).click();
  const snapshot=await state();
  assert.equal(snapshot.stats.paid,1);assert.equal(snapshot.stats.grants,1);
  assert.ok((await page.locator('#seller-order').innerText()).includes(snapshot.orders[0].number));
  await shot('files');await page.reload({waitUntil:'networkidle'});
  await page.getByRole('heading',{name:'Ваши файлы готовы'}).waitFor();
 });
 await check('reset and cancellation never grant access',async()=>{
  await page.evaluate(()=>window.dispatchEvent(new MessageEvent('message',{source:parent,origin:location.origin,data:{type:'access-shop:reset'}})));
  await page.locator('#buy').waitFor({state:'visible'});await page.locator('#buy').click();
  await page.getByRole('button',{name:'Вернуться к товару'}).click();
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
   if(step==='done')await page.locator('#confirm').click();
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
 assert.deepEqual(errors,[]);console.log(checks.length+' guided buyer checks passed');
} finally {await browser.close()}
