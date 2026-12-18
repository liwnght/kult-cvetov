/* ============================================================
   КУЛЬТ ЦВЕТОВ — интерфейс
   ============================================================ */

const $ = (selector, context = document) => context.querySelector(selector);
const $$ = (selector, context = document) => Array.from(context.querySelectorAll(selector));

const CART_KEY = 'kult_cvetov_cart_v1';
const FAV_KEY = 'kult_cvetov_favorites_v1';
const CLIENT_TOKEN_KEY = 'kult_client_token_v1';
const CLIENT_LAST_LOGIN_KEY = 'kult_client_last_login_v1';

const state = {
  tab: 'about',
  category: 'all',
  type: 'all',
  price: 'all',
  search: '',
  sort: 'popular',
  showFavorites: false,
  activeBouquet: null,
  activeSize: 'classic',
  cart: [],
  favorites: new Set(),
  client: null,
  clientToken: '',
  clientOrders: []
};

let toastTimer = null;
let searchTimer = null;
let pendingOrderIntent = null;

/* ---------- live-интеграция с базой данных ---------- */
const LIVE_SESSION_KEY = 'kult_live_session_v1';
const liveSessionId = (() => {
  try {
    let id = localStorage.getItem(LIVE_SESSION_KEY);
    if (!id) {
      id = 'sess-' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
      localStorage.setItem(LIVE_SESSION_KEY, id);
    }
    return id;
  } catch (error) {
    return 'sess-' + Math.random().toString(36).slice(2, 10);
  }
})();

async function trackCartEvent(eventType, payload = {}) {
  try {
    const body = {
      session_id: liveSessionId,
      event_type: eventType,
      page: window.location.hash || window.location.pathname,
      ...payload
    };
    if (body.bouquet_slug == null && body.code) body.bouquet_slug = body.code;
    if (body.bouquet_title == null && body.name) body.bouquet_title = body.name;
    if (body.unit_price == null && body.price != null) body.unit_price = body.price;
    if (body.size_code == null && body.size) body.size_code = body.size;
    const totals = cartTotals();
    if (body.cart_total == null) body.cart_total = totals.total;
    if (body.cart_count == null) body.cart_count = totals.count;
    await fetch('/api/cart-event', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      keepalive: true,
      body: JSON.stringify(body)
    });
  } catch (error) {
    /* сайт должен работать и без запущенного сервера */
  }
}

let siteSyncRev = 0;

async function loadCatalogFromDb() {
  try {
    const response = await fetch('/api/catalog', { cache: 'no-store' });
    if (!response.ok) return false;
    const data = await response.json();
    if (data && data.ok && Array.isArray(data.bouquets) && data.bouquets.length) {
      BOUQUETS = data.bouquets;
      if (data.settings) {
        if (data.settings.delivery_free_from !== undefined) {
          FLOWER_DELIVERY_FREE_FROM = Number(data.settings.delivery_free_from) || 250;
        }
        if (data.settings.delivery_price !== undefined) {
          FLOWER_DELIVERY_PRICE = Number(data.settings.delivery_price) || 15;
        }
      }
      if (typeof data.sync_rev === 'number') {
        siteSyncRev = data.sync_rev;
      }
      window.dispatchEvent(new CustomEvent('kult:catalog-updated'));
      return true;
    }
  } catch (error) {
    /* если API недоступен, остаётся резервный каталог из data.js */
  }
  return false;
}

function startRealtimeCatalogSync() {
  window.setInterval(async () => {
    if (document.hidden) return;
    try {
      const res = await fetch('/api/sync-version', { cache: 'no-store' });
      if (!res.ok) return;
      const sync = await res.json();
      if (!sync || !sync.ok) return;
      const nextRev = Number(sync.rev || sync.version) || 0;
      if (siteSyncRev === 0) {
        siteSyncRev = nextRev;
        return;
      }
      if (nextRev !== siteSyncRev) {
        siteSyncRev = nextRev;
        const ok = await loadCatalogFromDb();
        if (ok) {
          populateDeliverySelect();
          syncHeroCard();
          renderFeatured();
          renderCatalog(false);
          renderCart();
          observeReveals();
        }
      }
    } catch (error) {
      /* игнорируем временные сетевые ошибки */
    }
  }, 2500);
}

/* ---------- helpers ---------- */
const formatPrice = (value) => `${new Intl.NumberFormat('ru-RU').format(Math.round(value))}\u00A0BYN`;

const plural = (n, one, few, many) => {
  const n10 = n % 10;
  const n100 = n % 100;
  if (n10 === 1 && n100 !== 11) return one;
  if (n10 >= 2 && n10 <= 4 && (n100 < 10 || n100 >= 20)) return few;
  return many;
};

const escapeHtml = (value) => String(value)
  .replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;')
  .replaceAll("'", '&#039;');

const productById = (id) => BOUQUETS.find((item) => item.id === id);

const sizeById = (id) => SIZE_OPTIONS.find((item) => item.id === id) || SIZE_OPTIONS[0];

const priceFor = (product, sizeId = 'classic') => {
  const size = sizeById(sizeId);
  if (size.multiplier === 1) return product.price;
  return Math.round((product.price * size.multiplier) / 5) * 5;
};

const stemsFor = (product, sizeId = 'classic') => {
  const size = sizeById(sizeId);
  return Math.round(product.stems * size.multiplier);
};

const compositionKinds = (product) => [...new Set(product.composition.map((item) => item.kind))];

const compositionShort = (product) => compositionKinds(product).slice(0, 3).join(' · ');

const getTodayISO = () => {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 10);
};

