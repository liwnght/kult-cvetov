/* ============================================================
   КУЛЬТ ЦВЕТОВ — админ-панель (vanilla JS)
   ============================================================ */
'use strict';

const API = '/api/admin';
const $ = (selector, context = document) => context.querySelector(selector);
const $$ = (selector, context = document) => Array.from(context.querySelectorAll(selector));

const state = {
  token: sessionStorage.getItem('kult_admin_token') || '',
  user: null,
  route: 'dashboard',
  data: {},
  orderFilter: 'all',
  orderQuery: '',
  bouquetQuery: '',
  clientQuery: '',
  journalSection: '',
  journalUser: '',
  journalRole: '',
  autoTimer: null,
  lastLiveId: null,
  syncRev: 0
};

function isAdmin() { return state.user?.role === 'admin'; }
function roleLabel(role = state.user?.role) { return role === 'admin' ? 'Администратор' : 'Менеджер'; }
function defaultRoute() { return isAdmin() ? 'dashboard' : 'orders'; }

/* ---------- formatting ---------- */
const moneyKeys = new Set(['revenue', 'total', 'price', 'total_spent', 'avg_check', 'stock_value', 'unit_price', 'line_total', 'subtotal', 'delivery_price', 'delivery_fee', 'discount', 'discount_amount', 'revenue_byn', 'avg_check_byn']);
const moneyFmt = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
const intFmt = new Intl.NumberFormat('ru-RU');

function fmtMoney(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return `${moneyFmt.format(n)} BYN`;
}
function fmtInt(value) {
  const n = Number(value);
  return Number.isFinite(n) ? intFmt.format(n) : '—';
}
function fmtDate(value, withTime = true) {
  if (!value) return '—';
  const text = String(value).replace(' ', 'T');
  const d = new Date(text);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString('ru-RU', withTime
    ? { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' }
    : { day: '2-digit', month: '2-digit', year: '2-digit' });
}
function fmtTime(value) {
  if (!value) return '—';
  const d = new Date(String(value).replace(' ', 'T'));
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
}
function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}
function escapeAttr(value) { return escapeHtml(value); }
function yesNo(value) { return value ? 'Да' : 'Нет'; }
function parseJson(value, fallback = []) {
  if (Array.isArray(value)) return value;
  if (!value) return fallback;
  try { return JSON.parse(value); } catch { return fallback; }
}
function shortSession(id) {
  const s = String(id || '');
  return s.length > 16 ? `${s.slice(0, 10)}…${s.slice(-4)}` : s;
}

const statusLabels = {
  all: 'Все',
  new: 'Новый',
  confirmed: 'Подтверждён',
  assembling: 'Собирается',
  delivering: 'В доставке',
  done: 'Выполнен',
  completed: 'Выполнен',
  cancelled: 'Отменён'
};
const paymentLabels = { card: 'Карта', cash: 'Наличные', erip: 'ЕРИП', pending: 'Ожидает', paid: 'Оплачен', refunded: 'Возврат' };
const eventLabels = { view: 'просмотр', add: 'в корзину', update: 'изменение', remove: 'удаление', clear: 'очистка', checkout: 'оформление', open_checkout: 'оформление', quick_order: 'быстрый заказ' };
const deliveryLabels = { courier: 'Курьер', pickup: 'Самовывоз', post: 'Почта' };
const sourceLabels = { site: 'Сайт', admin: 'Панель', phone: 'Телефон' };
const sizeLabels = { classic: 'Классический', grand: 'Большой', lux: 'Люкс' };
const sizeMultipliers = { classic: 1.0, grand: 1.35, lux: 1.70 };
const journalSectionLabels = { orders: 'Заказы', clients: 'Клиенты', bouquets: 'Каталог', reviews: 'Отзывы', settings: 'Настройки', auth: 'Авторизация', access: 'Права доступа', database: 'База данных' };
const journalRoleLabels = { admin: 'Администратор', client: 'Клиент', manager: 'Менеджер' };
const journalActionLabels = {
  create: 'создал(а)', update: 'изменил(а)', archive: 'снял(а) с продажи',
  status: 'сменил(а) статус', discount: 'изменил(а) скидку',
  publish: 'опубликовал(а)', unpublish: 'снял(а) с публикации', delete: 'удалил(а)',
  item_add: 'добавил(а) позицию', item_update: 'изменил(а) количество', item_remove: 'убрал(а) позицию',
  login: 'вход в систему', access_denied: 'отказ в доступе',
  create_order: 'создал(а) заказ', update_order: 'изменил(а) заказ',
  create_bouquet: 'создал(а) букет', update_bouquet: 'изменил(а) букет', delete_bouquet: 'удалил(а) букет',
  create_client: 'создал(а) клиента', update_client: 'изменил(а) клиента',
  moderate_review: 'проверил(а) отзыв', update_settings: 'изменил(а) настройки',
  stock: 'изменил(а) остаток', init: 'инициализировал(а) базу'
};

function badge(text, cls = '') { return `<span class="badge ${cls}">${escapeHtml(text)}</span>`; }
function statusBadge(status) { return badge(statusLabels[status] || status, `badge--${status}`); }
function stockBadge(stock) {
  const n = Number(stock) || 0;
  if (n <= 0) return badge('нет', 'badge--stock-zero');
  if (n <= 10) return badge(`${n} · мало`, 'badge--stock-low');
  return badge(String(n), 'badge--stock-ok');
}
function stars(rating) {
  const n = Math.max(1, Math.min(5, Number(rating) || 5));
  return `<span class="stars">${'★'.repeat(n)}${'☆'.repeat(5 - n)}</span>`;
}
function colLabel(key) {
  const labels = {
    category_code: 'Код категории', category_label: 'Категория', sold_qty: 'Продано', revenue: 'Выручка',
    orders_count: 'Заказов', id: '№', code: 'Код', name: 'Название', price: 'Цена', stock: 'Остаток',
    stock_value: 'Стоимость остатка', month: 'Месяц', day: 'День', avg_check: 'Средний чек',
    client_name: 'Клиент', client_id: 'Номер клиента', full_name: 'Клиент', phone: 'Телефон',
    email: 'Электронная почта', address: 'Адрес', bonus_points: 'Бонусы', total_spent: 'Потрачено',
    last_order_at: 'Последний заказ', level: 'Уровень',
    rating: 'Оценка', title: 'Заголовок', body: 'Текст', created_at: 'Дата', bouquet_name: 'Букет',
    bouquet_code: 'Код букета', event_type: 'Событие', session_id: 'Сессия', qty: 'Кол-во',
    size_code: 'Размер', page: 'Страница', order_no: 'Номер', status: 'Статус',
    payment_method: 'Оплата', payment_status: 'Статус оплаты', item_count: 'Позиций',
    delivery_address: 'Адрес доставки', delivery_date: 'Дата доставки', time_slot: 'Интервал',
    comment: 'Комментарий', updated_at: 'Обновлён', items_count: 'Позиций', total: 'Сумма',
    unit_price: 'Цена', line_total: 'Сумма', image: 'Фото', is_featured: 'Хит', is_active: 'Активен',
    old_price: 'Старая цена', stems: 'Стеблей', height: 'Высота', vase_life: 'Стойкость', mood: 'Настроение',
    order: 'Заказ', order_id: '№', subtotal: 'Промежуточная сумма', delivery_fee: 'Доставка',
    stock_qty: 'Остаток', history_rows: 'Записей в истории', last_history: 'Последняя запись',
    old_status: 'Прежний статус', new_status: 'Новый статус', changed_by: 'Кто изменил',
    note: 'Примечание', changed_at: 'Когда изменён', blocked: 'Изменение запрещено',
    month_period: 'Месяц', total_orders: 'Заказов', revenue_byn: 'Выручка, BYN',
    avg_check_byn: 'Средний чек, BYN', order_number: 'Номер заказа',
    delivery_method: 'Способ доставки', bouquets: 'Букеты', recipient_name: 'Получатель',
    recipient_phone: 'Телефон получателя', card_text: 'Открытка', source: 'Источник',
    city: 'Город', discount_pct: 'Скидка, %', notes: 'Примечание', login: 'Логин',
    last_login_at: 'Последний вход', client_phone: 'Телефон клиента',
    client_email: 'Электронная почта клиента', zone_name: 'Зона доставки',
    delivery_slot: 'Интервал доставки', is_anonymous: 'Анонимный заказ',
    discount_amount: 'Скидка', bouquets_qty: 'Букетов', items_summary: 'Состав заказа'
  };
  return labels[key] || key;
}
function humanizeSizes(value) {
  const names = { S: 'маленький', M: 'средний', L: 'большой' };
  return String(value).replace(/\(([SML]) (×)/g, (_, code, times) => `(${names[code]} ${times}`);
}
function formatCell(key, value) {
  if (value === null || value === undefined || value === '') return '—';
  if (moneyKeys.has(key)) return fmtMoney(value);
  if (key === 'items_summary' || key === 'bouquets') return escapeHtml(humanizeSizes(value));
  if (key === 'rating') return stars(value);
  if (key === 'created_at' || key === 'updated_at' || key === 'last_order_at' || key === 'last_seen' || key === 'started_at') return fmtDate(value);
  if (key === 'delivery_date') return fmtDate(value, false);
  if (key === 'status') return statusBadge(value);
  if (key === 'payment_method' || key === 'payment_status') return escapeHtml(paymentLabels[value] || value);
  if (key === 'delivery_method') return escapeHtml(deliveryLabels[value] || value);
  if (key === 'source') return escapeHtml(sourceLabels[value] || value);
  if (key === 'event_type') return badge(eventLabels[value] || value, `badge--event-${value}`);
  if (key === 'is_featured' || key === 'is_active' || key === 'is_published' || key === 'is_anonymous') return yesNo(value);
  if (typeof value === 'object') return escapeHtml(JSON.stringify(value));
  return escapeHtml(value);
}
function reportTable(rows) {
  if (!Array.isArray(rows) || !rows.length) return '<div class="empty">Нет данных</div>';
  const cols = Object.keys(rows[0]);
  return `<div class="table-wrap"><table><thead><tr>${cols.map((c) => `<th>${escapeHtml(colLabel(c))}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${cols.map((c) => `<td>${formatCell(c, row[c])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

/* ---------- API ---------- */
async function api(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const response = await fetch(`${API}${path}`, { ...options, headers });
  if (response.status === 401) {
    clearAuth();
    showLogin('Сессия истекла — войдите заново');
    throw new Error('Требуется авторизация');
  }
  let data = {};
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok || data.ok === false) throw new Error(data.error || `Ошибка ${response.status}`);
  return data;
}

/* ---------- auth ---------- */
function clearAuth() {
  state.token = '';
  state.user = null;
  sessionStorage.removeItem('kult_admin_token');
  sessionStorage.removeItem('kult_admin_user');
}
function showLogin(message = '') {
  $('#loginView').hidden = false;
  $('#appView').hidden = true;
  document.title = 'Культ цветов — вход в панель';
  const brandRole = $('#brandRole');
  if (brandRole) brandRole.textContent = 'панель управления';
  stopAutoRefresh();
  const error = $('#loginError');
  if (error) {
    error.hidden = !message;
    error.textContent = message;
  }
  restoreLoginCooldown();
}
function showApp() {
  $('#loginView').hidden = true;
  $('#appView').hidden = false;
  applyRoleUI();
}
function applyRoleUI() {
  const admin = isAdmin();
  const user = state.user || { username: 'manager', full_name: 'Менеджер', role: 'manager' };
  const displayName = user.full_name || user.username || 'Пользователь';
  document.title = admin ? 'Культ цветов — панель администратора' : 'Культ цветов — панель менеджера';
  const brandRole = $('#brandRole');
  if (brandRole) brandRole.textContent = admin ? 'панель администратора' : 'панель менеджера';
  const chip = $('#userChip');
  if (chip) {
    chip.innerHTML = `<span class="user-chip__avatar">${escapeHtml(displayName.slice(0, 1).toUpperCase())}</span><span class="user-chip__name">${escapeHtml(displayName)}<small>${roleLabel(user.role)}</small></span>`;
  }
  $$('.nav__item').forEach((item) => {
    const route = routes[item.dataset.route];
    const allowed = Boolean(route && route.roles.includes(user.role));
    item.hidden = !allowed;
    item.style.display = allowed ? '' : 'none';
  });
  const adminLabel = $('#navAdminLabel');
  if (adminLabel) {
    adminLabel.hidden = !admin;
    adminLabel.style.display = admin ? '' : 'none';
  }
}
let loginCooldownTimer = null;
function startLoginCooldown(seconds) {
  const form = $('#loginForm');
  const button = form ? form.querySelector('button[type="submit"]') : null;
  const error = $('#loginError');
  let left = Math.max(0, Number(seconds) || 0);
  if (loginCooldownTimer) clearInterval(loginCooldownTimer);
  const tick = () => {
    if (left <= 0) {
      clearInterval(loginCooldownTimer);
      loginCooldownTimer = null;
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
  loginCooldownTimer = setInterval(tick, 1000);
}
async function restoreLoginCooldown() {
  const last = localStorage.getItem('kult_last_staff_login') || 'admin';
  try {
    const res = await fetch(`/api/auth/status?scope=staff&username=${encodeURIComponent(last)}`, { cache: 'no-store' });
    const data = await res.json();
    if (data.ok && data.locked) startLoginCooldown(data.seconds_left);
  } catch { /* ignore */ }
}
async function doLogin(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const error = $('#loginError');
  const button = form.querySelector('button[type="submit"]');
  if (button) button.disabled = true;
  try {
    const username = form.username.value.trim();
    localStorage.setItem('kult_last_staff_login', username);
    let response;
    try {
      response = await fetch(`${API}/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          username,
          password: form.password.value
        })
      });
    } catch (e) {
      throw new Error('Сервер с базой данных недоступен. Это статическая демо-версия панели на GitHub Pages.');
    }
    let data = null;
    try { data = await response.json(); } catch (e) { data = null; }
    if (!data) {
      throw new Error('Вход в панель работает только при запущенном сервере с базой данных. На GitHub Pages доступна только демо-версия интерфейса.');
    }
    if (!response.ok || !data.ok) {
      if (data.cooldown || response.status === 429) startLoginCooldown(data.seconds_left || 30);
      throw new Error(data.error || 'Не удалось войти');
    }
    state.token = data.token;
    state.user = data.user;
    sessionStorage.setItem('kult_admin_token', data.token);
    sessionStorage.setItem('kult_admin_user', JSON.stringify(data.user));
    if (error) error.hidden = true;
    showApp();
    await navigate(defaultRoute());
  } catch (err) {
    if (error) {
      error.hidden = false;
      error.textContent = err.message || 'Не удалось войти';
    }
  } finally {
    if (button && !loginCooldownTimer) button.disabled = false;
  }
}
async function logout(send = true) {
  try { if (send && state.token) await api('/logout', { method: 'POST' }); } catch { /* ignore */ }
  clearAuth();
  showLogin();
}

