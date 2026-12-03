(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const tg = window.Telegram?.WebApp;
  const base = document.querySelector('meta[name="app-base"]').content;
  const initData = tg?.initData || '';
  const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let pendingCourse = new URLSearchParams(location.search).get('order');
  let state, selected, tab = 'store', category = 'all', search = '', busy = false, toastTimer;
  function cover(kind) {
    const sheet = '<rect x="40" y="23" width="100" height="116" rx="8" fill="white"/><path d="M59 48h45M59 61h62" opacity=".55"/>';
    const marks = {
      documents:'<path d="M59 83h62M59 97h62M59 111h42" opacity=".45"/><rect x="96" y="113" width="47" height="24" rx="5" fill="currentColor" stroke="none"/><path d="M107 125h25" stroke="white"/>',
      projects:'<rect x="56" y="78" width="68" height="44" rx="3" opacity=".4"/><path d="M56 92h68M56 107h68M78 78v44M101 78v44" opacity=".4"/>',
      checklists:'<path d="m57 81 4 4 7-8m-11 20 4 4 7-8m-11 20 4 4 7-8M78 82h42M78 98h42M78 114h30"/>',
      library:'<rect x="49" y="46" width="82" height="82" rx="6" fill="currentColor" opacity=".1" stroke="none"/><path d="M66 66h47M66 80h47M66 94h32"/><rect x="99" y="106" width="49" height="30" rx="7" fill="currentColor" stroke="none"/><path d="M111 121h24m-12-9v18" stroke="white"/>',
    };
    return '<svg viewBox="0 0 180 158" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+sheet+(marks[kind]||marks.documents)+'</svg>';
  }
  function renderCatalog() {
    const active = document.activeElement?.dataset.category;
    const categories = [{slug:'all',title:'Все'},...state.categories];
    $('categories').hidden = state.categories.length < 2;
    document.querySelector('.search-field').hidden = state.products.length < 2;
    if (!categories.some(c=>c.slug===category)) category='all';
    $('categories').innerHTML = categories.map(c=>`<button type="button" data-category="${esc(c.slug)}" aria-pressed="${c.slug===category}">${esc(c.title)}</button>`).join('');
    const query = search.trim().toLocaleLowerCase('ru');
    const products = [...state.products].sort((a,b)=>Number(!!b.course)-Number(!!a.course)).filter(p=>(category==='all'||p.category===category)&&(!query||(p.title+' '+p.description).toLocaleLowerCase('ru').includes(query)));
    const n=products.length, noun=n%10===1&&n%100!==11?'товар':n%10>=2&&n%10<=4&&!(n%100>=12&&n%100<=14)?'товара':'товаров';
    $('result-count').textContent=n+' '+noun;
    $('products').innerHTML = products.length ? products.map(p=>`<article class="product card ${p.course?'course-product':''}">
      <div class="product-cover cover-${esc(p.category)}" aria-hidden="true"><span class="cover-label">${p.course?'Мини-курс':p.days?'30 дней':'ZIP'}</span>${p.course?`<img src="${esc(p.course.cover)}" alt="">`:cover(p.category)}</div>
      <div class="product-body"><p class="product-category">${esc(state.categories.find(c=>c.slug===p.category)?.title||'Материалы')}</p><h2>${esc(p.title)}</h2><p class="product-description">${esc(p.course?'Простые приёмы света, фона и кадра для съёмки товара без фотостудии.':p.description)}</p>
      ${p.course?'<p class="course-card-facts">3 видеоурока · Субтитры · Для начинающих</p>':''}
      <div class="product-bottom"><span class="price">${p.course&&state.demo?'Бесплатно':p.price}<small>${p.course&&state.demo?'в демо':state.demo?'демо-Stars':'Stars'}</small></span><button type="button" class="button primary btn" data-buy="${esc(p.sku)}">${p.course?'Купить доступ':'Выбрать'}</button>${p.course?'<p class="buy-hint">Уроки откроются сразу после подтверждения</p>':''}</div>
      ${p.course?`<div class="course-card-program"><h3>Программа курса</h3><ul>${p.course.lessons.map(l=>`<li><span>${esc(l.title)}</span><small>${l.seconds} сек.</small></li>`).join('')}</ul><details><summary>Посмотреть бесплатный фрагмент</summary><video controls playsinline preload="none" poster="${esc(p.course.cover)}" src="${esc(p.course.preview)}" aria-label="Бесплатный фрагмент урока"><track kind="captions" srclang="ru" label="Русский" src="${esc(p.course.preview_captions)}"></video></details></div>`:''}</div></article>`).join('') : '<div class="empty"><h2>Ничего не нашли</h2><p>Попробуйте другой запрос или посмотрите весь каталог.</p><button type="button" class="button" data-clear-filters>Показать все товары</button></div>';
    if (active) $('categories').querySelector(`[data-category="${active}"]`)?.focus({preventScroll:true});
    setBusy(busy);
  }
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
    if ($('checkout').open || $('course-viewer').open || tab !== 'store') tg?.BackButton?.show(); else tg?.BackButton?.hide();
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
    $('mode-label').textContent = state.demo ? 'Демо' : 'Магазин';
    $('purchase-count').textContent = state.stats.paid;
    renderCatalog();
    const date = value => new Date(value).toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
    $('orders').innerHTML = state.orders.length ? state.orders.map(o => `<article class="purchase"><div class="purchase-top"><span>№ ${esc(o.number)}</span><span class="order-status">${esc(o.status_label)}</span></div><h2>${esc(o.title)}</h2><p>${o.amount} ${state.demo?'демо-Stars':'Stars'}</p><p>${o.access?(o.access_until?'Доступ до '+date(o.access_until):'Доступ без ограничения срока'):o.status==='paid'?'Срок доступа закончился':'Материалы ещё не доступны'}</p>${o.access&&o.course?`<button class="button primary" type="button" data-watch="${o.id}">Смотреть уроки</button>`:o.access?`<button class="button primary" type="button" data-deliver="${o.id}">Получить ZIP в чат</button>`:o.status==='pending'?`<button class="button primary" type="button" data-checkout="${o.id}">Продолжить покупку</button>`:`<button class="button" type="button" data-buy="${esc(o.sku)}">${o.status==='paid'?'Продлить доступ':'Выбрать снова'}</button>`}</article>`).join('') : '<div class="empty"><h2>Пока нет покупок</h2><p>Выберите набор в магазине. После покупки материалы будут доступны здесь и в чат-боте.</p><button type="button" class="button primary" data-tab="store">Открыть магазин</button></div>';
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
    $('checkout-notice').textContent = order.course&&state.demo?'Демо-покупка без списания Stars. После подтверждения можно сразу смотреть уроки.':state.demo?'Это имитация покупки. Stars не списываются. После подтверждения можно получить ZIP в чат с ботом.':'Оплата откроется в Telegram. Доступ появится после подтверждения платежа.';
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
    if (button.dataset.category) { category=button.dataset.category; renderCatalog(); return; }
    if (button.hasAttribute('data-clear-filters')) { category='all';search='';$('catalog-search').value='';renderCatalog();return; }
    if (button.id==='close-checkout') return closeCheckout();
    if (busy) return;
    if (button.id==='close-course') return closeCourse();
    if (button.dataset.lesson) return watchLesson(Number(button.dataset.lesson));
    if (button.dataset.watch) return openCourse(button.dataset.watch);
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
  let courseOrder, courseEpoch=0, courseUrls=[];
  function clearCourseMedia() {
    $('course-player').pause();$('course-player').removeAttribute('src');$('course-player').replaceChildren();$('course-player').load();
    courseUrls.forEach(url=>URL.revokeObjectURL(url));courseUrls=[];
  }
  function closeCourse() {courseEpoch++;clearCourseMedia();$('course-viewer').close();}
  function openCourse(id) {
    courseOrder=state.orders.find(order=>order.id===id&&order.access&&order.course);
    if(!courseOrder)return;
    $('course-title').textContent=courseOrder.title;
    $('course-lessons').innerHTML=courseOrder.course.lessons.map((lesson,index)=>`<button type="button" class="button" data-lesson="${index+1}">${index+1}. ${esc(lesson.title)}</button>`).join('');
    $('course-viewer').showModal();backButton();watchLesson(1);
  }
  async function watchLesson(index) {
    if(!courseOrder?.access||!courseOrder.course.lessons[index-1])return;
    const epoch=++courseEpoch;clearCourseMedia();
    $('course-feedback').textContent='Загружаем урок…';
    try {
      const opts={headers:{'X-Telegram-Init-Data':initData},credentials:'omit',cache:'no-store',signal:AbortSignal.timeout(20000)};
      const url=base+'api/orders/'+courseOrder.id+'/lessons/'+index;
      const [video,captions]=await Promise.all([fetch(url,opts),fetch(url+'/captions',opts)]);
      if(!video.ok||!captions.ok)throw Error('Урок недоступен. Обновите покупки и попробуйте ещё раз.');
      const [movie,text]=await Promise.all([video.blob(),captions.blob()]);
      if(epoch!==courseEpoch)return;
      const movieUrl=URL.createObjectURL(movie),captionUrl=URL.createObjectURL(text);courseUrls=[movieUrl,captionUrl];
      $('course-player').src=movieUrl;
      const track=document.createElement('track');track.kind='captions';track.srclang='ru';track.label='Русский';track.src=captionUrl;$('course-player').appendChild(track);
      $('course-feedback').textContent=courseOrder.course.lessons[index-1].title+' · Текстовые пояснения без звука';
      $('course-player').play().catch(()=>{});
    } catch(error) {if(epoch===courseEpoch)$('course-feedback').textContent='Не удалось загрузить урок. Нажмите на его название, чтобы повторить.';}
  }
  $('course-viewer').addEventListener('close',()=>{courseEpoch++;clearCourseMedia();backButton();});
  $('checkout').addEventListener('close',backButton);
  $('catalog-search').addEventListener('input',event=>{search=event.target.value;if(state)renderCatalog();});
  tg?.BackButton?.onClick(()=>{if($('course-viewer').open)closeCourse();else if($('checkout').open)closeCheckout();else navigate('store');});
  async function load() {
    const result = await request('state');
    if(result&&pendingCourse){const id=pendingCourse;pendingCourse=null;if(state.orders.some(order=>order.id===id&&order.access&&order.course)){navigate('purchases');openCourse(id);}}
    if (!result && !state) { $('entry-text').textContent = 'Не удалось подключиться. Попробуйте ещё раз или откройте магазин заново через бота.'; $('retry').hidden = false; }
  }
  tg?.ready(); tg?.expand();
  tg?.setHeaderColor?.('#f5f7f6'); tg?.setBackgroundColor?.('#f5f7f6');
  if (tg?.isVersionAtLeast?.('7.10')) tg.setBottomBarColor('#ffffff');
  if (!initData) {
    $('entry-text').textContent = 'Откройте Mini App кнопкой «Открыть магазин» в Telegram-боте. Здесь появятся ваши товары и покупки.';
    if ($('bot-link')) $('bot-link').hidden = false;
  } else load();
})();