const safeStorage = {
  get(key, fallback) {
    try {
      const value = localStorage.getItem(key);
      return value ? JSON.parse(value) : fallback;
    } catch (error) {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (error) {
      /* localStorage может быть недоступен при открытии файла напрямую */
    }
  }
};

/* ---------- cart ---------- */
function loadCart() {
  const stored = safeStorage.get(CART_KEY, []);
  if (!Array.isArray(stored)) return [];
  return stored.filter((item) => item && productById(item.id) && item.qty > 0);
}

function saveCart() {
  safeStorage.set(CART_KEY, state.cart);
}

function addToCart(id, sizeId = 'classic', qty = 1) {
  const product = productById(id);
  if (!product) return;
  const key = `${id}:${sizeId}`;
  const existing = state.cart.find((item) => item.key === key);
  if (existing) existing.qty += qty;
  else state.cart.push({ key, id, size: sizeId, qty });
  saveCart();
  renderCart();
  bumpCartButton();
  trackCartEvent('add', {
    code: id,
    size: sizeId,
    qty,
    price: priceFor(product, sizeId),
    name: product.name
  });
  showToast(`«${product.name}» — в корзине`);
}

function changeCartQty(key, delta) {
  const item = state.cart.find((entry) => entry.key === key);
  if (!item) return;
  const product = productById(item.id);
  item.qty += delta;
  if (item.qty <= 0) {
    state.cart = state.cart.filter((entry) => entry.key !== key);
    trackCartEvent('remove', {
      code: item.id,
      size: item.size,
      qty: 0,
      price: product ? priceFor(product, item.size) : 0
    });
  } else {
    trackCartEvent('update', {
      code: item.id,
      size: item.size,
      qty: item.qty,
      price: product ? priceFor(product, item.size) : 0
    });
  }
  saveCart();
  renderCart();
}

function removeCartItem(key) {
  const item = state.cart.find((entry) => entry.key === key);
  const product = item ? productById(item.id) : null;
  state.cart = state.cart.filter((entry) => entry.key !== key);
  if (item) {
    trackCartEvent('remove', {
      code: item.id,
      size: item.size,
      qty: 0,
      price: product ? priceFor(product, item.size) : 0
    });
  }
  saveCart();
  renderCart();
}

function cartTotals() {
  let subtotal = 0;
  let count = 0;
  state.cart.forEach((item) => {
    const product = productById(item.id);
    if (!product) return;
    subtotal += priceFor(product, item.size) * item.qty;
    count += item.qty;
  });
  const delivery = subtotal > 0 && subtotal < FLOWER_DELIVERY_FREE_FROM ? FLOWER_DELIVERY_PRICE : 0;
  return { subtotal, delivery, total: subtotal + delivery, count };
}

function bumpCartButton() {
  const button = $('#cartButton');
  if (!button) return;
  button.classList.remove('is-bumped');
  void button.offsetWidth;
  button.classList.add('is-bumped');
  window.setTimeout(() => button.classList.remove('is-bumped'), 500);
}

function renderCart() {
  const countNode = $('#cartCount');
  const itemsNode = $('#cartItems');
  const cartDialog = $('#cartDialog');
  if (!itemsNode) return;

  const { subtotal, delivery, total, count } = cartTotals();

  if (countNode) {
    countNode.textContent = count;
    countNode.hidden = count === 0;
  }
  const titleCount = $('#cartTitleCount');
  if (titleCount) titleCount.textContent = count;

  const empty = $('#cartEmpty');
  const foot = $('#cartFoot');
  if (empty) empty.hidden = count > 0;
  if (foot) foot.hidden = count === 0;
  itemsNode.hidden = count === 0;

  itemsNode.innerHTML = state.cart.map((item) => {
    const product = productById(item.id);
    if (!product) return '';
    const size = sizeById(item.size);
    const unitPrice = priceFor(product, item.size);
    const stems = stemsFor(product, item.size);
    return `
      <article class="cart-item" data-cart-key="${item.key}">
        <div class="cart-item__img">
          <img src="${product.image}" alt="${escapeHtml(product.name)}" loading="lazy" width="140" height="168">
        </div>
        <div class="cart-item__info">
          <h3>${escapeHtml(product.name)}</h3>
          <span>${size.label} · ${stems} ${plural(stems, 'стебель', 'стебля', 'стеблей')}</span>
          <div class="cart-item__bottom">
            <div class="qty" aria-label="Количество">
              <button type="button" data-cart-minus="${item.key}" aria-label="Уменьшить количество">
                <svg class="icon"><use href="#i-minus"/></svg>
              </button>
              <span>${item.qty}</span>
              <button type="button" data-cart-plus="${item.key}" aria-label="Увеличить количество">
                <svg class="icon"><use href="#i-plus"/></svg>
              </button>
            </div>
            <span class="cart-item__price">${formatPrice(unitPrice * item.qty)}</span>
          </div>
        </div>
        <button class="cart-item__remove" type="button" data-cart-remove="${item.key}" aria-label="Удалить ${escapeHtml(product.name)}">
          <svg class="icon"><use href="#i-close"/></svg>
        </button>
      </article>`;
  }).join('');

  if ($('#cartSubtotal')) $('#cartSubtotal').textContent = formatPrice(subtotal);
  if ($('#cartDelivery')) $('#cartDelivery').textContent = delivery ? formatPrice(delivery) : 'бесплатно';
  if ($('#cartTotal')) $('#cartTotal').textContent = formatPrice(total);

  const progressText = $('#cartProgressText');
  const progressBar = $('#cartProgressBar');
  if (progressText && progressBar) {
    if (subtotal >= FLOWER_DELIVERY_FREE_FROM) {
      progressText.innerHTML = '<strong>Доставка бесплатно</strong> — отличный выбор';
      progressBar.style.width = '100%';
    } else {
      progressText.innerHTML = `До бесплатной доставки — <strong>${formatPrice(FLOWER_DELIVERY_FREE_FROM - subtotal)}</strong>`;
      progressBar.style.width = `${Math.min(100, (subtotal / FLOWER_DELIVERY_FREE_FROM) * 100)}%`;
    }
  }

  if (cartDialog && cartDialog.open) updateScrollLock();
}

/* ---------- favorites ---------- */
function saveFavorites() {
  safeStorage.set(FAV_KEY, [...state.favorites]);
}

function toggleFavorite(id) {
  const product = productById(id);
  if (!product) return;
  if (state.favorites.has(id)) {
    state.favorites.delete(id);
    showToast(`«${product.name}» убрали из избранного`);
  } else {
    state.favorites.add(id);
    showToast(`«${product.name}» в избранном`);
  }
  saveFavorites();
  $$(`.fav-button[data-favorite="${id}"]`).forEach((button) => {
    const active = state.favorites.has(id);
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-label', active ? 'Убрать из избранного' : 'Добавить в избранное');
    button.setAttribute('aria-pressed', String(active));
  });
  updateFavoritesUI();
  if (state.showFavorites) renderCatalog(false);
}

/* ---------- product cards ---------- */
function productCard(product, index = 0, featured = false) {
  const isFav = state.favorites.has(product.id);
  const badge = product.tags[0] || 'Авторский';
  const kinds = compositionKinds(product);
  return `
    <article class="product-card" style="--i:${index}">
      <div class="product-card__media">
        <img src="${product.image}" alt="Букет «${escapeHtml(product.name)}»: ${escapeHtml(kinds.join(', '))}" loading="lazy" width="800" height="1000">
        <div class="product-card__badges">
          <span class="badge${badge === 'Хит' ? ' badge--accent' : ''}">${escapeHtml(badge)}</span>
        </div>
        <button class="fav-button${isFav ? ' is-active' : ''}" type="button" data-favorite="${product.id}" aria-label="${isFav ? 'Убрать из избранного' : 'Добавить в избранное'}" aria-pressed="${isFav}">
          <svg class="icon"><use href="#i-heart"/></svg>
        </button>
        <button class="product-card__quick" type="button" data-open-bouquet="${product.id}">Состав букета · ${product.stems} ${plural(product.stems, 'стебель', 'стебля', 'стеблей')}</button>
      </div>
      <div class="product-card__body">
        <div class="product-card__top">
          <span class="product-card__occasion">${escapeHtml(product.categoryLabel)}</span>
          <span class="product-card__stems">${product.stems} ${plural(product.stems, 'стебель', 'стебля', 'стеблей')}</span>
        </div>
        <h3><button type="button" data-open-bouquet="${product.id}">${escapeHtml(product.name)}</button></h3>
        <p class="product-card__composition">${escapeHtml(compositionShort(product))}</p>
        <div class="product-card__palette" aria-hidden="true">
          ${product.palette.map((color) => `<i style="--dot:${color}"></i>`).join('')}
        </div>
        <div class="product-card__bottom">
          <div class="product-card__price">
            ${formatPrice(product.price)}
            <small>${product.height} · ${product.vaseLife}</small>
          </div>
          <button class="add-button" type="button" data-add="${product.id}" aria-label="Добавить «${escapeHtml(product.name)}» в корзину">
            <svg class="icon"><use href="#i-bag"/></svg>
          </button>
        </div>
      </div>
    </article>`;
}

function renderFeatured() {
  const grid = $('#featuredGrid');
  if (!grid) return;
  const featured = BOUQUETS.filter((product) => product.featured).slice(0, 4);
  const list = featured.length >= 4 ? featured : BOUQUETS.slice(0, 4);
  grid.innerHTML = list.map((product, index) => productCard(product, index, true)).join('');
}

function filteredProducts() {
  const query = state.search.trim().toLowerCase();
  let list = BOUQUETS.filter((product) => {
    if (state.showFavorites && !state.favorites.has(product.id)) return false;
    if (state.category !== 'all' && product.category !== state.category && !(product.occasions || []).includes(state.category)) return false;
    if (state.type !== 'all' && product.type !== state.type) return false;

    if (state.price !== 'all') {
      const [min, max] = state.price.split('-').map(Number);
      if (product.price < min || product.price > max) return false;
    }

    if (query) {
      const haystack = [
        product.name,
        product.categoryLabel,
        product.typeLabel,
        product.short,
        product.description,
        product.tags.join(' '),
        product.composition.map((item) => `${item.kind} ${item.name} ${item.note}`).join(' ')
      ].join(' ').toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });

  if (state.sort === 'price-asc') list = list.sort((a, b) => a.price - b.price);
  else if (state.sort === 'price-desc') list = list.sort((a, b) => b.price - a.price);
  else if (state.sort === 'name') list = list.sort((a, b) => a.name.localeCompare(b.name, 'ru'));
  else {
    const order = new Map(BOUQUETS.map((product, index) => [product.id, index]));
    list = list.sort((a, b) => Number(b.featured) - Number(a.featured) || order.get(a.id) - order.get(b.id));
  }
  return list;
}

function updateChips() {
  $$('#occasionChips .chip').forEach((chip) => {
    const active = chip.dataset.value === state.category;
    chip.classList.toggle('is-active', active);
    chip.setAttribute('aria-pressed', String(active));
  });
  $$('#typeChips .chip').forEach((chip) => {
    const active = chip.dataset.value === state.type;
    chip.classList.toggle('is-active', active);
    chip.setAttribute('aria-pressed', String(active));
  });
}

function updateFavoritesUI() {
  const count = state.favorites.size;
  const counter = $('#favCount');
  if (counter) counter.textContent = count;
  const filter = $('#favFilter');
  if (filter) {
    filter.classList.toggle('is-active', state.showFavorites);
    filter.setAttribute('aria-pressed', String(state.showFavorites));
    filter.setAttribute('aria-label', state.showFavorites ? 'Показать все букеты' : `Показать избранное (${count})`);
  }
}

function renderCatalog(animate = true) {
  const grid = $('#catalogGrid');
  const empty = $('#catalogEmpty');
  if (!grid) return;

  const list = filteredProducts();
  grid.innerHTML = list.map((product, index) => productCard(product, index)).join('');
  grid.hidden = list.length === 0;
  if (empty) {
    empty.hidden = list.length > 0;
    const title = $('h3', empty);
    const text = $('p', empty);
    if (state.showFavorites && state.favorites.size === 0) {
      if (title) title.textContent = 'В избранном пока пусто';
      if (text) text.textContent = 'Нажмите на сердечко в карточке букета — он появится здесь и сохранится в этом браузере.';
    } else if (state.showFavorites) {
      if (title) title.textContent = 'Среди избранного ничего не нашлось';
      if (text) text.textContent = 'Попробуйте изменить фильтры или сбросить их — избранные букеты останутся на месте.';
    } else {
      if (title) title.textContent = 'Кажется, таких цветов у нас пока нет';
      if (text) text.textContent = 'Попробуйте изменить фильтры — или расскажите флористу, что ищете. Соберём специально для вас.';
    }
  }

  if (animate) {
    grid.classList.remove('is-animating');
    void grid.offsetWidth;
    grid.classList.add('is-animating');
  }

  const countNode = $('#resultsCount');
  if (countNode) {
    countNode.innerHTML = `<strong>${list.length}</strong> ${plural(list.length, 'букет', 'букета', 'букетов')}`;
  }

  const total = BOUQUETS.length;
  const heroCount = $('#heroBouquetCount');
  if (heroCount) {
    heroCount.textContent = `${total} ${plural(total, 'авторский букет', 'авторских букета', 'авторских букетов')}`;
  }
  const heroSticker = $('#heroCollectionCount');
  if (heroSticker) heroSticker.textContent = total;

  const filtersUsed = state.category !== 'all' || state.type !== 'all' || state.price !== 'all'
    || state.search.trim() !== '' || state.showFavorites;
  const reset = $('#resetFilters');
  if (reset) reset.hidden = !filtersUsed;
  updateChips();
  updateFavoritesUI();
}

function resetAllFilters() {
  state.category = 'all';
  state.type = 'all';
  state.price = 'all';
  state.search = '';
  state.sort = 'popular';
  state.showFavorites = false;
  const search = $('#searchInput');
  if (search) search.value = '';
  const price = $('#priceFilter');
  if (price) price.value = 'all';
  const sort = $('#sortFilter');
  if (sort) sort.value = 'popular';
  renderCatalog();
}

/* ---------- bouquet dialog ---------- */
function openBouquet(id) {
  const product = productById(id);
  if (!product) return;
  const dialog = $('#bouquetDialog');
  if (!dialog) return;

  state.activeBouquet = product;
  state.activeSize = 'classic';
  trackCartEvent('view', {
    code: product.id,
    size: 'classic',
    qty: 0,
    price: product.price,
    name: product.name
  });

  const image = $('#bouquetImage');
  image.src = product.image;
  image.alt = `Букет «${product.name}»: ${compositionKinds(product).join(', ')}`;
  $('#bouquetBadge').textContent = product.tags[0] || 'Авторский букет';
  $('#bouquetOccasion').textContent = `${product.categoryLabel} · ${product.typeLabel}`;
  $('#bouquetTitle').textContent = product.name;
  $('#bouquetDesc').textContent = product.description;
  $('#bouquetHeight').textContent = product.height;
  $('#bouquetLife').textContent = product.vaseLife;
  $('#bouquetPalette').innerHTML = product.palette.map((color) => `<i style="--c:${color}"></i>`).join('');
  $('#bouquetKinds').textContent = `${compositionKinds(product).length} ${plural(compositionKinds(product).length, 'вид', 'вида', 'видов')} цветов`;
  $('#bouquetIncludes').innerHTML = product.includes.map((item) => `<span>${escapeHtml(item)}</span>`).join('');
  $('#bouquetCare').textContent = product.care;
  $('#sizeOptions').innerHTML = SIZE_OPTIONS.map((size) => `
    <button class="size-option" type="button" data-size="${size.id}">
      <strong>${size.label}</strong>
      <span>${size.note}</span>
      <em>${formatPrice(priceFor(product, size.id))}</em>
    </button>`).join('');

  const details = $('.care-details', dialog);
  if (details) details.open = false;

  updateBouquetSize();
  openDialog(dialog);
}

function updateBouquetSize() {
  const product = state.activeBouquet;
  if (!product) return;
  const size = sizeById(state.activeSize);
  const price = priceFor(product, state.activeSize);
  const stems = stemsFor(product, state.activeSize);

  $$('#sizeOptions .size-option').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.size === state.activeSize);
  });

  $('#sizeHint').textContent = size.note;
  $('#bouquetStems').textContent = `${stems} шт`;
  $('#bouquetPrice').textContent = formatPrice(price);
  $('#addToCartPrice').textContent = formatPrice(price);

  $('#compositionList').innerHTML = product.composition.map((item) => {
    const qtyRaw = String(item.qty || '1 шт.');
    const qtyMatch = qtyRaw.match(/(\d+)\s*(.*)$/);
    const baseQty = qtyMatch ? Number(qtyMatch[1]) : 1;
    const unitRaw = (qtyMatch && qtyMatch[2] ? qtyMatch[2] : 'шт.').replace(/\.$/, '');
    const qty = Math.max(1, Math.round(baseQty * size.multiplier));
    let qtyText;
    if (/^шт/.test(unitRaw)) qtyText = `${qty} шт`;
    else if (/^ветк/.test(unitRaw)) qtyText = `${qty} ${plural(qty, 'ветка', 'ветки', 'веток')}`;
    else if (/^стебл/.test(unitRaw)) qtyText = `${qty} ${plural(qty, 'стебель', 'стебля', 'стеблей')}`;
    else qtyText = `${qty} ${unitRaw}`;
    return `
      <li>
        <span class="comp-dot" style="--comp:${item.color}"></span>
        <div class="comp-main">
          <strong>${escapeHtml(item.name)}</strong>
          <span>${escapeHtml(item.role)} · ${escapeHtml(item.note)}</span>
        </div>
        <span class="comp-qty">${qtyText}<small>${item.stem}</small></span>
      </li>`;
  }).join('');
}