/* ---------- toast / modal ---------- */
let toastTimer = null;
function toast(message, type = 'ok') {
  const node = $('#toast');
  if (!node) return;
  node.textContent = message;
  node.classList.toggle('is-error', type === 'error');
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.hidden = true; }, 3600);
}
function showModal(html, options = {}) {
  const root = $('#modalRoot');
  root.innerHTML = `<div class="modal-backdrop"><div class="modal ${options.wide ? 'modal--wide' : ''}"><button class="modal-close" type="button" data-close-modal aria-label="Закрыть">×</button>${html}</div></div>`;
  if (window.KultPhone) window.KultPhone.attachAll(root);
  document.body.style.overflow = 'hidden';
}
function closeModal() {
  const root = $('#modalRoot');
  if (root) root.innerHTML = '';
  document.body.style.overflow = '';
}
function loading(text = 'Загрузка данных…') { return `<div class="loading">${escapeHtml(text)}</div>`; }
function errorPanel(message) { return `<div class="error-panel">${escapeHtml(message)}</div>`; }

/* ---------- router ---------- */
const routes = {
  dashboard: { title: 'Дашборд', subtitle: 'Сводка магазина в реальном времени', load: loadDashboard, roles: ['admin'] },
  orders: { title: 'Заказы', subtitle: 'Приём заказов, состав, статусы и оплата', load: loadOrders, roles: ['admin', 'manager'] },
  live: { title: 'Корзины онлайн', subtitle: 'Что покупатели добавляют в корзину прямо сейчас', load: loadLive, roles: ['admin', 'manager'] },
  clients: { title: 'Клиенты', subtitle: 'База покупателей: создание, контакты, история заказов', load: loadClients, roles: ['admin', 'manager'] },
  bouquets: { title: 'Букеты', subtitle: 'Каталог, цены и остатки на складе', load: loadBouquets, roles: ['admin', 'manager'] },
  reviews: { title: 'Отзывы', subtitle: 'Модерация отзывов и публикация на сайте', load: loadReviews, roles: ['admin'] },
  reports: { title: 'Отчёты', subtitle: 'Готовые отчёты по продажам и складу', load: loadReports, roles: ['admin'] },
  settings: { title: 'Настройки магазина', subtitle: 'Цены доставки, бонусы и реквизиты витрины', load: loadSettings, roles: ['admin'] },
  database: { title: 'База данных', subtitle: 'Триггеры, процедуры, операции с данными и права доступа', load: loadDatabase, roles: ['admin'] },
  journal: { title: 'Журнал действий', subtitle: 'Кто и что менял в панели', load: loadJournal, roles: ['admin'] }
};

async function navigate(route, options = {}) {
  if (!routes[route]) route = defaultRoute();
  const role = state.user?.role || 'manager';
  if (!routes[route].roles.includes(role)) {
    route = defaultRoute();
    if (!options.silent) toast('Этот раздел доступен только администратору', 'error');
  }
  state.route = route;
  if (location.hash !== `#${route}`) history.replaceState(null, '', `#${route}`);
  $$('.nav__item').forEach((item) => item.classList.toggle('is-active', item.dataset.route === route));
  $('#pageTitle').textContent = routes[route].title;
  $('#pageSubtitle').textContent = routes[route].subtitle;
  const sidebar = $('#sidebar');
  if (sidebar) sidebar.classList.remove('is-open');
  if (!options.silent) $('#content').innerHTML = loading();
  try {
    await routes[route].load(options.silent);
  } catch (err) {
    if (!options.silent) $('#content').innerHTML = errorPanel(err.message || 'Не удалось загрузить данные');
  }
  if (!options.silent && window.KultAdminMotion) window.KultAdminMotion.enterContent($('#content'));
  startAutoRefresh();
}

async function refreshCurrent() {
  try {
    closeModal();
    await navigate(state.route);
    toast('Данные обновлены');
  } catch (err) {
    toast(err.message || 'Ошибка обновления', 'error');
  }
}

