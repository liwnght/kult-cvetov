/* ============================================================
   Культ цветов — переключатель тёмной темы.
   Начальное значение выставляется ещё в <head> (index.html),
   этот скрипт синхронизирует кнопки, aria-атрибуты, meta theme-color
   и запоминает выбор в localStorage (kult_theme_v1).
   ============================================================ */
(() => {
  'use strict';

  const STORAGE_KEY = 'kult_theme_v1';
  const root = document.documentElement;

  const currentTheme = () => (root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light');

  function applyTheme(theme, persist) {
    const next = theme === 'dark' ? 'dark' : 'light';
    const isDark = next === 'dark';
    root.setAttribute('data-theme', next);

    if (persist) {
      try { localStorage.setItem(STORAGE_KEY, next); } catch (error) { /* ignore */ }
    }

    document.querySelectorAll('[data-theme-toggle]').forEach((button) => {
      button.setAttribute('aria-pressed', String(isDark));
      if (button.classList.contains('theme-toggle')) {
        button.setAttribute('aria-label', isDark ? 'Включить светлую тему' : 'Включить тёмную тему');
        button.title = isDark ? 'Светлая тема' : 'Тёмная тема';
      }
    });

    const meta = document.getElementById('themeColorMeta');
    if (meta) meta.setAttribute('content', isDark ? '#131016' : '#fbf8f4');
  }

  function init() {
    applyTheme(currentTheme(), false);
    document.querySelectorAll('[data-theme-toggle]').forEach((button) => {
      button.addEventListener('click', () => {
        applyTheme(currentTheme() === 'dark' ? 'light' : 'dark', true);
      });
    });
    window.addEventListener('storage', (event) => {
      if (event.key === STORAGE_KEY) applyTheme(event.newValue === 'dark' ? 'dark' : 'light', false);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