/* ---------- cart view ---------- */
function openCart() {
  renderCart();
  openDialog($('#cartDialog'));
}

function openCheckout() {
  if (!state.cart.length) return;
  if (!requireClientForOrder({ type: 'checkout' })) return;
  prefillCheckoutForm();
  const { total } = cartTotals();
  const summary = $('#checkoutSummary');
  if (summary) {
    summary.innerHTML = state.cart.map((item) => {
      const product = productById(item.id);
      if (!product) return '';
      const size = sizeById(item.size);
      return `<div class="checkout-summary__item">
        <span>${escapeHtml(product.name)} <small>· ${size.label} × ${item.qty}</small></span>
        <span>${formatPrice(priceFor(product, item.size) * item.qty)}</span>
      </div>`;
    }).join('') + `<div class="checkout-summary__total"><span>Итого с доставкой</span><strong>${formatPrice(total)}</strong></div>`;
  }
  if ($('#checkoutTotal')) $('#checkoutTotal').textContent = formatPrice(total);

  closeDialog('cartDialog');
  openDialog($('#checkoutDialog'));
}

/* ---------- client account ---------- */
let clientCooldownTimer = null;

function renderAccountButton() {
  const text = $('#accountButtonText');
  if (!text) return;
  if (state.client) {
    const first = String(state.client.full_name || state.client.login || 'Кабинет').trim().split(/\s+/)[0];
    text.textContent = first || 'Кабинет';
  } else {
    text.textContent = 'Войти';
  }
}

