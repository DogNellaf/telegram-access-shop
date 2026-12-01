(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const base = document.querySelector('meta[name="app-base"]').content;
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let state = null, current = 'store', selected = null, busy = false, epoch = 0;
  const formatDate = value => new Date(value).toLocaleString('ru-RU', {day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
  function notice(text, error = false) {
    $('status').textContent = text; $('status').classList.toggle('error', error);
    if ($('checkout').open) $('checkout-feedback').textContent = error ? text : '';
  }
  function navigate(tab) {
    if (!['store','purchases','seller','bot'].includes(tab)) return;
    const changed = current !== tab;
    current = tab;
    for (const key of ['store','purchases','seller','bot']) $('panel-' + key).hidden = key !== tab;
    document.querySelectorAll('[data-tab]').forEach(button => {
      button.classList.toggle('active', button.dataset.tab === tab);
      if (button.dataset.tab === tab) button.setAttribute('aria-current','page'); else button.removeAttribute('aria-current');
    });
    $('main-content').scrollTop = 0;
    if (changed && parent !== window) parent.postMessage({type:'access-shop:tab',tab},location.origin);
  }
  function statusBadge(order) { return `<span class="badge status-${esc(order.status)}">${esc(order.status_label)}</span>`; }
  function render() {
    $('products').innerHTML = state.products.map((p,i) => `<article class="card product-card ${p.days?'featured':''}"><div class="product-top"><span class="file-mark" aria-hidden="true">${p.days?'30':'ZIP'}</span><span class="badge ${p.days?'bg-purple-lt':'bg-blue-lt'}">${p.days?'Вся библиотека':'Разовая покупка'}</span></div><div class="card-body"><h2>${esc(p.title)}</h2><p>${esc(p.description)}</p><div class="price-row"><b>${p.price}</b><span>Stars${p.days?' / 30 дней':''}</span></div><button type="button" class="btn btn-primary" data-buy="${esc(p.sku)}">${p.days?'Открыть доступ':'Купить набор'}</button></div></article>`).join('');
    $('purchase-count').textContent = state.stats.paid;
    $('purchases').innerHTML = state.orders.length ? state.orders.map(o => `<article class="purchase-card"><div>${statusBadge(o)}<h2>${esc(o.title)}</h2><p>Заказ ${o.number} · ${o.amount} Stars</p><p>${o.access ? (o.access_until?'Доступ до ' + formatDate(o.access_until):'Доступ без ограничения срока') : o.status==='paid'?'Срок доступа закончился':'Материалы доступны после оплаты'}</p></div><div class="actions">${o.access?`<a class="btn btn-primary" href="${base}api/orders/${o.id}/download" data-download>Скачать ZIP</a>`:''}${o.status==='pending'?`<button type="button" class="btn btn-primary" data-checkout="${o.id}">Открыть счёт</button>`:''}${o.status!=='pending'&&!o.access?`<button type="button" class="btn btn-outline-secondary" data-buy="${esc(o.sku)}">${o.status==='paid'?'Продлить доступ':'Создать новый счёт'}</button>`:''}</div></article>`).join('') : '<div class="empty"><h2>Здесь появятся ваши материалы</h2><p>Выберите набор в магазине и проведите тестовую оплату.</p><button type="button" class="btn btn-primary" data-open="store">Открыть магазин</button></div>';
    $('metrics').innerHTML = [['Заказов',state.stats.orders],['Оплачено',state.stats.paid],['Тестовые Stars',state.stats.stars],['Активных доступов',state.stats.grants]].map(([label,n]) => `<div class="metric"><small>${label}</small><b>${n}</b></div>`).join('');
    $('orders-table').innerHTML = state.orders.length ? '<table class="table table-vcenter"><thead><tr><th>Заказ</th><th>Материалы</th><th>Сумма</th><th>Статус</th><th>Действие</th></tr></thead><tbody>' + state.orders.map(o => `<tr><td>${o.number}</td><td>${esc(o.title)}</td><td>${o.amount} Stars</td><td>${statusBadge(o)}</td><td>${o.status==='paid'?`<button type="button" class="btn btn-sm btn-outline-secondary" data-repeat="${o.id}">Повтор события</button>`:o.status==='pending'?`<button type="button" class="btn btn-sm btn-outline-secondary" data-cancel="${o.id}">Отменить</button>`:'—'}</td></tr>`).join('') + '</tbody></table>' : '<div class="empty"><p>Заказов пока нет. Создайте первый в магазине.</p></div>';
    $('event-log').innerHTML = state.orders.map(o => `<details><summary>Журнал заказа ${o.number}</summary><ol>${o.events.map(e => `<li>${formatDate(e.at)} · ${esc(e.text)}</li>`).join('')}</ol></details>`).join('');
    $('bot-chat').innerHTML = '<div class="chat-message">Практика — рабочие шаблоны. Выберите набор или доступ ко всей библиотеке на 30 дней. Продление вручную.</div>' + state.orders.slice().reverse().map(o => `<div class="chat-message">Счёт ${o.number}\n${esc(o.title)}\n${o.amount} Stars</div>${o.status==='paid'?`<div class="chat-message receipt">Оплата подтверждена.\n${o.access?'Материалы доступны в покупках.':'Срок доступа к библиотеке закончился.'}</div>`:o.status!=='pending'?`<div class="chat-message">${esc(o.status_label)}. Доступ не выдан.</div>`:''}`).join('');
    setBusy(busy);
  }
  function setBusy(value) {
    busy = value;
    document.querySelectorAll('[data-buy],[data-payment],[data-repeat],[data-cancel],[data-advance],[data-checkout]').forEach(b => b.disabled = value);
  }
  async function request(path, data) {
    const mine = epoch;
    setBusy(true);
    try {
      const response = await fetch(base + 'api/' + path, {method:data?'POST':'GET',headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:data?JSON.stringify({...data,generation:state?.generation}):undefined,cache:'no-store'});
      const result = await response.json();
      if (mine !== epoch) return null;
      if (result.state) { state = result.state; render(); }
      if (!response.ok) throw new Error(result.error || 'Запрос не выполнен');
      notice(result.message || 'Магазин готов. Выберите набор и проверьте весь путь покупки.');
      return result;
    } catch (error) {
      if (mine === epoch) notice(error.message || 'Сервер недоступен. Повторите действие.', true);
      return null;
    } finally { if (mine === epoch) setBusy(false); }
  }
  function openCheckout(id) {
    selected = id;
    const order = state.orders.find(o => o.id === id);
    if (!order) return;
    $('checkout-product').textContent = order.title;
    $('checkout-price').textContent = order.amount + ' Stars';
    $('checkout-feedback').textContent = '';
    if (!$('checkout').open) $('checkout').showModal();
  }
  async function buy(sku) {
    if (busy) return;
    const result = await request('orders', {sku});
    if (result) openCheckout(result.order_id);
  }
  async function reset() {
    epoch++;
    $('checkout').close(); selected = null;
    const result = await request('reset', {});
    if (result) navigate('store');
  }
  document.addEventListener('click', async event => {
    const button = event.target.closest('button,a[data-download]');
    if (!button) return;
    if (button.dataset.tab) return navigate(button.dataset.tab);
    if (button.dataset.open) return navigate(button.dataset.open);
    if (button.id === 'reset') return reset();
    if (button.id === 'close-checkout') return $('checkout').close();
    if (button.hasAttribute('data-download')) return notice('Скачиваем ZIP. Доступ проверяет сервер.');
    if (busy) return;
    if (button.dataset.buy) return buy(button.dataset.buy);
    if (button.dataset.checkout) return openCheckout(button.dataset.checkout);
    if (button.dataset.payment) {
      const result = await request('orders/' + selected + '/action', {action:button.dataset.payment});
      if (result) { $('checkout').close(); navigate('purchases'); }
    } else if (button.dataset.repeat) {
      await request('orders/' + button.dataset.repeat + '/action', {action:'repeat'});
    } else if (button.dataset.cancel) {
      await request('orders/' + button.dataset.cancel + '/action', {action:'cancelled'});
    } else if (button.dataset.advance) {
      const result = await request('advance', button.dataset.advance==='31d'?{days:31}:{minutes:16});
      if (result && $('checkout').open) { $('checkout').close(); navigate('purchases'); }
    }
  });
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== parent || !event.data) return;
    if (event.data.type === 'access-shop:navigate') navigate(event.data.tab);
    if (event.data.type === 'access-shop:reset') reset();
  });
  request('state').then(result => { if (result && parent !== window) parent.postMessage({type:'access-shop:ready'},location.origin); });
})();
