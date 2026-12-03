(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const base = document.querySelector('meta[name="app-base"]').content;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  let state, selected = 'brief', order, busy = false, epoch = 0;
  const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function resize() {
    if (parent !== window) parent.postMessage({type:'access-shop:height',height:document.querySelector('main').getBoundingClientRect().height},location.origin);
  }
  function show(step, focus = false) {
    ['choose','checkout','done'].forEach(key => {
      $(key).hidden = key !== step;
      const item = document.querySelector('[data-step="'+key+'"]');
      if (key === step) item.setAttribute('aria-current','step'); else item.removeAttribute('aria-current');
    });
    if (focus) $(step+'-title').focus({preventScroll:true});
    resize();
  }
  function setBusy(value) {
    busy = value;
    document.querySelectorAll('button,select').forEach(button => button.disabled = value);
  }
  function error(message) {
    $('feedback').textContent = message;
    $('feedback').classList.add('error');
    $('retry').hidden = !!state;
  }
  async function request(path, data) {
    const mine = epoch;
    setBusy(true); $('feedback').textContent = ''; $('feedback').classList.remove('error');
    try {
      const response = await fetch(base+'api/'+path,{method:data?'POST':'GET',headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:data?JSON.stringify({...data,generation:state?.generation}):undefined,cache:'no-store',signal:AbortSignal.timeout(20000)});
      const result = await response.json();
      if (mine !== epoch) return null;
      if (result.state) state = result.state;
      if (!response.ok) throw Error(result.error||'Не удалось выполнить действие. Попробуйте ещё раз.');
      return result;
    } catch (reason) {
      if (mine === epoch) error(reason.name==='TimeoutError'?'Магазин долго отвечает. Попробуйте ещё раз.':['TypeError','SyntaxError'].includes(reason.name)?'Не удалось подключиться к магазину. Попробуйте ещё раз.':reason.message||'Нет связи с магазином. Попробуйте ещё раз.');
      return null;
    } finally {if (mine === epoch) {setBusy(false);resize();}}
  }
  function product() {
    const item = state.products.find(p=>p.sku===selected)||state.products[0];
    if (!item) {error('Сейчас в магазине нет товаров. Попробуйте позже.');return;}
    selected = item.sku;
    $('choose-title').textContent = item.title;
    $('description').textContent = item.description.split(' ZIP:')[0];
    $('price').textContent = 'Бесплатно в демо';
    $('example-price').textContent = 'Пример цены: '+item.price+' Stars — это валюта Telegram.';
    $('access').textContent = item.days?'Доступ на '+item.days+' дней':'Файлы останутся у вас';
    $('product').innerHTML = state.products.map(p=>'<option value="'+esc(p.sku)+'">'+esc(p.title)+'</option>').join('');
    $('product').value = selected;
    show('choose');
  }
  function checkout(focus) {
    $('order-title').textContent = order.title;
    $('order-price').textContent = 'Без списания денег';
    show('checkout',focus);
  }
  function done(focus) {
    $('delivery-title').textContent = order.title;
    $('download').href = base+'api/orders/'+order.id+'/download';
    $('seller-order').innerHTML = [['Заказ',order.number],['Товар',order.title],['Статус','Оплачен'],['Сумма',order.amount+' демо-Stars']].map(([key,value])=>'<dt>'+esc(key)+'</dt><dd>'+esc(value)+'</dd>').join('');
    show('done',focus);
  }
  async function load() {
    const result = await request('state');
    if (!result) return;
    $('retry').hidden = true;
    product();
    order = state.orders.find(o=>o.status==='pending'||o.access);
    if (order?.status==='pending') checkout(false); else if (order?.access) done(false);
  }
  $('buy').addEventListener('click',async()=>{
    if (busy) return;
    const result = await request('orders',{sku:selected});
    if (result) {order=state.orders.find(o=>o.id===result.order_id);checkout(true);}
  });
  $('confirm').addEventListener('click',async()=>{
    if (busy||!order) return;
    const id = order.id;
    const result = await request('orders/'+id+'/action',{action:'success'});
    if (result) {order=state.orders.find(o=>o.id===id);if (order?.access) done(true);}
  });
  $('cancel').addEventListener('click',async()=>{
    if (busy||!order) return;
    const result = await request('orders/'+order.id+'/action',{action:'cancelled'});
    if (result) {order=null;product();$('feedback').textContent='Покупка отменена. Можно выбрать товар ещё раз.';}
  });
  $('product').addEventListener('change',()=>{selected=$('product').value;product();});
  $('retry').addEventListener('click',load);
  $('download').addEventListener('click',()=>{$('download-note').textContent='Архив скачивается. Его также можно скачать повторно.';resize();});
  window.addEventListener('message',async event=>{
    if (event.origin!==location.origin||event.source!==parent||event.data?.type!=='access-shop:reset') return;
    epoch++;const result=await request('reset',{});
    if (result) {order=null;selected='brief';$('seller').open=false;product();}
  });
  new ResizeObserver(resize).observe(document.querySelector('main'));
  load();
})();