function clearClientAuth() {
  state.client = null;
  state.clientToken = '';
  state.clientOrders = [];
  try { localStorage.removeItem(CLIENT_TOKEN_KEY); } catch (error) { /* ignore */ }
  renderAccountButton();
}

function setClientAuth(token, client) {
  state.clientToken = token;
  state.client = client;
  try { localStorage.setItem(CLIENT_TOKEN_KEY, token); } catch (error) { /* ignore */ }
  renderAccountButton();
}

async function clientApi(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (state.clientToken) headers.Authorization = `Bearer ${state.clientToken}`;
  const response = await fetch(`/api/client${path}`, { ...options, headers });
  let data = {};
  try { data = await response.json(); } catch (error) { data = {}; }
  if (!response.ok || data.ok === false) {
    const error = new Error(data.error || `Ошибка ${response.status}`);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

async function loadClientAuth() {
  if (!state.clientToken) {
    renderAccountButton();
    return;
  }
  try {
    const data = await clientApi('/me');
    state.client = data.client;
    renderAccountButton();
  } catch (error) {
    if (error.status === 401) clearClientAuth();
    else renderAccountButton();
  }
}

function startClientCooldown(seconds) {
  const form = $('#clientLoginForm');
  const button = form ? form.querySelector('button[type="submit"]') : null;
  const error = $('#clientLoginError');
  let left = Math.max(0, Number(seconds) || 0);
  if (clientCooldownTimer) window.clearInterval(clientCooldownTimer);
  const tick = () => {
    if (left <= 0) {
      window.clearInterval(clientCooldownTimer);
      clientCooldownTimer = null;
      if (button) button.disabled = false;
      if (error) {
        error.hidden = false;
        error.textContent = 'Блокировка снята — можно попробовать снова.';
      }
      return;
    }
    if (button) button.disabled = true;
    if (error) {
      error.hidden = false;
      error.textContent = `Слишком много неверных попыток. Повторите через ${left} с.`;
    }
    left -= 1;
  };
  tick();
  clientCooldownTimer = window.setInterval(tick, 1000);
}

async function restoreClientCooldown() {
  const last = (() => {
    try { return localStorage.getItem(CLIENT_LAST_LOGIN_KEY) || 'client'; } catch (error) { return 'client'; }
  })();
  try {
    const res = await fetch(`/api/auth/status?scope=client&username=${encodeURIComponent(last)}`, { cache: 'no-store' });
    const data = await res.json();
    if (data.ok && data.locked) startClientCooldown(data.seconds_left);
  } catch (error) { /* ignore */ }
}

function isClientLoggedIn() {
  return Boolean(state.client && state.clientToken);
}

function setAuthTab(mode) {
  const dialog = $('#clientLoginDialog');
  if (!dialog) return;
  const isRegister = mode === 'register';
  const loginForm = $('#clientLoginForm');
  const registerForm = $('#clientRegisterForm');
  if (loginForm) loginForm.hidden = isRegister;
  if (registerForm) registerForm.hidden = !isRegister;

  $$('[data-auth-tab]', dialog).forEach((tab) => {
    const active = tab.dataset.authTab === (isRegister ? 'register' : 'login');
    tab.classList.toggle('is-active', active);
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
  });

  const title = $('#clientLoginTitle');
  if (title) title.textContent = isRegister ? 'Регистрация клиента' : 'Вход для клиента';
  const intro = $('#clientLoginIntro');
  if (intro) {
    intro.textContent = isRegister
      ? 'Создайте личный кабинет — после регистрации сразу сможете оформлять заказы и копить бонусы.'
      : 'Войдите, чтобы видеть свои заказы, бонусы и быстрее оформлять покупки.';
  }

  ['#clientLoginError', '#clientRegisterError'].forEach((selector) => {
    const box = $(selector);
    if (box) { box.hidden = true; box.textContent = ''; }
  });
}

function openClientLogin(options = {}) {
  const { mode = 'login', message = '' } = options;
  const error = $('#clientLoginError');
  if (error) { error.hidden = true; error.textContent = ''; }
  const registerError = $('#clientRegisterError');
  if (registerError) { registerError.hidden = true; registerError.textContent = ''; }
  const notice = $('#clientLoginNotice');
  if (notice) {
    if (message) {
      notice.hidden = false;
      notice.textContent = message;
    } else {
      notice.hidden = true;
      notice.textContent = '';
    }
  }
  setAuthTab(mode);
  openDialog($('#clientLoginDialog'));
  restoreClientCooldown();
}

/* Оформлять заказ могут только зарегистрированные и вошедшие клиенты. */
function requireClientForOrder(intent, message) {
  if (isClientLoggedIn()) return true;
  pendingOrderIntent = intent || null;
  openClientLogin({
    mode: 'login',
    message: message || 'Оформление заказа доступно только зарегистрированным клиентам. Войдите в личный кабинет или зарегистрируйтесь — после этого заказ продолжится автоматически.'
  });
  return false;
}

function continuePendingOrder() {
  const intent = pendingOrderIntent;
  pendingOrderIntent = null;
  if (!intent || !isClientLoggedIn()) return false;
  if (intent.type === 'checkout') {
    window.setTimeout(() => openCheckout(), 60);
    return true;
  }
  if (intent.type === 'delivery') {
    const form = $('#deliveryOrderForm');
    if (form && !form.hidden) {
      window.setTimeout(() => {
        if (typeof form.requestSubmit === 'function') form.requestSubmit();
        else form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
      }, 60);
      return true;
    }
  }
  return false;
}

function clientDate(value) {
  if (!value) return '—';
  const date = new Date(String(value).replace(' ', 'T'));
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

function clientItemSummary(value) {
  const names = { S: 'маленький', M: 'средний', L: 'большой' };
  return String(value || '').replace(/\(([SML]) (×)/g, (_, code, times) => `(${names[code]} ${times}`);
}

function prefillCheckoutForm() {
  if (!state.client) return;
  const form = $('#checkoutForm');
  if (!form) return;
  const name = form.querySelector('[name="name"]');
  const phone = form.querySelector('[name="phone"]');
  const address = form.querySelector('[name="address"]');
  if (name && !name.value) name.value = state.client.full_name || '';
  if (phone && !phone.value) {
    if (window.KultPhone) window.KultPhone.setValue(phone, state.client.phone || '');
    else phone.value = state.client.phone || '';
  }
  if (address && !address.value) address.value = state.client.address || '';
}

async function renderAccountDialog() {
  const content = $('#accountContent');
  if (!content) return;
  content.innerHTML = '<p class="muted">Загрузка личного кабинета…</p>';
  let orders = [];
  try {
    const data = await clientApi('/orders');
    orders = data.orders || [];
    state.clientOrders = orders;
  } catch (error) {
    content.innerHTML = `<p class="muted">Не удалось загрузить заказы: ${escapeHtml(error.message)}</p>`;
    return;
  }
  const client = state.client || {};
  const spent = orders.reduce((sum, order) => sum + (Number(order.total) || 0), 0);
  const ordersHtml = orders.length
    ? orders.map((order) => `<div class="account-order">
        <div class="account-order__head">
          <strong>№ ${escapeHtml(order.order_number)}</strong>
          <span class="account-order__sum">${formatPrice(order.total)}</span>
        </div>
        <div class="account-order__meta">
          <span>${clientDate(order.created_at)}</span>
          <span>${escapeHtml(order.status_label || order.status)}</span>
          <span>${escapeHtml(order.payment_status_label || order.payment_status || '')}</span>
        </div>
        <p>${escapeHtml(clientItemSummary(order.items_summary) || 'Состав уточняется')}</p>
      </div>`).join('')
    : '<p class="muted">Заказов пока нет. Выберите букет в каталоге — он появится здесь.</p>';
  content.innerHTML = `
    <p class="eyebrow">Личный кабинет</p>
    <h2 id="accountTitle">${escapeHtml(client.full_name || 'Клиент')}</h2>
    <p class="muted">${escapeHtml(client.phone || '')}${client.email ? ` · ${escapeHtml(client.email)}` : ''}</p>
    <div class="account-stats">
      <div><span>Бонусы</span><strong>${Number(client.bonus_points || 0).toFixed(0)}</strong></div>
      <div><span>Заказов</span><strong>${orders.length}</strong></div>
      <div><span>Потрачено</span><strong>${formatPrice(spent)}</strong></div>
    </div>
    <div class="account-actions">
      <button class="btn btn--ghost" type="button" data-account-refresh>Обновить</button>
      <button class="btn btn--ghost" type="button" data-account-check-admin>Проверить доступ к админке</button>
      <button class="btn btn--dark" type="button" data-client-logout>Выйти</button>
    </div>
    <div class="account-access" id="accountAccessResult" hidden></div>
    <h3 class="account-orders__title">Мои заказы</h3>
    <div class="account-orders">${ordersHtml}</div>`;
}

async function openAccount() {
  if (state.client) {
    openDialog($('#accountDialog'));
    await renderAccountDialog();
  } else {
    pendingOrderIntent = null;
    openClientLogin();
  }
}

async function checkClientAdminAccess() {
  const box = $('#accountAccessResult');
  if (box) {
    box.hidden = false;
    box.className = 'account-access';
    box.textContent = 'Проверяем доступ…';
  }
  try {
    const response = await fetch('/api/admin/journal', {
      headers: { Authorization: `Bearer ${state.clientToken}` }
    });
    let data = {};
    try { data = await response.json(); } catch (error) { data = {}; }
    if (response.status === 403) {
      if (box) {
        box.classList.add('is-denied');
        box.textContent = 'Доступ запрещён: у клиента нет прав администратора. Попытка записана в журнал действий.';
      }
      showToast('Доступ к админке запрещён — попытка записана в журнал');
    } else if (response.ok) {
      if (box) {
        box.classList.add('is-allowed');
        box.textContent = 'Доступ разрешён (это не должно происходить для клиента).';
      }
    } else {
      if (box) box.textContent = data.error || `Сервер ответил кодом ${response.status}.`;
    }
  } catch (error) {
    if (box) box.textContent = `Не удалось проверить доступ: ${error.message}`;
  }
}

async function clientLogout() {
  try {
    await clientApi('/logout', { method: 'POST' });
  } catch (error) { /* ignore */ }
  clearClientAuth();
  closeDialog('accountDialog');
  showToast('Вы вышли из личного кабинета');
}

function setupPasswordToggles(root = document) {
  $$('[data-toggle-password]', root).forEach((button) => {
    if (button.dataset.bound === '1') return;
    button.dataset.bound = '1';
    const input = button.parentElement && button.parentElement.querySelector('input');
    if (!input) return;
    button.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(show));
      button.setAttribute('aria-label', show ? 'Скрыть пароль' : 'Показать пароль');
      button.title = show ? 'Скрыть пароль' : 'Показать пароль';
      input.focus({ preventScroll: true });
    });
  });
}

function setupClientAuth() {
  setupPasswordToggles();
  const accountButton = $('#accountButton');
  if (accountButton) accountButton.addEventListener('click', openAccount);
  const mobileAccount = $('#mobileAccountButton');
  if (mobileAccount) {
    mobileAccount.addEventListener('click', () => {
      closeMobileNav();
      openAccount();
    });
  }
  const loginForm = $('#clientLoginForm');
  if (loginForm) {
    loginForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const error = $('#clientLoginError');
      const button = loginForm.querySelector('button[type="submit"]');
      const username = loginForm.username.value.trim();
      const password = loginForm.password.value;
      if (button) button.disabled = true;
      try {
        try { localStorage.setItem(CLIENT_LAST_LOGIN_KEY, username); } catch (e) { /* ignore */ }
        let response;
        try {
          response = await fetch('/api/client/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
          });
        } catch (e) {
          throw new Error('Сервер с базой данных недоступен. Это статическая демо-версия сайта.');
        }
        let data = null;
        try { data = await response.json(); } catch (e) { data = null; }
        if (!data) {
          throw new Error('Личный кабинет работает только при запущенном сервере с базой данных. На GitHub Pages доступна демо-версия без входа.');
        }
        if (!response.ok || !data.ok) {
          if (data.cooldown || response.status === 429) startClientCooldown(data.seconds_left || 30);
          throw new Error(data.error || 'Не удалось войти');
        }
        const hasPendingOrder = Boolean(pendingOrderIntent);
        setClientAuth(data.token, data.client);
        if (error) error.hidden = true;
        prefillCheckoutForm();
        showToast(`Здравствуйте, ${state.client.full_name || 'клиент'}!`);
        if (hasPendingOrder) {
          closeDialog('clientLoginDialog');
          continuePendingOrder();
        } else {
          closeDialog('clientLoginDialog');
          openDialog($('#accountDialog'));
          await renderAccountDialog();
        }
      } catch (err) {
        if (error) {
          error.hidden = false;
          error.textContent = err.message || 'Не удалось войти';
        }
      } finally {
        if (button && !clientCooldownTimer) button.disabled = false;
      }
    });
  }
  const loginDialog = $('#clientLoginDialog');
  if (loginDialog) {
    $$('[data-auth-tab]', loginDialog).forEach((tab) => {
      tab.addEventListener('click', () => setAuthTab(tab.dataset.authTab));
    });
    loginDialog.addEventListener('close', () => {
      // если вход/регистрация не завершились — забываем отложенное оформление заказа
      if (!isClientLoggedIn()) pendingOrderIntent = null;
    });
  }

  const registerForm = $('#clientRegisterForm');
  if (registerForm) {
    registerForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const error = $('#clientRegisterError');
      const button = registerForm.querySelector('button[type="submit"]');
      const fullName = registerForm.full_name.value.trim();
      const phone = registerForm.phone.value.trim();
      const email = registerForm.email.value.trim();
      const login = registerForm.login.value.trim();
      const password = registerForm.password.value;

      const fail = (message, field) => {
        if (error) { error.hidden = false; error.textContent = message; }
        if (field && typeof field.focus === 'function') field.focus();
      };

      if (fullName.length < 2) { fail('Укажите имя и фамилию.', registerForm.full_name); return; }
      const normalizedPhone = window.KultPhone ? window.KultPhone.normalizePhone(phone) : '';
      if (!normalizedPhone) {
        fail('Введите белорусский номер телефона в формате +375 (29) 123-45-67.', registerForm.phone);
        return;
      }
      if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { fail('Проверьте адрес e-mail.', registerForm.email); return; }
      if (!/^[A-Za-z0-9_.\-]{3,50}$/.test(login)) {
        fail('Логин — от 3 до 50 символов: латиница, цифры, точка, дефис или подчёркивание.', registerForm.login);
        return;
      }
      if (password.length < 6) { fail('Пароль должен быть не короче 6 символов.', registerForm.password); return; }

      if (button) button.disabled = true;
      if (error) { error.hidden = true; error.textContent = ''; }
      try {
        let response;
        try {
          response = await fetch('/api/client/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ full_name: fullName, phone: normalizedPhone, email, login, password })
          });
        } catch (e) {
          throw new Error('Сервер с базой данных недоступен. Регистрация работает при запущенном сервере.');
        }
        let data = null;
        try { data = await response.json(); } catch (e) { data = null; }
        if (!data) throw new Error('Сервер не вернул ответ. Попробуйте ещё раз.');
        if (!response.ok || !data.ok) throw new Error(data.error || 'Не удалось зарегистрироваться');

        const hasPendingOrder = Boolean(pendingOrderIntent);
        setClientAuth(data.token, data.client);
        registerForm.reset();
        showToast(`Добро пожаловать, ${state.client.full_name || 'клиент'}!`);
        closeDialog('clientLoginDialog');
        prefillCheckoutForm();
        if (hasPendingOrder) {
          continuePendingOrder();
        } else {
          openDialog($('#accountDialog'));
          await renderAccountDialog();
        }
      } catch (err) {
        if (error) { error.hidden = false; error.textContent = err.message || 'Не удалось зарегистрироваться'; }
      } finally {
        if (button) button.disabled = false;
      }
    });
  }

  const accountContent = $('#accountContent');
  if (accountContent) {
    accountContent.addEventListener('click', (event) => {
      if (event.target.closest('[data-client-logout]')) { clientLogout(); return; }
      if (event.target.closest('[data-account-check-admin]')) { checkClientAdminAccess(); return; }
      if (event.target.closest('[data-account-refresh]')) { renderAccountDialog(); return; }
    });
  }
  window.addEventListener('storage', (event) => {
    if (event.key === CART_KEY) {
      state.cart = loadCart();
      renderCart();
      bumpCartButton();
    }
    if (event.key === CLIENT_TOKEN_KEY) {
      state.clientToken = event.newValue || '';
      if (state.clientToken) loadClientAuth();
      else { state.client = null; renderAccountButton(); }
    }
    if (event.key === FAV_KEY) {
      state.favorites = new Set(safeStorage.get(FAV_KEY, []));
      renderCatalog(false);
    }
  });
  loadClientAuth();
}

