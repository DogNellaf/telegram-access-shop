(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const base = document.querySelector('meta[name="app-base"]').content;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  let state, selected = 'photo-course', order, busy = false, epoch = 0;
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
    const item = state.products.find(p=>p.sku==='photo-course');
    if (!item?.course) {error('Курс сейчас недоступен. Попробуйте позже.');return;}
    selected = item.sku;
    $('choose-title').textContent = item.title;
    $('course-price').innerHTML = esc(item.price)+' <span>Stars</span>';
    $('description').textContent = 'Простые приёмы света, фона и кадра для съёмки товара без фотостудии.';
    $('course-cover').src = item.course.cover;
    $('preview').replaceChildren();
    $('preview').src = item.course.preview;
    const track=document.createElement('track');track.kind='captions';track.srclang='ru';track.label='Русский';track.src=item.course.preview_captions;$('preview').appendChild(track);
    $('preview').poster = item.course.cover;
    $('curriculum').innerHTML = item.course.lessons.map(lesson=>'<li><b>'+esc(lesson.title)+'</b><span>'+esc(lesson.summary)+' · '+lesson.seconds+' сек.</span></li>').join('');
    show('choose');
  }
  function checkout(focus) {
    $('preview').pause();
    $('order-title').textContent = order.title;
    $('checkout-total').textContent = order.amount+' Stars';
    show('checkout',focus);
  }
  function stopVideo() {
    $('player').pause();$('player').removeAttribute('src');$('player').replaceChildren();$('player').load();
    $('player-panel').hidden = true;
    $('access-cover').hidden = false;
  }
  function done(focus) {
    $('delivery-title').textContent = order.title;
    $('seller-order').innerHTML = [['Заказ',order.number],['Курс',order.title],['Статус','Доступ открыт'],['Сумма',order.amount+' Stars']].map(([key,value])=>'<dt>'+esc(key)+'</dt><dd>'+esc(value)+'</dd>').join('');
    $('lesson-buttons').innerHTML = order.course.lessons.map((lesson,index)=>'<button type="button" class="lesson-button" data-lesson="'+(index+1)+'">'+(index+1)+'. '+esc(lesson.title)+'</button>').join('');
    $('watch').hidden = false;stopVideo();show('done',focus);
  }
  function watch(index) {
    if (!order?.access) return;
    const item = order.course.lessons[index-1];if (!item) return;
    $('feedback').textContent='';$('feedback').classList.remove('error');
    $('lesson-title').textContent = item.title;
    $('player').pause();$('player').replaceChildren();
    $('player').src = base+'api/orders/'+order.id+'/lessons/'+index;
    const captions=document.createElement('track');captions.kind='captions';captions.srclang='ru';captions.label='Русский';captions.src=base+'api/orders/'+order.id+'/lessons/'+index+'/captions';$('player').appendChild(captions);
    $('player-panel').hidden = false;$('watch').hidden = true;$('access-cover').hidden = true;
    $('player').play().catch(()=>{});
    document.querySelectorAll('[data-lesson]').forEach(button=>button.setAttribute('aria-pressed',String(Number(button.dataset.lesson)===index)));
    resize();
  }
  async function load() {
    const result = await request('state');
    if (!result) return;
    $('retry').hidden = true;
    order = state.orders.find(o=>o.sku==='photo-course'&&(o.status==='pending'||o.access));
    if (order?.status==='pending') checkout(false); else if (order?.access) done(false); else product();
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
    if (result) {order=null;product();$('feedback').textContent='Покупка отменена. Доступ к урокам не открывался.';}
  });
  $('player').addEventListener('error',()=>{if(!$('player-panel').hidden&&$('player').currentSrc)error('Урок не загрузился. Нажмите на его название ниже, чтобы повторить.');});
  $('watch').addEventListener('click',()=>watch(1));
  $('lesson-buttons').addEventListener('click',event=>{const button=event.target.closest('[data-lesson]');if(button)watch(Number(button.dataset.lesson));});
  $('retry').addEventListener('click',load);
  window.addEventListener('message',async event=>{
    if (event.origin!==location.origin||event.source!==parent||event.data?.type!=='access-shop:reset') return;
    epoch++;stopVideo();$('preview').pause();const result=await request('reset',{});
    if (result) {order=null;selected='photo-course';$('seller').open=false;product();}
  });
  new ResizeObserver(resize).observe(document.querySelector('main'));
  load();
})();
