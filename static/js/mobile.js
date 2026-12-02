/* Native touch scroll, keyboard and optional arrow controls; no private data. */
(() => {
 'use strict';
 document.querySelectorAll('[data-qc-rail]').forEach(rail => {
   const wrap = rail.closest('.qc-rail-wrap');
   if (!wrap) return;
   const controls = wrap.querySelector('.qc-rail-buttons');
   const prev = wrap.querySelector('[data-rail-prev]');
   const next = wrap.querySelector('[data-rail-next]');
   if (!controls || !prev || !next) return;
   const update = () => {
     const max = Math.max(0, rail.scrollWidth - rail.clientWidth);
     controls.hidden = max < 3;
     prev.disabled = rail.scrollLeft < 3;
     next.disabled = rail.scrollLeft >= max - 3;
   };
   const step = direction => {
     const first = rail.querySelector('.st-course');
     const gap = parseFloat(getComputedStyle(rail).columnGap) || 0;
     const distance = first ? first.getBoundingClientRect().width + gap : rail.clientWidth;
     rail.scrollBy({left: direction * distance, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
   };
   prev.addEventListener('click', () => step(-1));
   next.addEventListener('click', () => step(1));
   rail.addEventListener('scroll', update, {passive:true});
   window.addEventListener('resize', update, {passive:true});
   if ('ResizeObserver' in window) new ResizeObserver(update).observe(rail);
   update();
 });
 const home = document.querySelector('[data-qc-home]');
 const courses = document.querySelector('[data-qc-courses]');
 if (home && courses && location.pathname === new URL(home.href).pathname) {
   const sync = () => {
     home.removeAttribute('aria-current'); courses.removeAttribute('aria-current');
     (location.hash === '#meus-preparatorios' ? courses : home).setAttribute('aria-current', 'page');
   };
   sync(); window.addEventListener('hashchange', sync);
 }
 const nav = document.querySelector('.mg-nav');
 const current = nav && nav.querySelector('[aria-current="page"]');
 if (current && nav.scrollWidth > nav.clientWidth) {
   nav.scrollLeft = Math.max(0, current.offsetLeft - nav.offsetLeft - (nav.clientWidth - current.clientWidth)/2);
 }
})();