/* ---------- dialogs ---------- */
function updateScrollLock() {
  const hasOpenDialog = Boolean(document.querySelector('dialog[open]'));
  document.body.classList.toggle('no-scroll', hasOpenDialog);
}

function openDialog(dialog) {
  if (!dialog) return;
  $$('dialog[open]').forEach((open) => {
    if (open !== dialog) open.close();
  });
  if (!dialog.open) dialog.showModal();
  updateScrollLock();
}

function closeDialog(id) {
  const dialog = typeof id === 'string' ? document.getElementById(id) : id;
  if (dialog && dialog.open) dialog.close();
  updateScrollLock();
}

function setupDialogs() {
  $$('dialog').forEach((dialog) => {
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener('close', updateScrollLock);
  });
}

/* ---------- toast ---------- */
function showToast(message) {
  const toast = $('#toast');
  const text = $('#toastText');
  if (!toast || !text) return;
  text.textContent = message;
  toast.classList.add('is-visible');
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove('is-visible'), 3200);
}

/* ---------- tabs ---------- */
const TAB_TITLES = {
  about: 'Культ цветов — цветочная мастерская в Минске',
  catalog: 'Каталог букетов — Культ цветов',
  delivery: 'Доставка и оплата — Культ цветов'
};

function setTab(name, options = {}) {
  if (!['about', 'catalog', 'delivery'].includes(name)) name = 'about';
  const { updateHash = true, scroll = true } = options;
  state.tab = name;

  $$('.tab-panel').forEach((panel) => {
    const active = panel.dataset.panel === name;
    panel.classList.toggle('is-active', active);
    panel.hidden = !active;
  });

  $$('.nav__link, .mobile-nav__link').forEach((link) => {
    const active = link.dataset.tab === name;
    link.classList.toggle('is-active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });

  document.title = TAB_TITLES[name];
  if (updateHash) {
    const hash = `#${name}`;
    if (window.location.hash !== hash) {
      try {
        history.pushState({ tab: name }, '', hash);
      } catch (error) { /* file:// */ }
    }
  }
  if (scroll) window.scrollTo(0, 0);

  closeMobileNav();
  window.setTimeout(() => observeReveals(), 40);
}

function closeMobileNav() {
  const nav = $('#mobileNav');
  const burger = $('#burger');
  if (!nav || !burger) return;
  nav.classList.remove('is-open');
  burger.setAttribute('aria-expanded', 'false');
  burger.setAttribute('aria-label', 'Открыть меню');
}

/* ---------- reveal & counters ---------- */
let revealObserver;
let statObserver;

function observeReveals() {
  if (!revealObserver) return;
  $$('.reveal:not(.is-visible)').forEach((element) => revealObserver.observe(element));
}

function setupReveals() {
  if (!('IntersectionObserver' in window)) {
    $$('.reveal').forEach((element) => element.classList.add('is-visible'));
    return;
  }
  revealObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.add('is-visible');
      revealObserver.unobserve(entry.target);
    });
  }, { threshold: 0.12, rootMargin: '0px 0px -36px 0px' });

  $$('.reveal').forEach((element) => revealObserver.observe(element));

  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduced) return;

  statObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      animateCount(entry.target);
      statObserver.unobserve(entry.target);
    });
  }, { threshold: 0.55 });

  $$('[data-count]').forEach((element) => statObserver.observe(element));
}

