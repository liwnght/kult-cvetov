/* ============================================================
   Культ цветов — ротаторы контента.
   Необязательный слой: если скрипт не загрузится, на сайте
   останутся статичные «Букет дня» и фото из разметки.
   1) «Букет дня» на главном экране: 3 букета с плавной сменой.
   2) Фото в шапке каталога: плавная смена снимков мастерской.
   ============================================================ */
(() => {
  'use strict';

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const isReduced = () => reduceMotion.matches;
  const hasDialogsOpen = () => Boolean(document.querySelector('dialog[open]'));
  const isVisible = (element) => {
    if (!element) return false;
    if (element.closest('[hidden]')) return false;
    return Boolean(element.offsetWidth || element.offsetHeight || element.getClientRects().length);
  };

  /* ---------- «Букет дня» ---------- */
  const HERO_INTERVAL = 6000;
  const HERO_FADE_MS = 340;
  const HERO_TARGETS = [
    { id: 'pudrovy-rassvet', name: 'Пудровый рассвет', image: 'assets/img/pastel-roses.jpg', price: 169, stems: 21 },
    { id: 'piony-v-oblakah', name: 'Пионы в облаках', image: 'assets/img/peonies.jpg', price: 249, stems: 15 },
    { id: 'solnechny-veter', name: 'Солнечный ветер', image: 'assets/img/sunflower.jpg', price: 149, stems: 19 }
  ];

  const normalize = (value) => String(value || '').trim().toLowerCase().replace(/\s+/g, ' ');

  function findBouquet(target) {
    if (typeof BOUQUETS === 'undefined' || !Array.isArray(BOUQUETS)) return null;
    const byId = BOUQUETS.find((item) => item && item.id === target.id);
    if (byId) return byId;
    const wantedName = normalize(target.name);
    return BOUQUETS.find((item) => item && normalize(item.name) === wantedName) || null;
  }

  function resolveHeroBouquets() {
    return HERO_TARGETS.map((target) => {
      const product = findBouquet(target);
      if (!product) return { ...target, static: true };
      return {
        id: product.id || target.id,
        name: product.name || target.name,
        image: product.image || target.image,
        price: Number(product.price) > 0 ? Number(product.price) : target.price,
        stems: Number(product.stems) > 0 ? Number(product.stems) : target.stems
      };
    });
  }

  function preloadHeroImages() {
    resolveHeroBouquets().forEach((item) => {
      const image = new Image();
      image.src = item.image;
    });
  }

  function initHeroRotator() {
    const card = document.querySelector('.hero__card');
    if (!card) return;
    const photo = card.querySelector('.hero__card-photo img') || card.querySelector('img');
    const title = card.querySelector('.hero__card-text strong');
    const meta = card.querySelector('.hero__card-text > span:last-child');
    if (!photo || !title || !meta) return;

    preloadHeroImages();
    let swapTimer = null;
    let busy = false;

    const stemsLabel = (count) => `${count} ${plural(count, 'стебель', 'стебля', 'стеблей')}`;

    function paint(product) {
      if (photo.getAttribute('src') !== product.image) photo.src = product.image;
      photo.alt = `Букет «${product.name}»`;
      title.textContent = product.name;
      meta.textContent = `${stemsLabel(product.stems)} · ${formatPrice(product.price)}`;
      card.dataset.openBouquet = product.id;
    }

    function currentProduct(list) {
      const currentId = card.dataset.openBouquet;
      return list.find((item) => item.id === currentId) || null;
    }

    function advance() {
      if (busy || document.hidden || hasDialogsOpen() || !isVisible(card)) return;
      if (card.matches(':hover') || card.contains(document.activeElement)) return;

      const list = resolveHeroBouquets();
      if (list.length < 2) return;
      const current = currentProduct(list);
      const index = current ? list.indexOf(current) : -1;
      const next = list[(index + 1) % list.length];
      if (!next || (current && next.id === current.id)) return;

      if (isReduced()) {
        paint(next);
        return;
      }

      busy = true;
      card.classList.add('is-swapping');
      window.clearTimeout(swapTimer);
      swapTimer = window.setTimeout(() => {
        paint(next);
        card.classList.remove('is-swapping');
        busy = false;
      }, HERO_FADE_MS);
    }

    // при старте синхронизируем карточку с актуальным каталогом
    const initialList = resolveHeroBouquets();
    const initial = currentProduct(initialList);
    if (initial) paint(initial);

    // если букета нет в резервном каталоге (например, статичная демо-версия),
    // клик не открывает пустую карточку, а ведёт в каталог
    card.addEventListener('click', (event) => {
      if (typeof productById !== 'function' || productById(card.dataset.openBouquet)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (typeof setTab === 'function') setTab('catalog');
      if (typeof showToast === 'function') showToast('Посмотрите букеты в каталоге');
    });

    window.setInterval(advance, HERO_INTERVAL);

    window.addEventListener('kult:catalog-updated', () => {
      const list = resolveHeroBouquets();
      const current = currentProduct(list);
      if (current) paint(current);
      preloadHeroImages();
    });
  }

  /* ---------- фото в шапке каталога ---------- */
  const CATALOG_INTERVAL = 5200;
  const CATALOG_SLIDES = [
    { src: 'assets/img/shop-front.jpg', alt: 'Витрина цветочной мастерской «Культ цветов»' },
    { src: 'assets/img/shop.jpg', alt: 'Цветочная лавка на улице' },
    { src: 'assets/img/florist.jpg', alt: 'Флорист с букетом красных роз' }
  ];

  function initCatalogRotator() {
    const container = document.querySelector('.page-hero--catalog .page-hero__image') || document.querySelector('.page-hero__image');
    if (!container) return;
    const original = container.querySelector('img');
    if (!original) return;

    const originalSrc = original.getAttribute('src') || CATALOG_SLIDES[0].src;
    const slides = [
      { src: originalSrc, alt: original.getAttribute('alt') || 'Витрина цветочной мастерской' },
      ...CATALOG_SLIDES.filter((slide) => slide.src !== originalSrc)
    ];

    const images = slides.map((slide, index) => {
      let image = index === 0 ? original : null;
      if (!image) {
        image = document.createElement('img');
        image.src = slide.src;
        image.alt = slide.alt;
        image.width = 1400;
        image.height = 934;
        image.loading = 'lazy';
        image.decoding = 'async';
        container.appendChild(image);
      }
      image.classList.add('page-hero__slide');
      image.classList.toggle('is-active', index === 0);
      return image;
    });
    container.classList.add('has-slides');

    slides.slice(1).forEach((slide) => {
      const preload = new Image();
      preload.src = slide.src;
    });

    let active = 0;
    function show(index) {
      images.forEach((image, i) => image.classList.toggle('is-active', i === index));
      active = index;
    }

    window.setInterval(() => {
      if (document.hidden || hasDialogsOpen() || !isVisible(container)) return;
      if (container.matches(':hover') || container.contains(document.activeElement)) return;
      show((active + 1) % images.length);
    }, CATALOG_INTERVAL);
  }

  function init() {
    initHeroRotator();
    initCatalogRotator();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
