/* ============================================================
   Культ цветов — анимации и микровзаимодействия публичного сайта.
   Необязательный слой: если скрипт не загрузится, сайт продолжит
   работать как раньше.
   ============================================================ */
(() => {
  'use strict';

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const fineHover = window.matchMedia('(hover: hover) and (pointer: fine)');
  const isReduced = () => reduceMotion.matches;
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* ---------- прогресс прокрутки + кнопка «наверх» ---------- */
  function setupScrollUi() {
    const progress = document.createElement('div');
    progress.className = 'scroll-progress';
    progress.setAttribute('aria-hidden', 'true');
    const bar = document.createElement('span');
    bar.className = 'scroll-progress__bar';
    progress.appendChild(bar);
    document.body.appendChild(progress);

    const toTop = document.createElement('button');
    toTop.type = 'button';
    toTop.className = 'to-top';
    toTop.setAttribute('aria-label', 'Наверх');
    toTop.title = 'Наверх';
    toTop.innerHTML = '<svg class="to-top__ring" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21.5"/></svg>'
      + '<svg class="motion-arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>';
    document.body.appendChild(toTop);

    const ring = $('circle', toTop);
    const radius = parseFloat(ring.getAttribute('r')) || 21.5;
    const circumference = 2 * Math.PI * radius;
    ring.style.strokeDasharray = `${circumference}`;
    ring.style.strokeDashoffset = `${circumference}`;

    let ticking = false;
    const update = () => {
      ticking = false;
      const doc = document.documentElement;
      const max = Math.max(1, doc.scrollHeight - window.innerHeight);
      const y = window.scrollY || doc.scrollTop || 0;
      const progressValue = Math.min(1, Math.max(0, y / max));
      bar.style.transform = `scaleX(${progressValue})`;
      ring.style.strokeDashoffset = `${circumference * (1 - progressValue)}`;
      toTop.classList.toggle('is-visible', y > 480);
    };
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(update);
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    window.addEventListener('hashchange', onScroll);
    update();

    toTop.addEventListener('click', () => {
      window.scrollTo({ top: 0, behavior: isReduced() ? 'auto' : 'smooth' });
    });
  }

  /* ---------- волна (ripple) от нажатия ---------- */
  const RIPPLE_SELECTOR = '.btn, .add-button, .chip, .fav-button, .product-card__quick, '
    + '.size-option, .qty button, .password-toggle, .mobile-nav__link';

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

  /* ---------- блик, следующий за курсором на карточке ---------- */
  function setupSpotlight() {
    if (!fineHover.matches) return;
    document.addEventListener('pointermove', (event) => {
      if (isReduced()) return;
      const target = event.target;
      const card = target && target.closest ? target.closest('.product-card') : null;
      if (!card) return;
      const rect = card.getBoundingClientRect();
      card.style.setProperty('--spot-x', `${event.clientX - rect.left}px`);
      card.style.setProperty('--spot-y', `${event.clientY - rect.top}px`);
    }, { passive: true });
  }

  /* ---------- добавление в корзину: перелёт картинки ---------- */
  function flyToCart(sourceButton) {
    const target = $('#cartButton');
    if (!target) return;
    const card = sourceButton.closest('.product-card');
    const image = card ? card.querySelector('.product-card__media img') : null;
    const sourceRect = (image || sourceButton).getBoundingClientRect();
    const targetRect = target.getBoundingClientRect();
    if (!sourceRect.width || !sourceRect.height || !targetRect.width) return;

    const flyer = document.createElement('div');
    flyer.className = 'fly-to-cart';
    if (image) {
      flyer.style.backgroundImage = `url("${image.currentSrc || image.src}")`;
    } else {
      flyer.style.backgroundImage = 'linear-gradient(135deg, var(--accent-soft), var(--accent))';
    }
    document.body.appendChild(flyer);

    const width = 64;
    const height = 76;
    const startX = sourceRect.left + sourceRect.width / 2 - width / 2;
    const startY = sourceRect.top + sourceRect.height / 2 - height / 2;
    const endX = targetRect.left + targetRect.width / 2 - width / 2;
    const endY = targetRect.top + targetRect.height / 2 - height / 2;
    const midX = startX + (endX - startX) * 0.52;
    const midY = Math.min(startY, endY) - Math.min(110, Math.max(50, Math.abs(endX - startX) * 0.22));

    const animation = flyer.animate([
      { transform: `translate3d(${startX}px, ${startY}px, 0) scale(1) rotate(0deg)`, opacity: 1 },
      { transform: `translate3d(${midX}px, ${midY}px, 0) scale(.68) rotate(9deg)`, opacity: .95, offset: .55 },
      { transform: `translate3d(${endX}px, ${endY}px, 0) scale(.2) rotate(-12deg)`, opacity: .35 }
    ], {
      duration: 740,
      easing: 'cubic-bezier(.22, .72, .24, 1)'
    });

    const finish = () => {
      flyer.remove();
      target.classList.remove('is-landed', 'is-bumped');
      void target.offsetWidth;
      target.classList.add('is-landed', 'is-bumped');
      window.setTimeout(() => target.classList.remove('is-landed', 'is-bumped'), 650);
    };
    animation.addEventListener('finish', finish, { once: true });
    animation.addEventListener('cancel', () => flyer.remove(), { once: true });
  }

  function setupCartFx() {
    document.addEventListener('click', (event) => {
      const target = event.target;
      if (!target || !target.closest) return;

      const addButton = target.closest('[data-add]');
      if (addButton) {
        addButton.classList.remove('is-added');
        void addButton.offsetWidth;
        addButton.classList.add('is-added');
        window.setTimeout(() => addButton.classList.remove('is-added'), 650);
        if (!isReduced()) flyToCart(addButton);
      }

      const favorite = target.closest('[data-favorite]');
      if (favorite) {
        favorite.classList.remove('is-burst');
        void favorite.offsetWidth;
        favorite.classList.add('is-burst');
        window.setTimeout(() => favorite.classList.remove('is-burst'), 650);
      }
    });
  }

  setupScrollUi();
  setupRipple();
  setupSpotlight();
  setupCartFx();
})();