function animateCount(element) {
  const target = Number(element.dataset.count);
  const decimals = Number(element.dataset.decimals || 0);
  const duration = 1300;
  const start = performance.now();

  const format = (value) => {
    if (decimals > 0) return value.toFixed(decimals).replace('.', ',');
    return new Intl.NumberFormat('ru-RU').format(Math.round(value));
  };

  const frame = (now) => {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    element.textContent = format(target * eased);
    if (progress < 1) requestAnimationFrame(frame);
    else element.textContent = format(target);
  };
  requestAnimationFrame(frame);
}

/* ---------- petals ---------- */
function setupPetals() {
  const container = $('#petals');
  if (!container) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  for (let index = 0; index < 14; index += 1) {
    const petal = document.createElement('span');
    petal.className = 'petal';
    const size = 8 + Math.random() * 12;
    petal.style.left = `${Math.random() * 100}%`;
    petal.style.width = `${size}px`;
    petal.style.height = `${size}px`;
    petal.style.animationDuration = `${11 + Math.random() * 12}s`;
    petal.style.animationDelay = `${-Math.random() * 18}s`;
    petal.style.opacity = `${0.25 + Math.random() * 0.45}`;
    container.appendChild(petal);
  }
}

/* ---------- forms ---------- */
function setupDates() {
  const today = getTodayISO();
  ['deliveryDate', 'checkoutDate'].forEach((id) => {
    const input = document.getElementById(id);
    if (!input) return;
    input.min = today;
    if (!input.value) input.value = today;
  });
}

