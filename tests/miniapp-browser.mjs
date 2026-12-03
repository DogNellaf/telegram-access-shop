import assert from 'node:assert/strict';
import {createHmac} from 'node:crypto';
import {mkdirSync} from 'node:fs';
import {chromium,firefox,webkit} from 'playwright';
import {AxeBuilder} from '@axe-core/playwright';

const base=(process.env.BASE_URL||'http://127.0.0.1:8097/').replace(/\/?$/,'/');
const token='123:miniapp-test-token';
const output=process.env.REVIEW_OUTPUT_DIR;
if(output)mkdirSync(output,{recursive:true});
const browser=await ({chromium,firefox,webkit})[process.env.BROWSER||'chromium'].launch();
const errors=[],checks=[];
function identity(id){
 const values={auth_date:String(Math.floor(Date.now()/1000)),query_id:'browser-qa',user:JSON.stringify({id,first_name:'Проверка'})};
 const secret=createHmac('sha256','WebAppData').update(token).digest();
 values.hash=createHmac('sha256',secret).update(Object.keys(values).sort().map(key=>key+'='+values[key]).join('\n')).digest('hex');
 return new URLSearchParams(values).toString();
}
async function contextFor(raw){
 const context=await browser.newContext({viewport:{width:375,height:812}});
 await context.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({contentType:'application/javascript',body:`window.Telegram={WebApp:{initData:${JSON.stringify(raw)},initDataUnsafe:{user:{id:1}},ready(){},expand(){},setHeaderColor(){},setBackgroundColor(){},isVersionAtLeast(){return false},BackButton:{show(){},hide(){},onClick(){}}}};`}));
 return context;
}
try{
 const check=async(name,fn)=>{await fn();checks.push(name);console.log('PASS',name)};
 const unauth=await contextFor('');
 const entry=await unauth.newPage();
 await check('outside Telegram stays locked without exposing orders',async()=>{
  await entry.goto(base+'miniapp/');
  await entry.waitForFunction(()=>document.querySelector('#entry-text').textContent.includes('Откройте Mini App'));
  assert.equal(await entry.locator('#app').isVisible(),false);
  assert.equal(await entry.locator('#products article').count(),0);
 });
 const context=await contextFor(identity(9000000000000+Date.now()%100000000));
 const page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));
 await page.goto(base+'miniapp/',{waitUntil:'networkidle'});
 const ready=()=>page.waitForFunction(()=>document.querySelectorAll('#products [data-buy]').length===10&&!document.querySelector('#products [data-buy]').disabled);
 const shot=async label=>{if(output)await page.screenshot({path:`${output}/miniapp-${label}.png`,fullPage:true})};
 const axe=async()=>{const result=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();assert.deepEqual(result.violations.map(v=>v.id),[])};
 await check('signed Telegram identity loads branded mobile catalog',async()=>{
  await ready();
  assert.equal(await page.locator('#mode-label').innerText(),'Демо · без списаний');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  await axe();await shot('catalog-mobile');
 });
 await check('categories and search filter the real catalog',async()=>{
  assert.equal(await page.locator('[data-category]').count(),6);
  await page.locator('[data-category="documents"]').click();
  assert.equal(await page.locator('#products [data-buy]').count(),2);
  assert.equal(await page.locator('[data-category="documents"]').getAttribute('aria-pressed'),'true');
  await page.locator('#catalog-search').fill('ПРЕДЛОЖЕНИЕ');
  assert.equal(await page.locator('#products [data-buy]').count(),1);
  assert.equal(await page.locator('#products [data-buy]').getAttribute('data-buy'),'proposal');
  await page.locator('#catalog-search').fill('несуществующий материал');
  assert.equal(await page.locator('#products [data-buy]').count(),0);
  await page.locator('[data-clear-filters]').click();await ready();
  await axe();
 });
 await check('demo checkout creates access shared across reloads',async()=>{
  await page.locator('[data-category="library"]').click();
  assert.equal(await page.locator('#products [data-buy]').count(),1);
  await page.locator('[data-buy="library"]').click();
  await page.locator('#checkout').waitFor({state:'visible'});
  assert.equal(await page.locator('#checkout-notice').isVisible(),false);
  await axe();await shot('checkout-mobile');
  await page.locator('#confirm').click();
  await page.locator('#checkout').waitFor({state:'hidden'});
  await page.locator('[data-deliver]').waitFor();
  assert.match(await page.locator('#notice').innerText(),/Покупка завершена/);
  await page.reload({waitUntil:'networkidle'});await ready();
  await page.locator('.mini-nav [data-tab="purchases"]').click();
  assert.equal(await page.locator('[data-deliver]').count(),1);
  await axe();await shot('purchases-mobile');
 });
 await check('cancelled purchase grants no extra download',async()=>{
  await page.locator('.mini-nav [data-tab="store"]').click();
  await page.locator('[data-buy="brief"]').click();
  await page.locator('#checkout').waitFor({state:'visible'});
  await page.locator('#cancel').click();
  await page.locator('#checkout').waitFor({state:'hidden'});
  assert.equal(await page.locator('[data-deliver]').count(),1);
  assert.match(await page.locator('#orders').innerText(),/Отменён/);
 });
 await check('delivery error preserves access and provides a useful retry',async()=>{
  await page.route('**/miniapp/api/orders/*/deliver',route=>route.fulfill({status:502,contentType:'application/json',body:JSON.stringify({error:'Telegram временно недоступен. Повторите действие.'})}));
  await page.locator('[data-deliver]').click();
  await page.waitForFunction(()=>document.querySelector('#notice').classList.contains('error'));
  assert.equal(await page.locator('[data-deliver]').count(),1);
  assert.match(await page.locator('#notice').innerText(),/Повторите действие/);
 });
 await check('second Telegram user has isolated purchases',async()=>{
  const second=await contextFor(identity(9000000000001+Date.now()%100000000));
  const other=await second.newPage();await other.goto(base+'miniapp/');
  await other.waitForFunction(()=>document.querySelectorAll('#products [data-buy]').length===10);
  await other.locator('.mini-nav [data-tab="purchases"]').click();
  assert.equal(await other.locator('[data-deliver]').count(),0);
  assert.match(await other.locator('#orders').innerText(),/Пока нет покупок/i);
  await second.close();
 });
 await check('narrow and desktop layouts stay usable',async()=>{
  await page.locator('.mini-nav [data-tab="store"]').click();
  for(const width of [320,680,1100]){
   await page.setViewportSize({width,height:820});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  }
  await axe();await shot('catalog-desktop');
 });
 await check('tampered init data cannot load the store',async()=>{
  const bad=await contextFor(identity(101).replace('101','102'));
  const locked=await bad.newPage();await locked.goto(base+'miniapp/');
  await locked.waitForFunction(()=>document.querySelector('#retry').hidden===false);
  assert.equal(await locked.locator('#app').isVisible(),false);
  await bad.close();
 });
 await check('course purchase unlocks authenticated video inside Telegram Mini App',async()=>{
  await page.locator('.mini-nav [data-tab="store"]').click();
  await page.locator('[data-category="courses"]').click();
  assert.equal(await page.locator('.course-product').count(),3);
  await page.locator('[data-buy="video-course"]').click();await page.locator('#confirm').click();
  await page.locator('[data-watch]').click();await page.locator('#course-viewer').waitFor({state:'visible'});
  await page.waitForFunction(()=>document.querySelector('#course-player').currentTime>.1&&document.querySelector('#course-player').duration>31);
  assert.equal(await page.locator('#course-player track[kind="captions"]').count(),1);
  assert.match(await page.locator('#course-feedback').innerText(),/Ролик из трёх кадров/);
  await axe();await shot('course-lesson-mobile');await page.locator('#close-course').click();
  const id=await page.locator('[data-watch]').getAttribute('data-watch');
  await page.goto(base+'miniapp/?order='+id,{waitUntil:'networkidle'});
  await page.locator('#course-viewer').waitFor({state:'visible'});
  await page.waitForFunction(()=>document.querySelector('#course-player').currentTime>.1);
 });
 assert.deepEqual(errors,[]);
 console.log(JSON.stringify({checks:checks.length,browser:process.env.BROWSER||'chromium',status:'passed'}));
 await context.close();await unauth.close();
}finally{await browser.close()}
