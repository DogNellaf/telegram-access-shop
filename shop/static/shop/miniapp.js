(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const tg = window.Telegram?.WebApp;
  const base = document.querySelector('meta[name="app-base"]').content;
  const initData = tg?.initData || '';
  const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let state, selected, tab = 'store', busy = false, toastTimer;
  function notice(message, error = false) {
    clearTimeout(toastTimer);
    $('notice').textContent = message;
    $('notice').classList.toggle('error', error);
    $('notice').hidden = false;
    if ($('checkout').open && error) $('checkout-feedback').textContent = message;
    toastTimer = setTimeout(() => { $('notice').hidden = true; }, error ? 10000 : 6000);
  }
  function setBusy(value) {
    busy = value;
    document.querySelectorAll('[data-buy],[data-checkout],[data-deliver],#confirm,#cancel,#refresh,#retry').forEach(button => { button.disabled = value; });
  }
  function backButton() {
    if ($('checkout').open || tab !== 'store') tg?.BackButton?.show(); else tg?.BackButton?.hide();
  }
  function navigate(next) {
    if (!['store','purchases'].includes(next)) return;
    tab = next;
    $('store').hidden = next !== 'store'; $('purchases').hidden = next !== 'purchases';
    document.querySelectorAll('[data-tab]').forEach(button => {
      if (button.dataset.tab === next) button.setAttribute('aria-current','page'); else button.removeAttribute('aria-current');
    });
    backButton(); window.scrollTo(0,0);
  }
  function render() {
    $('demo-notice').hidden = !state.demo;
    $('mode-label').textContent = state.demo ? 'ДЕМО-МАГАЗИН' : 'МАГАЗИН';
    $('purchase-count').textContent = state.stats.paid;
    $('products').innerHTML = state.products.map(p => `<article class="product ${p.days?'featured':''}"><div class="product-top"><span class="file-mark">${p.days?'30 ДНЕЙ':'ZIP'}</span><span>${p.days?'Вся библиотека':'Без ограничения срока'}</span></div><h2>${esc(p.title)}</h2><p>${esc(p.description)}</p><div class="product-bottom"><span class="price">${p.price}<small>${state.demo?'демо-Stars':'Stars'}</small></span><button type="button" class="button primary" data-buy="${esc(p.sku)}">Выбрать</button></div></article>`).join('');
    const date = value => new Date(value).toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
    $('orders').innerHTML = state.orders.length ? state.orders.map(o => `<article class="purchase"><div class="purchase-top"><span>№ ${esc(o.number)}</span><span class="order-status">${esc(o.status_label)}</span></div><h2>${esc(o.title)}</h2><p>${o.amount} ${state.demo?'демо-Stars':'Stars'}</p><p>${o.access?(o.access_until?'Доступ до '+date(o.access_until):'Доступ без ограничения срока'):o.status==='paid'?'Срок доступа закончился':'Материалы ещё не доступны'}</p>${o.access?`<button class="button primary" type="button" data-deliver="${o.id}">Получить ZIP в чат</button>`:o.status==='pending'?`<button class="button primary" type="button" data-checkout="${o.id}">Продолжить покупку</button>`:`<button class="button" type="button" data-buy="${esc(o.sku)}">${o.status==='paid'?'Продлить доступ':'Выбрать снова'}</button>`}</article>`).join('') : '<div class="empty"><h2>Пока нет покупок</h2><p>Выберите набор в магазине. После покупки материалы будут доступны здесь и в чат-боте.</p><button type="button" class="button primary" data-tab="store">Открыть магазин</button></div>';
    $('entry').hidden = true; $('app').hidden = false; setBusy(busy);
  }
  async function request(path, data) {
    setBusy(true);
    try {
      const response = await fetch(base+'api/'+path,{
        method:data===undefined?'GET':'POST', cache:'no-store', credentials:'omit',
        headers:{'Content-Type':'application/json','X-Telegram-Init-Data':initData},
        body:data===undefined?undefined:JSON.stringify(data), signal:AbortSignal.timeout(20000),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Не удалось выполнить действие.');
      if (result.state) { state = result.state; render(); }
      if (result.message) notice(result.message);
      return result;
    } catch (error) {
      notice(error.name==='TimeoutError'?'Сервер долго отвечает. Повторите действие.':error.message || 'Проверьте подключение и повторите действие.',true);
      return null;
    } finally { setBusy(false); }
  }
  function openCheckout(id) {
    const order = state.orders.find(o=>o.id===id);
    if (!order) return;
    selected = id;
    $('checkout-title').textContent = order.title;
    $('checkout-description').textContent = state.products.find(p=>p.sku===order.sku)?.description || '';
    $('checkout-price').textContent = order.amount + (state.demo?' демо-Stars':' Stars');
    $('checkout-label').textContent = state.demo?'ДЕМО-ПОКУПКА':'ОПЛАТА STARS';
    $('checkout-notice').textContent = state.demo?'Это имитация покупки. Stars не списываются. После подтверждения можно получить ZIP в чат с ботом.':'Оплата откроется в Telegram. Доступ появится после подтверждения платежа.';
    $('confirm').textContent = state.demo?'Получить без списания':'Оплатить Stars';
    $('checkout-feedback').textContent = '';
    $('checkout').showModal(); backButton();
  }
  function closeCheckout() { $('checkout').close(); backButton(); }
  async function confirm() {
    const result = await request('orders/'+selected+'/checkout',{});
    if (!result) return;
    if (result.invoice_url) {
      if (!tg?.openInvoice) return notice('Откройте магазин в актуальной версии Telegram.',true);
      tg.openInvoice(result.invoice_url, async status => {
        closeCheckout(); navigate('purchases');
        for (let attempt=0;attempt<(status==='paid'?6:1);attempt++) {
          const update = await request('state');
          if (!update || update.state.orders.find(o=>o.id===selected)?.status==='paid') break;
          await new Promise(resolve=>setTimeout(resolve,1500));
        }
        if (status!=='paid') notice('Оплата не завершена. Покупку можно продолжить.');
      });
    } else { closeCheckout(); navigate('purchases'); }
  }
  document.addEventListener('click',async event=>{
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.tab) return navigate(button.dataset.tab);
    if (button.id==='close-checkout') return closeCheckout();
    if (busy) return;
    if (button.dataset.buy) {
      const result = await request('orders',{sku:button.dataset.buy});
      if (result) openCheckout(result.order_id);
    } else if (button.dataset.checkout) openCheckout(button.dataset.checkout);
    else if (button.dataset.deliver) await request('orders/'+button.dataset.deliver+'/deliver',{});
    else if (button.id==='confirm') await confirm();
    else if (button.id==='cancel') {
      const result = await request('orders/'+selected+'/cancel',{});
      if (result) { closeCheckout(); navigate('purchases'); }
    } else if (button.id==='refresh' || button.id==='retry') await load();
  });
  $('checkout').addEventListener('close',backButton);
  tg?.BackButton?.onClick(()=>{if($('checkout').open)closeCheckout();else navigate('store');});
  async function load() {
    const result = await request('state');
    if (!result && !state) { $('entry-text').textContent = 'Не удалось подключиться. Попробуйте ещё раз или откройте магазин заново через бота.'; $('retry').hidden = false; }
  }
  tg?.ready(); tg?.expand();
  tg?.setHeaderColor?.('#12110f'); tg?.setBackgroundColor?.('#12110f');
  if (tg?.isVersionAtLeast?.('7.10')) tg.setBottomBarColor('#12110f');
  if (!initData) {
    $('entry-text').textContent = 'Откройте Mini App кнопкой «Открыть магазин» в Telegram-боте. Здесь появятся ваши товары и покупки.';
    if ($('bot-link')) $('bot-link').hidden = false;
  } else load();
})();