function populateDeliverySelect() {
  const select = $('#deliveryBouquet');
  if (!select) return;
  select.innerHTML = '<option value="">Выберите букет</option>' + BOUQUETS.map((product) =>
    `<option value="${product.id}">${escapeHtml(product.name)} — ${formatPrice(product.price)}</option>`
  ).join('');
}

function makeOrderNumber() {
  const now = new Date();
  const date = [now.getFullYear().toString().slice(-2), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('');
  return `KC-${date}-${Math.floor(1000 + Math.random() * 8999)}`;
}

/* Отправляет заказ на сервер, который пишет его в базу данных.
   Оформление доступно только вошедшему клиенту: токен уходит в Authorization.
   Если сервер базы недоступен (сайт открыт без него), возвращает null —
   тогда заказ оформляется как раньше, без записи в базу.
   Если сервер отклонил токен (401), выбрасывает ошибку со status = 401. */
async function submitOrderToDb(payload) {
  const headers = { 'Content-Type': 'application/json' };
  if (state.clientToken) headers.Authorization = `Bearer ${state.clientToken}`;
  let response;
  try {
    response = await fetch('/api/order', {
      method: 'POST',
      headers,
      body: JSON.stringify(payload)
    });
  } catch (networkError) {
    /* Сервер базы недоступен (сайт открыт без него) — оформляем локально. */
    return null;
  }
  let data = null;
  try { data = await response.json(); } catch (error) { data = null; }
  if (response.status === 401) {
    const authError = new Error((data && data.error) || 'Требуется вход в личный кабинет');
    authError.status = 401;
    authError.data = data;
    throw authError;
  }
  if (!response.ok) {
    const serverError = new Error((data && data.error) || 'Не удалось сохранить заказ в базе данных');
    serverError.status = response.status;
    serverError.data = data;
    throw serverError;
  }
  return data && data.ok ? data : null;
}

/* Текст о том, как заказ изменил значения в базе (остатки и бонусы). */
function describeDbChanges(saved) {
  const lines = saved.items.map((line) =>
    `<span class="db-note__line">«${escapeHtml(line.name)}»: остаток ${line.stock_before} → ${line.stock_after}</span>`);
  const bonus = saved.client && saved.client.bonus_after > saved.client.bonus_before
    ? `<span class="db-note__line">Бонусов начислено: <strong>${saved.client.bonus_after - saved.client.bonus_before}</strong> (${saved.client.bonus_before} → ${saved.client.bonus_after})</span>`
    : '';
  return `<span class="db-note__title">Заказ записан в базу данных</span>${lines.join('')}${bonus}`;
}

const formValue = (data, name) => String(data.get(name) || '').trim();

function setupForms() {
  if (window.KultPhone) window.KultPhone.attachAll(document);

  const deliveryForm = $('#deliveryOrderForm');
  const deliverySuccess = $('#deliverySuccess');
  if (deliveryForm) {
    deliveryForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!deliveryForm.reportValidity()) return;
      if (!requireClientForOrder({ type: 'delivery' }, 'Чтобы оформить заказ, войдите в личный кабинет или зарегистрируйтесь. После входа заявка отправится автоматически.')) return;

      const data = new FormData(deliveryForm);
      let saved = null;
      try {
        saved = await submitOrderToDb({
          name: formValue(data, 'name'),
          phone: formValue(data, 'phone'),
          address: formValue(data, 'address'),
          date: formValue(data, 'date'),
          time: formValue(data, 'time'),
          comment: formValue(data, 'comment'),
          items: [{ code: formValue(data, 'bouquet'), size: 'classic', qty: 1 }]
        });
      } catch (error) {
        if (error && error.status === 401) {
          clearClientAuth();
          requireClientForOrder({ type: 'delivery' }, 'Сессия истекла — войдите снова, чтобы отправить заявку.');
          return;
        }
        showToast(error && error.message ? error.message : 'Не удалось сохранить заявку — попробуйте ещё раз', 'error');
        return;
      }

      const number = saved && saved.order_no ? saved.order_no : makeOrderNumber();
      const paragraph = deliverySuccess ? deliverySuccess.querySelector('p') : null;
      if (paragraph) {
        paragraph.innerHTML = `Номер заявки — <strong>№ ${number}</strong>. Флорист свяжется с вами в течение 15 минут, чтобы подтвердить состав, адрес и время доставки.`;
      }
      const dbNote = $('#deliveryDb');
      if (dbNote) {
        if (saved) {
          dbNote.innerHTML = describeDbChanges(saved);
          dbNote.hidden = false;
        } else {
          dbNote.hidden = true;
        }
      }
      deliveryForm.hidden = true;
      if (deliverySuccess) deliverySuccess.hidden = false;
      showToast(saved ? 'Заявка сохранена в базе данных' : 'Заявка отправлена — скоро свяжемся');
    });
  }

  const deliveryReset = $('#deliveryReset');
  if (deliveryReset && deliveryForm && deliverySuccess) {
    deliveryReset.addEventListener('click', () => {
      deliverySuccess.hidden = true;
      deliveryForm.hidden = false;
      deliveryForm.reset();
      setupDates();
    });
  }

  const checkoutForm = $('#checkoutForm');
  if (checkoutForm) {
    checkoutForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!checkoutForm.reportValidity()) return;
      if (!state.cart.length) {
        closeDialog('checkoutDialog');
        showToast('Корзина пуста — выберите букет в каталоге');
        return;
      }
      if (!requireClientForOrder({ type: 'checkout' })) return;

      const data = new FormData(checkoutForm);
      const submitButton = checkoutForm.querySelector('button[type="submit"]');
      if (submitButton) submitButton.disabled = true;

      let saved = null;
      try {
        saved = await submitOrderToDb({
          name: formValue(data, 'name'),
          phone: formValue(data, 'phone'),
          address: formValue(data, 'address'),
          date: formValue(data, 'date'),
          time: formValue(data, 'time'),
          comment: formValue(data, 'comment'),
          payment: formValue(data, 'payment'),
          items: state.cart.map((item) => ({ code: item.id, size: item.size, qty: item.qty }))
        });
      } catch (error) {
        if (submitButton) submitButton.disabled = false;
        if (error && error.status === 401) {
          clearClientAuth();
          requireClientForOrder({ type: 'checkout' }, 'Сессия истекла — войдите снова, чтобы завершить оформление заказа.');
          return;
        }
        showToast(error && error.message ? error.message : 'Не удалось сохранить заказ — попробуйте ещё раз', 'error');
        return;
      }

      if (submitButton) submitButton.disabled = false;

      const number = saved && saved.order_no ? saved.order_no : makeOrderNumber();
      const successOrder = $('#successOrder');
      if (successOrder) successOrder.textContent = number;

      const dbNote = $('#successDb');
      if (dbNote) {
        if (saved) {
          dbNote.innerHTML = describeDbChanges(saved);
          dbNote.hidden = false;
        } else {
          dbNote.hidden = true;
        }
      }

      const totals = cartTotals();
      trackCartEvent('checkout', {
        code: state.cart[0] ? state.cart[0].id : null,
        size: state.cart[0] ? state.cart[0].size : 'classic',
        qty: 1,
        price: totals.total
      });

      state.cart = [];
      saveCart();
      renderCart();
      checkoutForm.reset();
      setupDates();

      closeDialog('checkoutDialog');
      openDialog($('#successDialog'));
      showToast(saved ? 'Заказ сохранён в базе данных' : 'Заказ оформлен — флорист на связи');
    });
  }

  const subscribe = $('#subscribeForm');
  if (subscribe) {
    subscribe.addEventListener('submit', (event) => {
      event.preventDefault();
      const email = $('#subscribeEmail');
      if (!email || !email.checkValidity() || !email.value.trim()) {
        if (email) email.reportValidity();
        return;
      }
      showToast('Спасибо! Будем писать о цветах');
      subscribe.reset();
    });
  }
}

