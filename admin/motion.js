/* ============================================================
   Культ цветов — анимации панели администратора/менеджера.
   Необязательный слой: если скрипт не загрузится, панель продолжит
   работать как раньше.
   ============================================================ */
(() => {
  'use strict';

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const isReduced = () => reduceMotion.matches;
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* ---------- ripple от нажатия ---------- */
  const RIPPLE_SELECTOR = '.btn, .icon-btn, .nav__item, .modal-close, .password-toggle';

  function setupRipple() {
    document.addEventListener('pointerdown', (event) => {
      if (isReduced()) return;
      if (event.button !== undefined && event.button !== 0) return;
      const target = event.target;
      const host = target && target.closest ? target.closest(RIPPLE_SELECTOR) : null;
      if (!host || host.disabled || host.getAttribute('aria-disabled') === 'true') return;
      const rect = host.getBoundingClientRect();
      if (!rect.width || !rect.height) return;

      if (window.getComputedStyle(host).position === 'static') {
        host.style.position = 'relative';
      }
      host.classList.add('motion-ripple-host');

      const size = Math.max(rect.width, rect.height) * 2.05;
      const ripple = document.createElement('span');
      ripple.className = 'motion-ripple';
      ripple.style.width = `${size}px`;
      ripple.style.height = `${size}px`;
      ripple.style.left = `${event.clientX - rect.left - size / 2}px`;
      ripple.style.top = `${event.clientY - rect.top - size / 2}px`;
      host.appendChild(ripple);

      let removed = false;
      const cleanup = () => {
        if (removed) return;
        removed = true;
        ripple.remove();
      };
      ripple.addEventListener('animationend', cleanup, { once: true });
      window.setTimeout(cleanup, 900);
    }, { passive: true });
  }

  /* ---------- пульс счётчика новых заказов в меню ---------- */
  function setupCounterPulse() {
    const badge = $('#navOrders');
    if (!badge) return;
    let last = badge.textContent;
    const observer = new MutationObserver(() => {
      const next = badge.textContent;
      if (next === last) return;
      last = next;
      badge.classList.remove('is-pulse');
      void badge.offsetWidth;
      badge.classList.add('is-pulse');
      window.setTimeout(() => badge.classList.remove('is-pulse'), 520);
    });
    observer.observe(badge, { childList: true, characterData: true, subtree: true });
  }

  /* ---------- анимация чисел в карточках статистики ---------- */
  function animateNumber(element) {
    if (isReduced()) return;
    const raw = (element.textContent || '').trim();
    const match = raw.match(/\d+(?:[\s\u00A0\u202F]\d{3})*(?:[.,]\d+)?/);
    if (!match) return;
    const normalized = match[0].replace(/[\s\u00A0\u202F]/g, '').replace(',', '.');
    const target = Number(normalized);
    if (!Number.isFinite(target) || target <= 0) return;

    const decimals = normalized.includes('.') ? normalized.split('.')[1].length : 0;
    const prefix = raw.slice(0, match.index);
    const suffix = raw.slice(match.index + match[0].length);
    const formatter = new Intl.NumberFormat('ru-RU', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals
    });
    const duration = 850;
    const start = performance.now();

    const frame = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      element.textContent = `${prefix}${formatter.format(target * eased)}${suffix}`;
      if (progress < 1) window.requestAnimationFrame(frame);
      else element.textContent = raw;
    };
    element.textContent = `${prefix}${formatter.format(0)}${suffix}`;
    window.requestAnimationFrame(frame);
  }

  /* ---------- рост столбцов графиков и полос ---------- */
  function animateCharts(root) {
    if (isReduced()) return;
    $$('.chart__bar', root).forEach((bar, index) => {
      const targetHeight = bar.style.height || '0%';
      bar.animate(
        [{ height: '0%' }, { height: targetHeight }],
        {
          duration: 650,
          delay: 120 + Math.min(index, 16) * 35,
          easing: 'cubic-bezier(.22, .75, .22, 1)',
          fill: 'backwards'
        }
      );
    });
    $$('.bar-row__fill', root).forEach((fill, index) => {
      fill.animate(
        [{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }],
        {
          duration: 650,
          delay: 140 + Math.min(index, 8) * 55,
          easing: 'cubic-bezier(.22, .75, .22, 1)',
          fill: 'backwards'
        }
      );
    });
  }

  /* ---------- заголовок раздела ---------- */
  function animateHeading() {
    if (isReduced()) return;
    [$('#pageTitle'), $('#pageSubtitle')].forEach((element, index) => {
      if (!element) return;
      element.animate(
        [
          { opacity: 0, transform: 'translateY(6px)' },
          { opacity: 1, transform: 'none' }
        ],
        {
          duration: 420,
          delay: index * 55,
          easing: 'cubic-bezier(.22, .75, .22, 1)'
        }
      );
    });
  }

  /* ---------- появление нового содержимого раздела ---------- */
  function enterContent(root) {
    if (!root) return;
    animateHeading();
    if (isReduced()) return;

    const blocks = [];
    Array.from(root.children).forEach((child) => {
      if (!(child instanceof Element)) return;
      if (child.matches('.stats-grid, .grid-2, .grid-3')) {
        Array.from(child.children).forEach((sub) => {
          if (sub instanceof Element) blocks.push(sub);
        });
      } else if (child.id === 'ordersTableWrap' || child.id === 'bouquetsTableWrap' || child.id === 'clientsTableWrap') {
        const first = child.firstElementChild;
        blocks.push(first && first.nodeType === 1 ? first : child);
      } else {
        blocks.push(child);
      }
    });

    const unique = [...new Set(blocks)].filter((element) => !element.hidden);
    unique.forEach((element, index) => {
      const order = Math.min(index, 10);
      element.style.setProperty('--i', String(order));
      element.classList.remove('motion-enter');
      void element.offsetWidth;
      element.classList.add('motion-enter');
      window.setTimeout(() => element.classList.remove('motion-enter'), 950 + order * 45);
    });

    $$('.stat__value', root).forEach(animateNumber);
    animateCharts(root);
  }

  window.KultAdminMotion = { enterContent };

  setupRipple();
  setupCounterPulse();
})();