function isEditingContent() {
  const modalRoot = $('#modalRoot');
  if (modalRoot && modalRoot.innerHTML.trim() !== '') return true;
  const active = document.activeElement;
  if (!active) return false;
  if (active.id === 'orderSearch' || active.id === 'bouquetSearch' || active.id === 'clientSearch') return false;
  const tag = (active.tagName || '').toUpperCase();
  return (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') && $('#content')?.contains(active);
}

async function pollRealtimeSync() {
  if (!state.token || document.hidden) return;
  try {
    const res = await fetch('/api/sync-version', { cache: 'no-store' });
    if (!res.ok) return;
    const sync = await res.json();
      if (!sync || !sync.ok) return;
      const engineLabel = document.getElementById('dbEngineLabel');
      if (engineLabel) {
        const engine = String(sync.engine || '').toLowerCase();
        engineLabel.textContent = `${engine === 'mysql' ? 'MySQL' : engine === 'sqlite' ? 'SQLite' : 'База данных'} · kultcvetov_live`;
      }
      const nextRev = Number(sync.rev || sync.version) || 0;
    if (state.syncRev === 0) {
      state.syncRev = nextRev;
    }
    const changed = nextRev !== state.syncRev;
    state.syncRev = nextRev;

    if (changed || state.route === 'live') {
      if (isEditingContent()) return;
      const loader = routes[state.route]?.load;
      if (loader) await loader(true);
      if (state.route !== 'orders' && state.route !== 'dashboard') {
        try {
          const ord = await api('/orders?limit=5');
          updateOrdersBadge(ord.counts?.new || 0);
        } catch { /* ignore */ }
      }
    }
  } catch { /* ignore */ }
}

function startAutoRefresh() {
  stopAutoRefresh();
  const dot = $('#liveDot');
  const pulse = $('#navPulse');
  if (dot) dot.classList.add('is-live');
  if (pulse) pulse.classList.add('is-live');
  pollRealtimeSync();
  state.autoTimer = setInterval(pollRealtimeSync, 2500);
}
function stopAutoRefresh() {
  if (state.autoTimer) clearInterval(state.autoTimer);
  state.autoTimer = null;
  const dot = $('#liveDot');
  const pulse = $('#navPulse');
  if (dot) dot.classList.remove('is-live');
  if (pulse) pulse.classList.remove('is-live');
}

/* ---------- dashboard ---------- */
async function loadDashboard(silent = false) {
  const data = await api('/dashboard');
  state.data.dashboard = data;
  renderDashboard();
  updateNavCounts(data);
}
function updateOrdersBadge(count) {
  const navOrders = $('#navOrders');
  if (!navOrders) return;
  const n = Number(count || 0);
  navOrders.textContent = n ? String(n) : '';
  navOrders.hidden = !n;
}
function updateNavCounts(data) {
  updateOrdersBadge(data?.totals?.new_orders || 0);
}
function statCard(label, value, sub, cls = '') {
  return `<div class="stat ${cls}"><div class="stat__label">${escapeHtml(label)}</div><div class="stat__value">${value}</div><div class="stat__sub">${escapeHtml(sub)}</div></div>`;
}
function chartBars(rows) {
  if (!rows || !rows.length) return '<div class="empty">Нет данных за период</div>';
  const max = Math.max(...rows.map((r) => Number(r.revenue) || 0), 1);
  return `<div class="chart">${rows.map((r) => {
    const h = Math.max(2, Math.round((Number(r.revenue) / max) * 100));
    const label = String(r.day || '').slice(5);
    return `<div class="chart__col" title="${escapeAttr(label)}: ${fmtMoney(r.revenue)}"><div class="chart__bar" style="height:${h}%"></div><span class="chart__label">${escapeHtml(label)}</span></div>`;
  }).join('')}</div>`;
}
function renderDashboard() {
  const d = state.data.dashboard;
  if (!d) return;
  const top = d.top_bouquets || [];
  const topMax = Math.max(...top.map((x) => Number(x.revenue) || 0), 1);
  const content = $('#content');
  content.innerHTML = `
    <div class="stats-grid">
      ${statCard('Выручка сегодня', fmtMoney(d.today.today_revenue), `${fmtInt(d.today.today_orders)} заказов`, 'stat--accent')}
      ${statCard('Выручка за месяц', fmtMoney(d.month.month_revenue), `${fmtInt(d.month.month_orders)} заказов`, 'stat--gold')}
      ${statCard('Новые заказы', fmtInt(d.totals.new_orders), `${fmtInt(d.totals.total_orders)} всего`, 'stat--warn')}
      ${statCard('Корзины онлайн', fmtInt(d.active_carts), 'за последние 30 минут')}
    </div>
    <div class="grid-2 dashboard-latest">
      <section class="panel">
        <div class="panel__head"><h2>Последние заказы</h2><span class="muted">кликните для деталей</span></div>
        <div class="table-wrap"><table><thead><tr><th>№</th><th>Клиент</th><th>Статус</th><th class="t-right">Сумма</th></tr></thead><tbody>
          ${(d.latest_orders || []).map((o) => `<tr class="is-clickable" data-open-order="${o.id}"><td class="nowrap"><strong>${escapeHtml(o.order_no)}</strong><span class="cell-sub">${fmtDate(o.created_at)}</span></td><td>${escapeHtml(o.client_name)}<span class="cell-sub">${escapeHtml(o.phone || '')}</span></td><td>${statusBadge(o.status)}</td><td class="t-right nowrap"><strong>${fmtMoney(o.total)}</strong><span class="cell-sub">${fmtInt(o.item_count)} поз.</span></td></tr>`).join('') || '<tr><td colspan="4" class="empty">Заказов пока нет</td></tr>'}
        </tbody></table></div>
      </section>
      <section class="panel">
        <div class="panel__head"><h2>Топ букетов по выручке</h2><span class="muted">за всё время</span></div>
        <div class="bars">
          ${top.map((b) => `<div class="bar-row"><span class="bar-row__label">${escapeHtml(b.name)}</span><span class="bar-row__value">${fmtMoney(b.revenue)}</span><span class="bar-row__track"><span class="bar-row__fill" style="width:${Math.max(2, Math.round((Number(b.revenue) / topMax) * 100))}%"></span></span></div>`).join('') || '<div class="empty">Нет продаж</div>'}
        </div>
      </section>
    </div>
    <div class="grid-2">
      <section class="panel">
        <div class="panel__head"><h2>Выручка по дням</h2><span class="muted">последние 14 дней</span></div>
        ${chartBars((d.daily || []).slice(-14))}
      </section>
      <section class="panel">
        <div class="panel__head"><h2>Статусы заказов</h2><span class="muted">распределение</span></div>
        <div class="table-wrap"><table><thead><tr><th>Статус</th><th class="t-right">Заказов</th><th class="t-right">Сумма</th></tr></thead><tbody>
          ${(d.statuses || []).map((s) => `<tr><td>${statusBadge(s.status)}</td><td class="t-right">${fmtInt(s.orders_count)}</td><td class="t-right">${fmtMoney(s.revenue)}</td></tr>`).join('')}
        </tbody></table></div>
      </section>
    </div>
    <section class="panel">
      <div class="panel__head"><h2>Заканчивается на складе</h2><span class="muted">${fmtInt(d.low_stock_count)} позиций</span></div>
      <div class="table-wrap"><table><thead><tr><th>Букет</th><th class="t-right">Остаток</th><th class="t-right">Цена</th><th class="t-right">Стоимость остатка</th></tr></thead><tbody>
        ${(d.low_stock || []).map((b) => `<tr><td>${escapeHtml(b.name)}</td><td class="t-right">${stockBadge(b.stock)}</td><td class="t-right">${fmtMoney(b.price)}</td><td class="t-right">${fmtMoney(b.stock_value)}</td></tr>`).join('') || '<tr><td colspan="4" class="empty">Все остатки в норме</td></tr>'}
      </tbody></table></div>
    </section>`;
}

/* ---------- orders ---------- */
async function loadOrders(silent = false) {
  const data = await api('/orders?limit=300');
  state.data.orders = data;
  updateOrdersBadge(data.counts?.new || 0);
  if (silent && document.activeElement?.id === 'orderSearch' && $('#ordersTableWrap')) {
    $('#ordersTableWrap').innerHTML = ordersTableHtml(filteredOrders());
    const shown = $('#ordersShown');
    if (shown) shown.textContent = filteredOrders().length;
    return;
  }
  renderOrders();
}
function filteredOrders() {
  const data = state.data.orders;
  if (!data) return [];
  const q = state.orderQuery.trim().toLowerCase();
  return (data.orders || []).filter((o) => {
    if (state.orderFilter !== 'all' && o.status !== state.orderFilter) return false;
    if (!q) return true;
    return [o.order_no, o.client_name, o.phone, o.email].join(' ').toLowerCase().includes(q);
  });
}
function ordersTableHtml(rows) {
  if (!rows.length) return '<div class="empty">Заказы не найдены</div>';
  return `<div class="table-wrap orders-table"><table><thead><tr><th>№</th><th>Клиент</th><th>Статус</th><th>Оплата</th><th class="t-right">Сумма</th><th>Дата</th></tr></thead><tbody>
    ${rows.map((o) => `<tr class="is-clickable" data-open-order="${o.id}">
      <td class="nowrap"><strong>${escapeHtml(o.order_no)}</strong><span class="cell-sub">${fmtInt(o.item_count)} поз.</span></td>
      <td>${escapeHtml(o.client_name)}<span class="cell-sub">${escapeHtml(o.phone || '')}</span></td>
      <td>${statusBadge(o.status)}</td>
      <td>${escapeHtml(paymentLabels[o.payment_method] || o.payment_method)}<span class="cell-sub">${escapeHtml(paymentLabels[o.payment_status] || o.payment_status)}</span></td>
      <td class="t-right nowrap"><strong>${fmtMoney(o.total)}</strong></td>
      <td class="nowrap">${fmtDate(o.created_at)}</td>
    </tr>`).join('')}
  </tbody></table></div>`;
}
function renderOrders() {
  const data = state.data.orders;
  if (!data) return;
  const counts = data.counts || {};
  const tabs = ['all', 'new', 'confirmed', 'assembling', 'delivering', 'done', 'cancelled'];
  $('#content').innerHTML = `
    <div class="page-head">
      <div><h2>Заказы магазина</h2><p>Новые заказы появляются здесь сразу после оформления на сайте.</p></div>
      <div class="page-head__actions"><button class="btn btn--accent" data-action="new-order">+ Новый заказ</button><button class="btn btn--ghost" data-action="refresh">Обновить</button></div>
    </div>
    <div class="toolbar">
      <input type="search" id="orderSearch" placeholder="Поиск: номер, клиент, телефон" value="${escapeAttr(state.orderQuery)}">
      <span class="spacer"></span>
      <span class="muted">Показано: <strong id="ordersShown">${filteredOrders().length}</strong> из ${fmtInt((data.orders || []).length)}</span>
    </div>
    <div class="toolbar">
      ${tabs.map((t) => `<button class="btn btn--small ${state.orderFilter === t ? 'btn--accent' : ''}" data-order-filter="${t}">${statusLabels[t]} <span class="muted">${t === 'all' ? (data.orders || []).length : (counts[t] || 0)}</span></button>`).join('')}
    </div>
    <div id="ordersTableWrap">${ordersTableHtml(filteredOrders())}</div>`;
  const search = $('#orderSearch');
  if (search) {
    search.addEventListener('input', () => {
      state.orderQuery = search.value;
      const wrap = $('#ordersTableWrap');
      const shown = $('#ordersShown');
      if (wrap) wrap.innerHTML = ordersTableHtml(filteredOrders());
      if (shown) shown.textContent = filteredOrders().length;
    });
  }
}
async function bouquetOptions() {
  const data = await api('/bouquets');
  return (data.bouquets || [])
    .filter((b) => b.is_active)
    .map((b) => ({ code: b.code, name: b.name, price: Number(b.price) || 0 }));
}

function sizeSelectHtml(selected = 'classic') {
  return `<select name="size">${Object.entries(sizeLabels).map(([k, v]) => `<option value="${k}" ${k === selected ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('')}</select>`;
}

function orderModalHtml(o, items, history, editable, options) {
  const canEdit = editable;
  return `
      <h2>Заказ ${escapeHtml(o.order_no)}</h2>
      <p class="modal__sub">${fmtDate(o.created_at)} · ${escapeHtml(o.client_name)} · ${escapeHtml(o.phone || '')}</p>
      <div class="grid-2">
        <div class="panel">
          <h3>Клиент</h3>
          <dl class="kv">
            <dt>Имя</dt><dd>${escapeHtml(o.client_name)}</dd>
            <dt>Телефон</dt><dd>${escapeHtml(o.phone || '—')}</dd>
            <dt>Электронная почта</dt><dd>${escapeHtml(o.email || '—')}</dd>
            <dt>Бонусы</dt><dd>${fmtInt(o.bonus_points)}</dd>
          </dl>
        </div>
        <div class="panel">
          <h3>Доставка</h3>
          <dl class="kv">
            <dt>Адрес</dt><dd>${escapeHtml(o.delivery_address || '—')}</dd>
            <dt>Дата</dt><dd>${escapeHtml(o.delivery_date || '—')}</dd>
            <dt>Интервал</dt><dd>${escapeHtml(o.time_slot || '—')}</dd>
            <dt>Оплата</dt><dd>${escapeHtml(paymentLabels[o.payment_method] || o.payment_method)} · ${escapeHtml(paymentLabels[o.payment_status] || o.payment_status)}</dd>
          </dl>
        </div>
      </div>
      <div class="modal__section">
        <h3>Состав заказа ${canEdit ? '<span class="muted">· можно менять, остатки пересчитываются сами</span>' : '<span class="muted">· заказ закрыт</span>'}</h3>
        <div class="table-wrap"><table><thead><tr><th>Букет</th><th>Размер</th><th class="t-right">Кол-во</th><th class="t-right">Цена</th><th class="t-right">Сумма</th>${canEdit ? '<th></th>' : ''}</tr></thead><tbody>
          ${items.map((it) => `<tr>
            <td><div class="cell-main"><img class="thumb" src="/${escapeAttr(it.image)}" alt="" loading="lazy"><span><span class="cell-title">${escapeHtml(it.name)}</span><span class="cell-sub">${escapeHtml(it.code)}</span></span></div></td>
            <td>${escapeHtml(sizeLabels[it.size_code] || it.size_code)}</td>
            <td class="t-right">${canEdit
              ? `<input class="cell-input" type="number" min="1" max="99" value="${Number(it.qty)}" data-item-qty="${it.id}">`
              : fmtInt(it.qty)}</td>
            <td class="t-right">${fmtMoney(it.unit_price)}</td>
            <td class="t-right">${fmtMoney(it.line_total)}</td>
            ${canEdit ? `<td class="t-right nowrap"><button class="btn btn--small" data-item-save="${it.id}" data-order-id="${o.id}">↻</button> <button class="btn btn--small btn--danger" data-item-del="${it.id}" data-order-id="${o.id}">×</button></td>` : ''}
          </tr>`).join('') || '<tr><td colspan="6" class="empty">Нет позиций</td></tr>'}
        </tbody></table></div>
        ${canEdit ? `<div class="item-add">
          <select name="code">${options.map((op) => `<option value="${escapeAttr(op.code)}">${escapeHtml(op.name)} · ${fmtMoney(op.price)}</option>`).join('')}</select>
          ${sizeSelectHtml('classic')}
          <input class="cell-input" type="number" name="addqty" min="1" max="99" value="1">
          <button class="btn btn--small btn--accent" data-item-add data-order-id="${o.id}" type="button">Добавить позицию</button>
        </div>` : ''}
        <div class="toolbar" style="justify-content:flex-end;margin-top:10px">
          <span class="muted">Позиции: <strong>${fmtMoney(o.subtotal)}</strong></span>
          <span class="muted">Доставка: <strong>${fmtMoney(o.delivery_price)}</strong></span>
          <span class="muted">Скидка: <strong>${fmtMoney(o.discount)}</strong></span>
          <span>Итого: <strong>${fmtMoney(o.total)}</strong></span>
        </div>
      </div>
      <div class="modal__section">
        <h3>История статусов</h3>
        ${history.length ? `<div class="table-wrap"><table><thead><tr><th>Было</th><th>Стало</th><th>Кто</th><th>Когда</th></tr></thead><tbody>${history.map((h) => `<tr><td>${statusBadge(h.old_status)}</td><td>${statusBadge(h.new_status)}</td><td>${escapeHtml(h.changed_by)}</td><td>${fmtDate(h.created_at)}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">История пока пуста</div>'}
      </div>
      <form id="orderStatusForm" class="form-grid" style="margin-top:18px">
        <label class="field"><span>Новый статус заказа</span><select name="status">${Object.entries(statusLabels).filter(([k]) => k !== 'all').map(([k, v]) => `<option value="${k}" ${o.status === k ? 'selected' : ''}>${escapeHtml(v)}</option>`).join('')}</select></label>
        <label class="field"><span>Статус оплаты</span><select name="payment_status">${['pending', 'paid', 'refunded'].map((k) => `<option value="${k}" ${o.payment_status === k ? 'selected' : ''}>${escapeHtml(paymentLabels[k])}</option>`).join('')}</select></label>
        ${isAdmin()
          ? `<label class="field"><span>Скидка, BYN</span><input name="discount" type="number" min="0" step="0.01" value="${Number(o.discount) || 0}"></label>`
          : `<div class="field"><span>Скидка, BYN</span><div class="field__static">${fmtMoney(o.discount)} <small class="muted">назначает администратор</small></div></div>`}
        <div class="modal__actions field--full"><button class="btn btn--ghost" type="button" data-close-modal>Закрыть</button><button class="btn btn--accent" type="submit">Сохранить</button></div>
      </form>`;
}

function wireOrderModal(o) {
  const form = $('#orderStatusForm');
  if (form) {
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const fd = new FormData(form);
      const payload = { status: fd.get('status'), payment_status: fd.get('payment_status') };
      if (isAdmin()) payload.discount = fd.get('discount');
      try {
        await api(`/orders/${o.id}`, { method: 'PATCH', body: JSON.stringify(payload) });
        toast('Заказ обновлён');
        await openOrder(o.id);
        await loadOrders(true);
      } catch (err) { toast(err.message, 'error'); }
    });
  }
}

async function openOrder(id) {
  try {
    const data = await api(`/orders/${id}`);
    const o = data.order;
    const editable = !['done', 'cancelled'].includes(o.status);
    const options = editable ? await bouquetOptions() : [];
    showModal(orderModalHtml(o, o.items || [], o.history || [], editable, options), { wide: true });
    wireOrderModal(o);
  } catch (err) {
    toast(err.message, 'error');
  }
}

async function addOrderItem(orderId) {
  const select = $('#modalRoot select[name="code"]');
  const size = $('#modalRoot select[name="size"]');
  const qty = $('#modalRoot input[name="addqty"]');
  if (!select || !select.value) { toast('Выберите букет', 'error'); return; }
  try {
    await api(`/orders/${orderId}/items`, {
      method: 'POST',
      body: JSON.stringify({ code: select.value, size: size ? size.value : 'classic', qty: Number(qty ? qty.value : 1) || 1 })
    });
    toast('Позиция добавлена');
    await openOrder(orderId);
    await loadOrders(true);
  } catch (err) { toast(err.message, 'error'); }
}

async function saveOrderItem(orderId, itemId) {
  const input = $(`[data-item-qty="${itemId}"]`);
  if (!input) return;
  try {
    await api(`/orders/${orderId}/items/${itemId}`, { method: 'PATCH', body: JSON.stringify({ qty: Number(input.value) || 1 }) });
    toast('Количество обновлено');
    await openOrder(orderId);
    await loadOrders(true);
  } catch (err) { toast(err.message, 'error'); }
}

async function removeOrderItem(orderId, itemId) {
  if (!confirm('Убрать эту позицию из заказа? Остаток вернётся на склад.')) return;
  try {
    await api(`/orders/${orderId}/items/${itemId}`, { method: 'DELETE' });
    toast('Позиция убрана');
    await openOrder(orderId);
    await loadOrders(true);
  } catch (err) { toast(err.message, 'error'); }
}

function newOrderItemsRow(options) {
  return `<tr class="no-row">
    <td><select name="code">${options.map((op, i) => `<option value="${escapeAttr(op.code)}" ${i === 0 ? 'selected' : ''}>${escapeHtml(op.name)} · ${fmtMoney(op.price)}</option>`).join('')}</select></td>
    <td>${sizeSelectHtml('classic')}</td>
    <td><input class="cell-input" type="number" name="qty" min="1" max="99" value="1"></td>
    <td class="t-right"><button type="button" class="btn btn--small btn--ghost" data-drop-row>×</button></td>
  </tr>`;
}

async function openNewOrder() {
  let options = [];
  try {
    options = await bouquetOptions();
  } catch (err) { toast(err.message, 'error'); return; }
  if (!options.length) { toast('Нет активных букетов', 'error'); return; }
  state.data.bouquetOptions = options;
  const today = new Date().toISOString().slice(0, 10);
  showModal(`
    <h2>Новый заказ</h2>
    <p class="modal__sub">Заказ появится в списке и в отчётах, остатки спишутся автоматически.</p>
    <form id="newOrderForm">
      <div class="form-grid">
        <label class="field"><span>Имя клиента</span><input name="name" required placeholder="Например, Анна"></label>
        <label class="field"><span>Телефон</span><input name="phone" required placeholder="+375 (29) 123-45-67"></label>
        <label class="field"><span>Адрес доставки</span><input name="address" required placeholder="г. Минск, ул. ..., д. ..."></label>
        <label class="field"><span>Дата доставки</span><input name="date" type="date" value="${today}"></label>
        <label class="field"><span>Интервал</span><select name="time">${['10:00–12:00', '12:00–14:00', '14:00–16:00', '16:00–18:00', '18:00–20:00'].map((t) => `<option value="${escapeAttr(t)}">${escapeHtml(t)}</option>`).join('')}</select></label>
        <label class="field"><span>Оплата</span><select name="payment">${[['card', 'Карта'], ['cash', 'Наличные'], ['erip', 'ЕРИП']].map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select></label>
        ${isAdmin()
          ? `<label class="field"><span>Скидка, BYN</span><input name="discount" type="number" min="0" step="0.01" value="0"></label>`
          : '<div class="field"><span>Скидка</span><div class="field__static">назначает администратор</div></div>'}
        <label class="field field--full"><span>Комментарий</span><input name="comment" placeholder="Например, позвонить за час"></label>
      </div>
      <div class="modal__section">
        <h3>Позиции заказа</h3>
        <div class="table-wrap"><table><thead><tr><th>Букет</th><th>Размер</th><th class="t-right">Кол-во</th><th></th></tr></thead><tbody id="noItems">${newOrderItemsRow(options)}</tbody></table></div>
        <div class="toolbar" style="margin-top:10px">
          <button type="button" class="btn btn--small" data-add-row>+ Ещё позиция</button>
          <span class="spacer"></span>
          <span class="muted">Сумма позиций: <strong id="noTotal">0</strong> BYN</span>
        </div>
      </div>
      <div class="modal__actions"><button class="btn btn--ghost" type="button" data-close-modal>Отмена</button><button class="btn btn--accent" type="submit">Создать заказ</button></div>
    </form>`, { wide: true });

  const priceOf = new Map(options.map((op) => [op.code, op.price]));
  const form = $('#newOrderForm');
  const recalc = () => {
    const el = $('#noTotal');
    if (!el) return;
    let sum = 0;
    $$('#noItems .no-row').forEach((row) => {
      const code = row.querySelector('[name="code"]')?.value;
      const size = row.querySelector('[name="size"]')?.value || 'classic';
      const qty = Number(row.querySelector('[name="qty"]')?.value) || 0;
      sum += (priceOf.get(code) || 0) * (sizeMultipliers[size] || 1) * qty;
    });
    el.textContent = moneyFmt.format(Math.round(sum * 100) / 100);
  };
  form.addEventListener('change', recalc);
  form.addEventListener('input', recalc);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const phoneField = form.querySelector('[name="phone"]');
    if (phoneField) {
      const validPhone = window.KultPhone ? window.KultPhone.validate(phoneField) : true;
      if (!validPhone) { phoneField.reportValidity(); return; }
    }
    const fd = new FormData(form);
    const items = $$('#noItems .no-row').map((row) => ({
      code: row.querySelector('[name="code"]').value,
      size: row.querySelector('[name="size"]').value,
      qty: Number(row.querySelector('[name="qty"]').value) || 1
    })).filter((it) => it.code);
    const normalizedPhone = window.KultPhone
      ? window.KultPhone.normalizePhone(fd.get('phone'))
      : fd.get('phone');
    const payload = {
      name: fd.get('name'), phone: normalizedPhone, address: fd.get('address'),
      date: fd.get('date'), time: fd.get('time'), payment: fd.get('payment'),
      comment: fd.get('comment'), items
    };
    if (isAdmin()) payload.discount = Number(fd.get('discount')) || 0;
    try {
      const res = await api('/orders', { method: 'POST', body: JSON.stringify(payload) });
      closeModal();
      toast(`Заказ ${res.order_no} создан`);
      await loadOrders(true);
    } catch (err) { toast(err.message, 'error'); }
  });
  recalc();
}

/* ---------- live carts ---------- */
async function loadLive(silent = false) {
  const data = await api('/cart-events?limit=80');
  state.data.live = data;
  renderLive();
  if (state.data.dashboard) updateNavCounts(state.data.dashboard);
}
function renderLive() {
  const data = state.data.live;
  if (!data) return;
  const events = data.events || [];
  const carts = data.carts || [];
  const firstId = events[0] ? events[0].id : null;
  const fresh = state.lastLiveId !== null && firstId !== state.lastLiveId;
  state.lastLiveId = firstId;
  $('#content').innerHTML = `
    <div class="stats-grid">
      ${statCard('Активные корзины', fmtInt(data.active_carts), 'за последние 30 минут', 'stat--accent')}
      ${statCard('Событий в журнале', fmtInt(events.length), 'последние действия')}
      ${statCard('Корзин в работе', fmtInt(carts.length), 'за последние 2 часа', 'stat--gold')}
      ${statCard('Автообновление', '4 сек', 'пока открыта эта страница')}
    </div>
    <div class="live-grid">
      <section class="panel">
        <div class="panel__head"><h2>Лента действий покупателей</h2><span class="muted">${fresh ? 'есть новые события' : 'обновляется автоматически'}</span></div>
        <div class="live-feed" id="liveFeed">
          ${events.map((e, index) => `<div class="event ${fresh && index < 3 ? 'is-fresh' : ''}">
            <span class="event__time">${fmtTime(e.created_at)}</span>
            <div class="event__body">
              <div class="event__title">${badge(eventLabels[e.event_type] || e.event_type, `badge--event-${e.event_type}`)} <strong>${escapeHtml(e.bouquet_name || 'Букет удалён')}</strong></div>
              <div class="event__meta">${escapeHtml(shortSession(e.session_id))} · ${escapeHtml(e.category_label || '')}${e.qty ? ` · ${fmtInt(e.qty)} шт.` : ''}</div>
            </div>
            <span class="event__sum">${e.price ? fmtMoney(e.price) : ''}</span>
          </div>`).join('') || '<div class="empty">Пока нет событий. Добавьте букет в корзину на сайте.</div>'}
        </div>
      </section>
      <section class="panel">
        <div class="panel__head"><h2>Активные корзины</h2><span class="muted">за 2 часа</span></div>
        ${carts.map((c) => `<div class="cart-card">
          <div class="cart-card__head"><strong>${escapeHtml(shortSession(c.session_id))}</strong>${c.checkouts ? badge('оформлена', 'badge--done') : badge('в работе', 'badge--new')}<span>${fmtTime(c.last_seen)}</span></div>
          <div class="cart-card__items">${(c.items || []).map((i) => `<div class="cart-line"><b>${escapeHtml(i.name)}</b><span>× ${fmtInt(i.qty)}</span><span>${fmtMoney(i.price * i.qty)}</span></div>`).join('') || '<div class="muted">Корзина пуста</div>'}</div>
          <div class="cart-card__total">Итого: ${fmtMoney(c.total)}</div>
        </div>`).join('') || '<div class="empty">Нет активных корзин</div>'}
      </section>
    </div>`;
}

/* ---------- bouquets ---------- */
async function loadBouquets(silent = false) {
  const data = await api('/bouquets');
  state.data.bouquets = data;
  if (silent && document.activeElement?.id === 'bouquetSearch' && $('#bouquetsTableWrap')) {
    $('#bouquetsTableWrap').innerHTML = bouquetTableHtml(bouquetRows());
    return;
  }
  renderBouquets();
}
function bouquetRows() {
  const data = state.data.bouquets;
  if (!data) return [];
  const q = state.bouquetQuery.trim().toLowerCase();
  return (data.bouquets || []).filter((b) => !q || [b.name, b.code, b.category_label, b.type_label].join(' ').toLowerCase().includes(q));
}
function bouquetActions(b) {
  if (!isAdmin()) return '<span class="muted">только просмотр</span>';
  return `<button class="btn btn--small" data-edit-bouquet="${b.id}">Изменить</button> ${b.is_active ? `<button class="btn btn--small btn--danger" data-archive-bouquet="${b.id}">В архив</button>` : ''}`;
}
function bouquetTableHtml(rows) {
  if (!rows.length) return '<div class="empty">Букеты не найдены</div>';
  return `<div class="table-wrap"><table><thead><tr><th>Букет</th><th>Категория</th><th class="t-right">Цена</th><th class="t-right">Остаток</th><th class="t-right">Продано</th><th class="t-center">Хит</th><th class="t-center">Активен</th><th></th></tr></thead><tbody>
    ${rows.map((b) => `<tr>
      <td><div class="cell-main"><img class="thumb" src="/${escapeAttr(b.image)}" alt="" loading="lazy"><span><span class="cell-title">${escapeHtml(b.name)}</span><span class="cell-sub">${escapeHtml(b.code)}</span></span></div></td>
      <td>${escapeHtml(b.category_label)}<span class="cell-sub">${escapeHtml(b.type_label)}</span></td>
      <td class="t-right nowrap">${fmtMoney(b.price)}</td>
      <td class="t-right">${stockBadge(b.stock)}</td>
      <td class="t-right">${fmtInt(b.sold_qty)}</td>
      <td class="t-center">${b.is_featured ? '★' : '—'}</td>
      <td class="t-center">${b.is_active ? badge('да', 'badge--done') : badge('нет', 'badge--cancelled')}</td>
      <td class="t-right nowrap">${bouquetActions(b)}</td>
    </tr>`).join('')}
  </tbody></table></div>`;
}
function renderBouquets() {
  const data = state.data.bouquets;
  if (!data) return;
  const canEdit = isAdmin();
  $('#content').innerHTML = `
    <div class="page-head">
      <div><h2>Каталог букетов</h2><p>${canEdit ? 'Изменения цены, остатка и описания сразу попадают на публичный сайт.' : 'Режим просмотра: менеджер не может менять каталог.'}</p></div>
      <div class="page-head__actions">${canEdit ? '<button class="btn btn--accent" data-action="new-bouquet">+ Добавить букет</button>' : ''}<button class="btn btn--ghost" data-action="refresh">Обновить</button></div>
    </div>
    <div class="toolbar">
      <input type="search" id="bouquetSearch" placeholder="Поиск по названию, коду, категории" value="${escapeAttr(state.bouquetQuery)}">
      <span class="spacer"></span><span class="muted">Всего: ${fmtInt((data.bouquets || []).length)}</span>
    </div>
    <div id="bouquetsTableWrap">${bouquetTableHtml(bouquetRows())}</div>`;
  const search = $('#bouquetSearch');
  if (search) search.addEventListener('input', () => {
    state.bouquetQuery = search.value;
    const wrap = $('#bouquetsTableWrap');
    if (wrap) wrap.innerHTML = bouquetTableHtml(bouquetRows());
  });
}
function bouquetFormHtml(b) {
  const data = state.data.bouquets;
  const cats = data.categories || [];
  const types = data.types || [];
  const tags = parseJson(b?.tags_json, []);
  const palette = parseJson(b?.palette_json, []);
  const includes = parseJson(b?.includes_json, []);
  return `<h2>${b ? 'Редактировать букет' : 'Новый букет'}</h2>
    <p class="modal__sub">${b ? escapeHtml(b.code) : 'Запись будет сохранена в базе данных и появится на сайте.'}</p>
    <form id="bouquetForm" class="form-grid">
      <label class="field field--full"><span>Название</span><input name="name" value="${escapeAttr(b?.name || '')}" required></label>
      <label class="field"><span>Категория</span><select name="category_code">${cats.map((c) => `<option value="${escapeAttr(c.code)}" ${b?.category_code === c.code ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('')}</select></label>
      <label class="field"><span>Тип цветов</span><select name="flower_type_code">${types.map((t) => `<option value="${escapeAttr(t.code)}" ${b?.flower_type_code === t.code ? 'selected' : ''}>${escapeHtml(t.name)}</option>`).join('')}</select></label>
      <label class="field"><span>Цена, BYN</span><input name="price" type="number" min="0" step="0.01" value="${escapeAttr(b?.price || '')}" required></label>
      <label class="field"><span>Старая цена, BYN</span><input name="old_price" type="number" min="0" step="0.01" value="${escapeAttr(b?.old_price || '')}"></label>
      <label class="field"><span>Остаток на складе</span><input name="stock" type="number" min="0" step="1" value="${escapeAttr(b?.stock ?? 0)}"></label>
      <label class="field"><span>Стеблей в букете</span><input name="stems" type="number" min="0" step="1" value="${escapeAttr(b?.stems ?? 0)}"></label>
      <label class="field"><span>Высота</span><input name="height" value="${escapeAttr(b?.height || '')}" placeholder="55 см"></label>
      <label class="field"><span>Стойкость</span><input name="vase_life" value="${escapeAttr(b?.vase_life || '')}" placeholder="7–10 дней"></label>
      <label class="field"><span>Настроение</span><input name="mood" value="${escapeAttr(b?.mood || '')}" placeholder="нежный"></label>
      <label class="field"><span>Фото (путь)</span><input name="image" value="${escapeAttr(b?.image || 'assets/img/pastel-roses.jpg')}"></label>
      <label class="field field--full"><span>Короткое описание</span><input name="short_description" value="${escapeAttr(b?.short_description || '')}"></label>
      <label class="field field--full"><span>Полное описание</span><textarea name="description">${escapeHtml(b?.description || '')}</textarea></label>
      <label class="field field--full"><span>Уход</span><textarea name="care">${escapeHtml(b?.care || '')}</textarea></label>
      <label class="field field--full"><span>Теги (через запятую)</span><input name="tags" value="${escapeAttr(tags.join(', '))}"></label>
      <label class="field field--full"><span>Палитра (hex через запятую)</span><input name="palette" value="${escapeAttr(palette.join(', '))}"></label>
      <label class="field field--full"><span>В комплекте (через запятую)</span><input name="includes" value="${escapeAttr(includes.join(', '))}"></label>
      <label class="checkbox"><input type="checkbox" name="is_featured" ${b?.is_featured ? 'checked' : ''}> Показывать в подборке «Хиты»</label>
      <label class="checkbox"><input type="checkbox" name="is_active" ${b?.is_active !== 0 ? 'checked' : ''}> Активен на сайте</label>
      <div class="modal__actions field--full"><button class="btn btn--ghost" type="button" data-close-modal>Отмена</button><button class="btn btn--accent" type="submit">${b ? 'Сохранить' : 'Создать букет'}</button></div>
    </form>`;
}
function openBouquetForm(id = null) {
  if (!isAdmin()) { toast('Редактирование каталога доступно только администратору', 'error'); return; }
  const b = id ? (state.data.bouquets?.bouquets || []).find((x) => Number(x.id) === Number(id)) : null;
  showModal(bouquetFormHtml(b), { wide: true });
  const form = $('#bouquetForm');
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const fd = new FormData(form);
    const payload = {
      name: fd.get('name'),
      category_code: fd.get('category_code'),
      flower_type_code: fd.get('flower_type_code'),
      price: Number(fd.get('price') || 0),
      old_price: fd.get('old_price') ? Number(fd.get('old_price')) : null,
      stock: Number(fd.get('stock') || 0),
      stems: Number(fd.get('stems') || 0),
      height: fd.get('height'),
      vase_life: fd.get('vase_life'),
      mood: fd.get('mood'),
      image: fd.get('image'),
      short_description: fd.get('short_description'),
      description: fd.get('description'),
      care: fd.get('care'),
      tags: String(fd.get('tags') || '').split(',').map((s) => s.trim()).filter(Boolean),
      palette: String(fd.get('palette') || '').split(',').map((s) => s.trim()).filter(Boolean),
      includes: String(fd.get('includes') || '').split(',').map((s) => s.trim()).filter(Boolean),
      is_featured: form.is_featured.checked,
      is_active: form.is_active.checked
    };
    try {
      if (b) await api(`/bouquets/${b.id}`, { method: 'PATCH', body: JSON.stringify(payload) });
      else await api('/bouquets', { method: 'POST', body: JSON.stringify(payload) });
      closeModal();
      toast(b ? 'Букет сохранён' : 'Букет создан');
      await loadBouquets();
    } catch (err) { toast(err.message, 'error'); }
  });
}
async function archiveBouquet(id) {
  if (!isAdmin()) { toast('Архивирование доступно только администратору', 'error'); return; }
  if (!confirm('Убрать букет с сайта? Он останется в базе и истории заказов.')) return;
  try {
    await api(`/bouquets/${id}`, { method: 'DELETE' });
    toast('Букет убран с сайта');
    await loadBouquets();
  } catch (err) { toast(err.message, 'error'); }
}

/* ---------- clients ---------- */
async function loadClients(silent = false) {
  const data = await api('/clients');
  state.data.clients = data;
  if (silent && document.activeElement?.id === 'clientSearch' && $('#clientsTableWrap')) {
    $('#clientsTableWrap').innerHTML = clientTableHtml(clientRows());
    return;
  }
  renderClients();
}
function clientRows() {
  const data = state.data.clients;
  if (!data) return [];
  const q = state.clientQuery.trim().toLowerCase();
  return (data.clients || []).filter((c) => !q || [c.full_name, c.phone, c.email].join(' ').toLowerCase().includes(q));
}
function clientTableHtml(rows) {
  if (!rows.length) return '<div class="empty">Клиенты не найдены</div>';
  return `<div class="table-wrap"><table><thead><tr><th>Клиент</th><th>Телефон</th><th class="t-right">Заказов</th><th class="t-right">Потрачено</th><th class="t-right">Бонусы</th><th>Уровень</th><th>Последний заказ</th></tr></thead><tbody>
    ${rows.map((c) => `<tr class="is-clickable" data-open-client="${c.id}">
      <td><strong>${escapeHtml(c.full_name)}</strong><span class="cell-sub">${escapeHtml(c.email || '')}</span></td>
      <td class="nowrap">${escapeHtml(c.phone)}</td>
      <td class="t-right">${fmtInt(c.orders_count)}</td>
      <td class="t-right nowrap">${fmtMoney(c.total_spent)}</td>
      <td class="t-right">${fmtInt(c.bonus_points)}</td>
      <td>${badge(c.level || '—', c.level === 'Платина' ? 'badge--confirmed' : c.level === 'Золото' ? 'badge--assembling' : '')}</td>
      <td class="nowrap">${c.last_order_at ? fmtDate(c.last_order_at) : '—'}</td>
    </tr>`).join('')}
  </tbody></table></div>`;
}
function renderClients() {
  const data = state.data.clients;
  if (!data) return;
  $('#content').innerHTML = `
    <div class="page-head"><div><h2>Клиенты</h2><p>Карточку клиента можно создать или изменить; бонусы корректирует только администратор.</p></div><div class="page-head__actions"><button class="btn btn--accent" data-action="new-client">+ Новый клиент</button><button class="btn btn--ghost" data-action="refresh">Обновить</button></div></div>
    <div class="toolbar"><input type="search" id="clientSearch" placeholder="Поиск: имя, телефон, e-mail" value="${escapeAttr(state.clientQuery)}"><span class="spacer"></span><span class="muted">Всего: ${fmtInt((data.clients || []).length)}</span></div>
    <div id="clientsTableWrap">${clientTableHtml(clientRows())}</div>`;
  const search = $('#clientSearch');
  if (search) search.addEventListener('input', () => {
    state.clientQuery = search.value;
    const wrap = $('#clientsTableWrap');
    if (wrap) wrap.innerHTML = clientTableHtml(clientRows());
  });
}
function clientFormHtml(c) {
  const bonus = Number(c?.bonus_points) || 0;
  const bonusField = isAdmin()
    ? `<label class="field"><span>Бонусы</span><input name="bonus_points" type="number" min="0" value="${bonus}"></label>`
    : `<div class="field"><span>Бонусы</span><div class="field__static">${bonus} <small class="muted">меняет администратор</small></div></div>`;
  return `<h2>${c ? 'Карточка клиента' : 'Новый клиент'}</h2>
    <p class="modal__sub">${c ? escapeHtml(c.phone || '') : 'Заполните имя и телефон — остальное по желанию.'}</p>
    <form id="clientForm" class="form-grid">
      <label class="field"><span>Имя и фамилия</span><input name="full_name" value="${escapeAttr(c?.full_name || '')}" required></label>
      <label class="field"><span>Телефон</span><input name="phone" value="${escapeAttr(c?.phone || '')}" placeholder="+375 (29) 123-45-67" ${c ? 'readonly' : 'required'}></label>
      <label class="field"><span>Электронная почта</span><input name="email" type="email" value="${escapeAttr(c?.email || '')}"></label>
      <label class="field"><span>Адрес</span><input name="address" value="${escapeAttr(c?.address || '')}"></label>
      ${bonusField}
      <div class="modal__actions field--full"><button class="btn btn--ghost" type="button" data-close-modal>Отмена</button><button class="btn btn--accent" type="submit">${c ? 'Сохранить' : 'Создать'}</button></div>
    </form>`;
}
function openClientForm(id = null) {
  const c = id ? (state.data.clients?.clients || []).find((x) => Number(x.id) === Number(id)) : null;
  showModal(clientFormHtml(c));
  $('#clientForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const fd = new FormData(event.currentTarget);
    const payload = {
      full_name: fd.get('full_name'),
      email: fd.get('email') || null,
      address: fd.get('address') || null
    };
    if (!c) {
      const phoneField = event.currentTarget.querySelector('[name="phone"]');
      if (phoneField && window.KultPhone && !window.KultPhone.validate(phoneField)) {
        phoneField.reportValidity();
        return;
      }
      payload.phone = window.KultPhone
        ? window.KultPhone.normalizePhone(fd.get('phone'))
        : fd.get('phone');
    }
    if (isAdmin() && fd.get('bonus_points') !== null) payload.bonus_points = fd.get('bonus_points');
    try {
      if (c) await api(`/clients/${c.id}`, { method: 'PATCH', body: JSON.stringify(payload) });
      else await api('/clients', { method: 'POST', body: JSON.stringify(payload) });
      closeModal();
      toast(c ? 'Клиент обновлён' : 'Клиент создан');
      await loadClients(true);
    } catch (err) { toast(err.message, 'error'); }
  });
}
async function openClient(id) {
  const client = (state.data.clients?.clients || []).find((c) => Number(c.id) === Number(id));
  try {
    const data = await api(`/orders?client_id=${id}&limit=50`);
    showModal(`
      <h2>${escapeHtml(client?.full_name || 'Клиент')}</h2>
      <p class="modal__sub">${escapeHtml(client?.phone || '')} · ${escapeHtml(client?.email || '')} · ${escapeHtml(client?.address || '')}</p>
      <div class="stats-grid" style="grid-template-columns:repeat(3,minmax(0,1fr))">
        ${statCard('Заказов', fmtInt(client?.orders_count), 'всего')}
        ${statCard('Потрачено', fmtMoney(client?.total_spent), 'без отменённых')}
        ${statCard('Бонусы', fmtInt(client?.bonus_points), client?.level || '')}
      </div>
      <div class="modal__section"><h3>История заказов</h3>${reportTable((data.orders || []).map((o) => ({ order_no: o.order_no, status: o.status, total: o.total, created_at: o.created_at })))}</div>
      <div class="modal__actions"><button class="btn btn--ghost" type="button" data-close-modal>Закрыть</button><button class="btn btn--accent" data-edit-client="${client?.id}">Изменить карточку</button></div>`, { wide: true });
  } catch (err) { toast(err.message, 'error'); }
}

/* ---------- reviews ---------- */
async function loadReviews() {
  const data = await api('/reviews');
  state.data.reviews = data;
  renderReviews();
}
function renderReviews() {
  const data = state.data.reviews;
  if (!data) return;
  const rows = data.reviews || [];
  $('#content').innerHTML = `
    <div class="page-head"><div><h2>Отзывы покупателей</h2><p>Опубликованные отзывы доступны на публичном сайте и в отчётах.</p></div><div class="page-head__actions"><button class="btn btn--ghost" data-action="refresh">Обновить</button></div></div>
    <div class="grid-2">
      ${rows.map((r) => `<section class="panel">
        <div class="panel__head"><div>${stars(r.rating)} <strong>${escapeHtml(r.title || 'Без заголовка')}</strong></div><span class="muted">${fmtDate(r.created_at)}</span></div>
        <p style="margin:0 0 10px;color:var(--muted);font-size:12.5px">${escapeHtml(r.body)}</p>
        <div class="toolbar" style="margin:0">
          <span class="muted">${escapeHtml(r.client_name)} · ${escapeHtml(r.bouquet_name)}</span>
          <span class="spacer"></span>
          ${r.is_published ? badge('опубликован', 'badge--done') : badge('на модерации', 'badge--assembling')}
          <button class="btn btn--small" data-toggle-review="${r.id}" data-published="${r.is_published ? 1 : 0}">${r.is_published ? 'Снять с сайта' : 'Опубликовать'}</button>
          <button class="btn btn--small btn--danger" data-delete-review="${r.id}">Удалить</button>
        </div>
      </section>`).join('') || '<div class="empty">Отзывов пока нет</div>'}
    </div>`;
}
async function toggleReview(id, published) {
  if (!isAdmin()) { toast('Модерация отзывов доступна только администратору', 'error'); return; }
  try {
    await api(`/reviews/${id}`, { method: 'PATCH', body: JSON.stringify({ is_published: !published }) });
    toast(published ? 'Отзыв снят с публикации' : 'Отзыв опубликован');
    await loadReviews();
  } catch (err) { toast(err.message, 'error'); }
}
async function deleteReview(id) {
  if (!isAdmin()) { toast('Удаление отзывов доступно только администратору', 'error'); return; }
  if (!confirm('Удалить отзыв безвозвратно?')) return;
  try {
    await api(`/reviews/${id}`, { method: 'DELETE' });
    toast('Отзыв удалён');
    await loadReviews();
  } catch (err) { toast(err.message, 'error'); }
}

/* ---------- reports ---------- */
const reportConfig = {
  sales_by_category: ['Продажи по категориям', 'Выручка, количество и число заказов по каждой категории'],
  top_bouquets: ['Топ букетов', 'Самые продаваемые букеты по выручке'],
  client_stats: ['Клиенты и LTV', 'Сумма покупок, средний чек и последний заказ'],
  monthly_revenue: ['Выручка по месяцам', 'Агрегация заказов по месяцам'],
  daily_revenue: ['Выручка по дням', 'Последние 30 дней работы магазина'],
  low_stock: ['Мало на складе', 'Позиции с остатком 10 и менее'],
  order_status: ['Статусы заказов', 'Сколько заказов и денег в каждом статусе'],
  cart_activity: ['Активность корзин', 'Последние события корзины'],
  reviews_public: ['Опубликованные отзывы', 'Отзывы, которые видны покупателям']
};
async function loadReports() {
  const data = await api('/reports');
  state.data.reports = data;
  renderReports();
}
function renderReports() {
  const data = state.data.reports;
  if (!data) return;
  const reports = data.reports || {};
  $('#content').innerHTML = `
    <div class="page-head"><div><h2>Готовые отчёты</h2><p>Все цифры берутся из представлений базы данных. Нажмите на отчёт, чтобы раскрыть таблицу.</p></div><div class="page-head__actions"><button class="btn btn--ghost" data-action="refresh">Обновить</button></div></div>
    ${Object.entries(reportConfig).map(([key, [title, desc]], index) => {
      const rows = reports[key] || [];
      return `<details class="report" ${index < 2 ? 'open' : ''}><summary>${escapeHtml(title)} <span>${rows.length} строк</span></summary><div class="report__body"><p class="muted" style="margin:0 0 10px">${escapeHtml(desc)}</p>${reportTable(rows)}</div></details>`;
    }).join('')}`;
}

/* ---------- settings ---------- */
const SETTING_DEFS = [
  { key: 'shop_name', label: 'Название магазина', type: 'text' },
  { key: 'currency', label: 'Валюта', type: 'text' },
  { key: 'delivery_price', label: 'Цена доставки, BYN', type: 'number' },
  { key: 'delivery_free_from', label: 'Бесплатная доставка от, BYN', type: 'number' },
  { key: 'bonus_percent', label: 'Бонус клиентам, %', type: 'number' }
];
async function loadSettings() {
  const data = await api('/settings');
  state.data.settings = data;
  renderSettings();
}
function renderSettings() {
  const data = state.data.settings;
  if (!data) return;
  const map = {};
  (data.settings || []).forEach((s) => { map[s.skey] = s.svalue; });
  $('#content').innerHTML = `
    <div class="page-head"><div><h2>Настройки магазина</h2><p>Эти значения публичный сайт использует при оформлении заказа: доставку, бонусы, валюту.</p></div><div class="page-head__actions"><button class="btn btn--ghost" data-action="refresh">Обновить</button></div></div>
    <form id="settingsForm" class="panel" style="max-width:720px">
      <div class="form-grid">
        ${SETTING_DEFS.map((def) => `<label class="field"><span>${escapeHtml(def.label)}</span><input name="${def.key}" type="${def.type}" ${def.type === 'number' ? 'step="0.01" min="0"' : ''} value="${escapeAttr(map[def.key] ?? '')}" required></label>`).join('')}
      </div>
      <p class="muted" style="margin:14px 0 0">Изменения применяются к новым заказам сразу, история заказов не переписывается.</p>
      <div class="modal__actions" style="margin-top:14px"><button class="btn btn--accent" type="submit">Сохранить настройки</button></div>
    </form>`;
  $('#settingsForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const fd = new FormData(event.currentTarget);
    const payload = {};
    SETTING_DEFS.forEach((def) => { if (fd.get(def.key) !== null) payload[def.key] = fd.get(def.key); });
    try {
      await api('/settings', { method: 'PATCH', body: JSON.stringify(payload) });
      toast('Настройки сохранены');
      await loadSettings();
    } catch (err) { toast(err.message, 'error'); }
  });
}

/* ---------- database demo ---------- */
async function loadDatabase() {
  const data = await api('/db-info');
  state.data.database = data;
  renderDatabase();
}
function dbJsonValue(key, value) {
  if (value === null || value === undefined || value === '') return '—';
  if (key === 'status') return statusLabels[value] || value;
  if (key === 'payment_method' || key === 'payment_status') return paymentLabels[value] || value;
  if (key === 'delivery_method') return deliveryLabels[value] || value;
  if (key === 'source') return sourceLabels[value] || value;
  if (key === 'blocked' || key === 'is_anonymous') return value ? 'да' : 'нет';
  if (moneyKeys.has(key) && Number.isFinite(Number(value))) return fmtMoney(value);
  return value;
}
function dbJsonNormalize(value, key = '') {
  if (Array.isArray(value)) return value.map((item) => dbJsonNormalize(item, key));
  if (value && typeof value === 'object') {
    const result = {};
    Object.entries(value).forEach(([childKey, childValue]) => {
      if (childKey === 'password_hash') return;
      result[colLabel(childKey)] = dbJsonNormalize(childValue, childKey);
    });
    return result;
  }
  return dbJsonValue(key, value);
}
function dbJson(value) {
  if (value === null || value === undefined) return '—';
  return `<pre class="db-json">${escapeHtml(JSON.stringify(dbJsonNormalize(value), null, 2))}</pre>`;
}
function dbDemoResult(data) {
  if (!data) return '';
  const parts = [`<h3>${escapeHtml(data.title || 'Результат')}</h3>`];
  if (data.message) parts.push(`<p>${escapeHtml(data.message)}</p>`);
  if (data.before || data.after) {
    parts.push(`<div class="db-result__grid"><div><span class="muted">До</span>${dbJson(data.before)}</div><div><span class="muted">После</span>${dbJson(data.after)}</div></div>`);
  }
  if (data.row) parts.push(`<div><span class="muted">Строка</span>${dbJson(data.row)}</div>`);
  if (Array.isArray(data.rows)) {
    parts.push(data.rows.length ? reportTable(data.rows) : '<div class="empty">Процедура не вернула строк</div>');
  }
  if (data.sql) parts.push(`<details class="db-sql"><summary>Показать запрос к базе</summary><code>${escapeHtml(data.sql)}</code></details>`);
  return `<div class="db-result">${parts.join('')}</div>`;
}
function renderDatabase() {
  const d = state.data.database;
  if (!d) return;
  const engine = d.engine === 'mysql' ? 'MySQL' : 'SQLite';
  const triggerDemoKeys = {
    trg_order_items_ai: 'order_item_insert',
    trg_order_items_au: 'order_item_update',
    trg_order_items_ad: 'order_item_delete',
    trg_orders_status_au: 'order_status',
    trg_bouquets_bu: 'price_guard'
  };
  const realTriggers = Object.fromEntries((d.db_triggers || []).map((t) => [t.name, t]));
  const tables = (d.tables || []).map((t) => `<tr><td>${escapeHtml(t.name)}</td><td class="t-right">${t.rows == null ? '—' : fmtInt(t.rows)}</td></tr>`).join('');
  const roles = (d.roles || []).map((r) => `<tr><td><strong>${escapeHtml(r.role)}</strong><span class="cell-sub">${escapeHtml(r.login)}</span></td><td>${escapeHtml(r.rights)}</td></tr>`).join('');
  const triggers = (d.triggers || []).map((t) => {
    const key = triggerDemoKeys[t.name];
    const real = realTriggers[t.name] || {};
    const meta = [real.action_timing, real.event_name, real.table_name].filter(Boolean).join(' · ') || t.event;
    const sqlBlock = real.sql
      ? `<details class="db-sql"><summary>SQL триггера в базе</summary><code>${escapeHtml(real.sql)}</code></details>`
      : '';
    return `<div class="db-item"><div><strong>${escapeHtml(t.title || 'Автоматическое правило')}</strong><span class="muted">${escapeHtml(meta)}</span><p>${escapeHtml(t.description)}</p>${sqlBlock}</div>${key ? `<button class="btn btn--ghost" data-db-trigger="${key}">Проверить</button>` : ''}</div>`;
  }).join('');
  const procedures = (d.procedures || []).map((p) => `<div class="db-item"><div><strong>${escapeHtml(p.title || 'Хранимая процедура')}</strong><span class="muted">${escapeHtml(p.params)}</span><p>${escapeHtml(p.description)}</p></div><button class="btn btn--ghost" data-db-procedure="${escapeHtml(p.name)}">Выполнить</button></div>`).join('');
  const functions = (d.functions || []).map((f) => `<div class="db-item"><div><strong>${escapeHtml(f.title || 'Функция')}</strong><p>${escapeHtml(f.description)}</p></div></div>`).join('');
  const stock = d.stock || {};
  const viewCount = d.view_count == null ? (d.views || []).length : d.view_count;
  $('#content').innerHTML = `
    <div class="page-head"><div><h2>База данных: ${engine}</h2><p>Вкладка работает с настоящей базой: триггеры, процедуры и функции выполняются на сервере. Контрольные запуски идут в транзакции и отменяются, а рабочие изменения из разделов «Заказы» и «Букеты» сохраняются и сразу видны на сайте. Остаток на складе: ${fmtInt(stock.total || 0)} шт. у ${fmtInt(stock.active_bouquets || 0)} букетов.</p></div><div class="page-head__actions"><button class="btn btn--ghost" data-action="refresh">Обновить</button></div></div>
    <div class="stats-grid">
      ${statCard('СУБД', engine, 'движок базы данных', 'stat--accent')}
      ${statCard('Таблиц', fmtInt(d.table_count), 'в текущей схеме')}
      ${statCard('Триггеров', fmtInt((d.db_triggers || d.triggers || []).length), 'реально созданы в БД')}
      ${statCard('Процедур', fmtInt((d.procedures || []).length), 'хранимые сценарии')}
    </div>
    <div class="grid-2">
      <section class="panel">
        <div class="panel__head"><h2>Роли и права</h2><span class="muted">разграничение доступа</span></div>
        <div class="table-wrap"><table><thead><tr><th>Роль / вход</th><th>Права</th></tr></thead><tbody>${roles}</tbody></table></div>
        <p class="muted">После ${fmtInt(d.lock_policy?.attempts || 3)} неверных попыток вход блокируется на ${fmtInt(d.lock_policy?.seconds || 30)} секунд. Блокировка хранится в журнале попыток входа и переживает обновление страницы.</p>
      </section>
      <section class="panel">
        <div class="panel__head"><h2>Таблицы</h2><span class="muted">записей в каждой</span></div>
        <div class="table-wrap db-tables"><table><thead><tr><th>Таблица</th><th class="t-right">Записей</th></tr></thead><tbody>${tables}</tbody></table></div>
        <p class="muted">Представлений в схеме: ${fmtInt(viewCount)}. Остатки букетов хранятся в поле stock_qty и меняются триггерами при каждой позиции заказа.</p>
      </section>
    </div>
    <div class="grid-2">
      <section class="panel">
        <div class="panel__head"><h2>Триггеры</h2><span class="muted">нажмите «Проверить»</span></div>
        <div class="db-list">${triggers}</div>
      </section>
      <section class="panel">
        <div class="panel__head"><h2>Хранимые процедуры</h2><span class="muted">нажмите «Выполнить»</span></div>
        <div class="db-list">${procedures}</div>
        <div class="panel__head panel__head--sub"><h2>Функции</h2></div>
        <div class="db-list">${functions}</div>
      </section>
    </div>
    <section class="panel">
      <div class="panel__head"><h2>Добавление, изменение и удаление</h2><span class="muted">реальные операции в транзакции</span></div>
      <div class="db-actions">
        <button class="btn btn--accent" data-db-crud="insert">Добавить</button>
        <button class="btn btn--accent" data-db-crud="update">Изменить</button>
        <button class="btn btn--accent" data-db-crud="delete">Удалить</button>
      </div>
      <div id="dbCrudResult" class="db-result-wrap"><div class="empty">Выберите операцию. Записи создаются и отменяются в реальной транзакции.</div></div>
    </section>
    <div class="grid-2">
      <section class="panel"><div class="panel__head"><h2>Результат работы триггера</h2></div><div id="dbTriggerResult" class="db-result-wrap"><div class="empty">Выберите триггер для контрольного запуска.</div></div></section>
      <section class="panel"><div class="panel__head"><h2>Результат работы процедуры</h2></div><div id="dbProcedureResult" class="db-result-wrap"><div class="empty">Выберите процедуру.</div></div></section>
    </div>`;
}
async function runDbTrigger(name) {
  const box = $('#dbTriggerResult');
  if (box) box.innerHTML = loading('Выполняется триггер…');
  try {
    const data = await api('/db-demo/trigger', { method: 'POST', body: JSON.stringify({ trigger: name }) });
    if (box) box.innerHTML = dbDemoResult(data);
    toast('Триггер сработал, изменения отменены');
  } catch (err) {
    if (box) box.innerHTML = errorPanel(err.message);
    toast(err.message, 'error');
  }
}
async function runDbProcedure(name) {
  const box = $('#dbProcedureResult');
  if (box) box.innerHTML = loading('Выполняется процедура…');
  try {
    const data = await api('/db-demo/procedure', { method: 'POST', body: JSON.stringify({ procedure: name }) });
    if (box) box.innerHTML = dbDemoResult(data);
    toast('Процедура выполнена');
  } catch (err) {
    if (box) box.innerHTML = errorPanel(err.message);
    toast(err.message, 'error');
  }
}
async function runDbCrud(action) {
  const box = $('#dbCrudResult');
  if (box && box.querySelector('.empty')) box.innerHTML = '';
  const slot = document.createElement('div');
  slot.className = 'db-result-slot';
  slot.innerHTML = loading('Выполняется операция…');
  if (box) box.appendChild(slot);
  try {
    const data = await api('/db-demo/crud', { method: 'POST', body: JSON.stringify({ action }) });
    slot.innerHTML = dbDemoResult(data);
    toast('Операция выполнена в транзакции и отменена');
  } catch (err) {
    slot.innerHTML = errorPanel(err.message);
    toast(err.message, 'error');
  }
}

/* ---------- journal ---------- */
async function loadJournal() {
  const params = new URLSearchParams({ limit: '150' });
  if (state.journalSection) params.set('section', state.journalSection);
  if (state.journalUser) params.set('username', state.journalUser);
  if (state.journalRole) params.set('role', state.journalRole);
  const data = await api(`/journal?${params.toString()}`);
  state.data.journal = data;
  renderJournal();
}
function renderJournal() {
  const data = state.data.journal;
  if (!data) return;
  const rows = data.actions || [];
  const sectionCell = (s) => escapeHtml(journalSectionLabels[s] || s);
  const actionCell = (a) => escapeHtml(journalActionLabels[a] || a);
  const detailsCell = (text) => {
    const replacements = { new: 'новый', confirmed: 'подтверждён', assembling: 'собирается', delivering: 'доставляется', completed: 'выполнен', cancelled: 'отменён' };
    return escapeHtml(String(text || '—').replace(/\b(new|confirmed|assembling|delivering|completed|cancelled)\b/g, (word) => replacements[word] || word));
  };
  const roleCell = (role) => {
    if (role === 'admin') return badge('админ', 'badge--confirmed');
    if (role === 'client') return badge('клиент', 'badge--stock-low');
    return badge('менеджер', 'badge--assembling');
  };
  $('#content').innerHTML = `
    <div class="page-head"><div><h2>Журнал действий</h2><p>Что делали сотрудники и клиенты: заказы, каталог, клиенты, отзывы, настройки и попытки доступа.</p></div><div class="page-head__actions"><button class="btn btn--ghost" data-action="refresh">Обновить</button></div></div>
    <div class="toolbar">
      <select id="journalSection" class="cell-input">
        <option value="">Все разделы</option>
        ${(data.sections || []).map((s) => `<option value="${escapeAttr(s)}" ${state.journalSection === s ? 'selected' : ''}>${sectionCell(s)}</option>`).join('')}
      </select>
      <select id="journalUser" class="cell-input">
        <option value="">Все пользователи</option>
        ${(data.users || []).map((u) => `<option value="${escapeAttr(u)}" ${state.journalUser === u ? 'selected' : ''}>${escapeHtml(u)}</option>`).join('')}
      </select>
      <select id="journalRole" class="cell-input">
        <option value="">Все роли</option>
        ${(data.roles || []).map((r) => `<option value="${escapeAttr(r)}" ${state.journalRole === r ? 'selected' : ''}>${escapeHtml(journalRoleLabels[r] || r)}</option>`).join('')}
      </select>
      <span class="spacer"></span>
      <span class="muted">Показано ${fmtInt(rows.length)} из ${fmtInt(data.total || 0)}</span>
    </div>
    <div class="table-wrap"><table><thead><tr><th>Когда</th><th>Кто</th><th>Роль</th><th>Раздел</th><th>Действие</th><th>Объект</th><th>Подробности</th></tr></thead><tbody>
      ${rows.map((a) => `<tr>
        <td class="nowrap">${fmtDate(a.created_at)}</td>
        <td><strong>${escapeHtml(a.username)}</strong></td>
        <td>${roleCell(a.role)}</td>
        <td>${sectionCell(a.section)}</td>
        <td>${actionCell(a.action)}</td>
        <td>${escapeHtml(a.target || '—')}</td>
        <td class="muted">${detailsCell(a.details)}</td>
      </tr>`).join('') || '<tr><td colspan="7" class="empty">Действий пока нет</td></tr>'}
    </tbody></table></div>`;
  const selSection = $('#journalSection');
  const selUser = $('#journalUser');
  const selRole = $('#journalRole');
  if (selSection) selSection.addEventListener('change', () => { state.journalSection = selSection.value; loadJournal(); });
  if (selUser) selUser.addEventListener('change', () => { state.journalUser = selUser.value; loadJournal(); });
  if (selRole) selRole.addEventListener('change', () => { state.journalRole = selRole.value; loadJournal(); });
}

/* ---------- global events ---------- */
document.addEventListener('click', (event) => {
  const close = event.target.closest('[data-close-modal]');
  if (close) { closeModal(); return; }

  const route = event.target.closest('[data-route]');
  if (route) { navigate(route.dataset.route); return; }

  const action = event.target.closest('[data-action]');
  if (action) {
    const name = action.dataset.action;
    if (name === 'refresh') { refreshCurrent(); return; }
    if (name === 'logout') { logout(true); return; }
    if (name === 'new-bouquet') { openBouquetForm(); return; }
    if (name === 'new-order') { openNewOrder(); return; }
    if (name === 'new-client') { openClientForm(); return; }
  }

  const dbTrigger = event.target.closest('[data-db-trigger]');
  if (dbTrigger) { runDbTrigger(dbTrigger.dataset.dbTrigger); return; }

  const dbProcedure = event.target.closest('[data-db-procedure]');
  if (dbProcedure) { runDbProcedure(dbProcedure.dataset.dbProcedure); return; }

  const dbCrud = event.target.closest('[data-db-crud]');
  if (dbCrud) { runDbCrud(dbCrud.dataset.dbCrud); return; }

  const addRow = event.target.closest('[data-add-row]');
  if (addRow) {
    const tbody = $('#noItems');
    if (tbody) {
      const current = tbody.querySelector('select[name="code"]')?.value || '';
      tbody.insertAdjacentHTML('beforeend', newOrderItemsRow(state.data.bouquetOptions || [], current));
      const form = $('#newOrderForm');
      if (form) form.dispatchEvent(new Event('input', { bubbles: true }));
    }
    return;
  }

  const dropRow = event.target.closest('[data-drop-row]');
  if (dropRow) {
    const rows = $$('#noItems .no-row');
    if (rows.length <= 1) { toast('В заказе должна остаться хотя бы одна позиция', 'error'); return; }
    dropRow.closest('.no-row').remove();
    const form = $('#newOrderForm');
    if (form) form.dispatchEvent(new Event('input', { bubbles: true }));
    return;
  }

  const itemAdd = event.target.closest('[data-item-add]');
  if (itemAdd) { addOrderItem(Number(itemAdd.dataset.orderId)); return; }

  const itemSave = event.target.closest('[data-item-save]');
  if (itemSave) { saveOrderItem(Number(itemSave.dataset.orderId), Number(itemSave.dataset.itemSave)); return; }

  const itemDel = event.target.closest('[data-item-del]');
  if (itemDel) { removeOrderItem(Number(itemDel.dataset.orderId), Number(itemDel.dataset.itemDel)); return; }

  const filter = event.target.closest('[data-order-filter]');
  if (filter) { state.orderFilter = filter.dataset.orderFilter; renderOrders(); return; }

  const editBouquet = event.target.closest('[data-edit-bouquet]');
  if (editBouquet) { openBouquetForm(Number(editBouquet.dataset.editBouquet)); return; }

  const archive = event.target.closest('[data-archive-bouquet]');
  if (archive) { archiveBouquet(Number(archive.dataset.archiveBouquet)); return; }

  const openOrderNode = event.target.closest('[data-open-order]');
  if (openOrderNode) { openOrder(Number(openOrderNode.dataset.openOrder)); return; }

  const openClientNode = event.target.closest('[data-open-client]');
  if (openClientNode) { openClient(Number(openClientNode.dataset.openClient)); return; }

  const editClient = event.target.closest('[data-edit-client]');
  if (editClient) { openClientForm(Number(editClient.dataset.editClient)); return; }

  const toggle = event.target.closest('[data-toggle-review]');
  if (toggle) { toggleReview(Number(toggle.dataset.toggleReview), Number(toggle.dataset.published) === 1); return; }

  const del = event.target.closest('[data-delete-review]');
  if (del) { deleteReview(Number(del.dataset.deleteReview)); return; }
});
document.addEventListener('click', (event) => {
  if (event.target.classList && event.target.classList.contains('modal-backdrop')) closeModal();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') closeModal();
});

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

/* ---------- boot ---------- */
async function boot() {
  setupPasswordToggles();
  if (!/^(127\.0\.0\.1|localhost)$/.test(location.hostname)) {
    $$('a[href^="http://127.0.0.1:8780"]').forEach((link) => { link.href = '../'; });
  }
  const loginForm = $('#loginForm');
  if (loginForm) loginForm.addEventListener('submit', doLogin);
  const burger = $('#burger');
  const sidebar = $('#sidebar');
  if (burger && sidebar) burger.addEventListener('click', () => sidebar.classList.toggle('is-open'));
  window.addEventListener('hashchange', () => {
    if (!state.token) return;
    const route = location.hash.replace('#', '') || defaultRoute();
    if (route !== state.route) navigate(route);
  });

  if (!state.token) {
    showLogin();
    restoreLoginCooldown();
    return;
  }
  try {
    const me = await api('/me');
    state.user = me.user;
    showApp();
    const target = location.hash.replace('#', '') || defaultRoute();
    await navigate(target);
  } catch (err) {
    clearAuth();
    showLogin('Сессия истекла — войдите заново');
  }
}

boot();