/* ---------- FAQ ---------- */
function setupAccordion() {
  $$('.accordion__trigger').forEach((trigger) => {
    trigger.addEventListener('click', () => {
      const item = trigger.closest('.accordion__item');
      const wasOpen = item.classList.contains('is-open');
      $$('.accordion__item').forEach((entry) => {
        entry.classList.remove('is-open');
        const button = $('.accordion__trigger', entry);
        if (button) button.setAttribute('aria-expanded', 'false');
      });
      if (!wasOpen) {
        item.classList.add('is-open');
        trigger.setAttribute('aria-expanded', 'true');
      }
    });
  });
}

/* ---------- header / mobile nav ---------- */
function setupHeader() {
  const header = $('#siteHeader');
  const burger = $('#burger');
  const mobileNav = $('#mobileNav');

  window.addEventListener('scroll', () => {
    if (header) header.classList.toggle('is-scrolled', window.scrollY > 12);
  }, { passive: true });

  if (burger && mobileNav) {
    burger.addEventListener('click', () => {
      const open = mobileNav.classList.toggle('is-open');
      burger.setAttribute('aria-expanded', String(open));
      burger.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
    });
    document.addEventListener('click', (event) => {
      if (!header || !header.contains(event.target)) closeMobileNav();
    });
    window.addEventListener('resize', () => {
      if (window.innerWidth > 1000) closeMobileNav();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closeMobileNav();
    });
  }
}

/* ---------- filters ---------- */
function setupFilters() {
  const occasion = $('#occasionChips');
  const type = $('#typeChips');

  if (occasion) {
    occasion.innerHTML = OCCASIONS.map((item) =>
      `<button class="chip" type="button" data-value="${item.id}" aria-pressed="false">${item.label}</button>`
    ).join('');
    occasion.addEventListener('click', (event) => {
      const chip = event.target.closest('.chip');
      if (!chip) return;
      state.category = chip.dataset.value;
      renderCatalog();
    });
  }

  if (type) {
    type.innerHTML = FLOWER_TYPES.map((item) =>
      `<button class="chip" type="button" data-value="${item.id}" aria-pressed="false">${item.label}</button>`
    ).join('');
    type.addEventListener('click', (event) => {
      const chip = event.target.closest('.chip');
      if (!chip) return;
      state.type = chip.dataset.value;
      renderCatalog();
    });
  }

  const search = $('#searchInput');
  if (search) {
    search.addEventListener('input', () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(() => {
        state.search = search.value;
        renderCatalog();
      }, 160);
    });
  }

  const price = $('#priceFilter');
  if (price) price.addEventListener('change', () => { state.price = price.value; renderCatalog(); });

  const sort = $('#sortFilter');
  if (sort) sort.addEventListener('change', () => { state.sort = sort.value; renderCatalog(); });

  const reset = $('#resetFilters');
  if (reset) reset.addEventListener('click', resetAllFilters);

  const favFilter = $('#favFilter');
  if (favFilter) {
    favFilter.addEventListener('click', () => {
      state.showFavorites = !state.showFavorites;
      renderCatalog();
    });
  }

  const emptyReset = $('#emptyReset');
  if (emptyReset) emptyReset.addEventListener('click', resetAllFilters);
}

/* ---------- global clicks ---------- */
function setupGlobalClicks() {
  document.addEventListener('click', (event) => {
    const closer = event.target.closest('[data-close-dialog]');
    if (closer) closeDialog(closer.dataset.closeDialog);

    const tab = event.target.closest('[data-tab]');
    if (tab) {
      event.preventDefault();
      setTab(tab.dataset.tab);
    }

    const goCatalog = event.target.closest('[data-go-catalog]');
    if (goCatalog) {
      closeDialog('cartDialog');
      setTab('catalog');
    }

    const openButton = event.target.closest('[data-open-bouquet]');
    if (openButton) {
      event.preventDefault();
      openBouquet(openButton.dataset.openBouquet);
    }

    const addButton = event.target.closest('[data-add]');
    if (addButton) {
      event.preventDefault();
      addToCart(addButton.dataset.add);
    }

    const favorite = event.target.closest('[data-favorite]');
    if (favorite) {
      event.preventDefault();
      toggleFavorite(favorite.dataset.favorite);
    }

    const privacy = event.target.closest('[data-open-privacy]');
    if (privacy) {
      event.preventDefault();
      const dialog = $('#privacyDialog');
      if (dialog && !dialog.open) dialog.showModal();
      updateScrollLock();
    }
  });

  const sizeOptions = $('#sizeOptions');
  if (sizeOptions) {
    sizeOptions.addEventListener('click', (event) => {
      const button = event.target.closest('[data-size]');
      if (!button) return;
      state.activeSize = button.dataset.size;
      updateBouquetSize();
    });
  }

  const addToCartBtn = $('#addToCartBtn');
  if (addToCartBtn) {
    addToCartBtn.addEventListener('click', () => {
      if (!state.activeBouquet) return;
      addToCart(state.activeBouquet.id, state.activeSize);
    });
  }

  const cartButton = $('#cartButton');
  if (cartButton) cartButton.addEventListener('click', openCart);

  const checkoutBtn = $('#checkoutBtn');
  if (checkoutBtn) checkoutBtn.addEventListener('click', openCheckout);

  const cartItems = $('#cartItems');
  if (cartItems) {
    cartItems.addEventListener('click', (event) => {
      const minus = event.target.closest('[data-cart-minus]');
      if (minus) {
        changeCartQty(minus.dataset.cartMinus, -1);
        return;
      }
      const plus = event.target.closest('[data-cart-plus]');
      if (plus) {
        changeCartQty(plus.dataset.cartPlus, 1);
        return;
      }
      const remove = event.target.closest('[data-cart-remove]');
      if (remove) removeCartItem(remove.dataset.cartRemove);
    });
  }
}

function syncHeroCard() {
  const card = $('.hero__card');
  if (!card) return;
  const product = productById(card.dataset.openBouquet || 'pudrovy-rassvet');
  if (!product) return;
  const img = $('.hero__card-photo img', card);
  const name = $('strong', card);
  const meta = $('.hero__card-text > span:last-child', card);
  if (img && product.image) {
    img.src = product.image;
    img.alt = `Букет «${product.name}»`;
  }
  if (name) name.textContent = product.name;
  if (meta) {
    meta.textContent = `${product.stems} ${plural(product.stems, 'стебель', 'стебля', 'стеблей')} · ${formatPrice(product.price)}`;
  }
}

/* ---------- init ---------- */
async function init() {
  await loadCatalogFromDb();

  state.cart = loadCart();
  state.favorites = new Set(safeStorage.get(FAV_KEY, []));

  setupDialogs();
  setupDates();
  populateDeliverySelect();
  setupFilters();
  syncHeroCard();
  renderFeatured();
  renderCatalog(false);
  renderCart();
  setupReveals();
  setupPetals();
  setupAccordion();
  setupForms();
  setupHeader();
  setupGlobalClicks();
  setupClientAuth();

  const year = $('#year');
  if (year) year.textContent = new Date().getFullYear();

  const hash = window.location.hash.replace('#', '');
  const initial = ['about', 'catalog', 'delivery'].includes(hash) ? hash : (hash === 'deliveryForm' ? 'delivery' : 'about');
  setTab(initial, { updateHash: false, scroll: false });

  if (hash === 'deliveryForm') {
    window.setTimeout(() => {
      const form = document.getElementById('deliveryForm');
      if (form) form.scrollIntoView({ block: 'start' });
    }, 80);
  }

  window.addEventListener('popstate', () => {
    const next = window.location.hash.replace('#', '');
    const name = ['about', 'catalog', 'delivery'].includes(next) ? next : 'about';
    setTab(name, { updateHash: false });
  });

  startRealtimeCatalogSync();
}

init();
