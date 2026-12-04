/* Native scrolling; no React, wheel interception, or network dependencies. */
(() => {
  'use strict';
  const root = document.querySelector('[data-qc-scroll-catalog]');
  if (!root) return;
  const grid = root.querySelector('.qc-course-grid');
  const toolbar = root.querySelector('.qc-stack-toolbar');
  const toggle = root.querySelector('.qc-stack-toggle');
  if (!grid || !toolbar || !toggle || !window.matchMedia || !window.CSS || !CSS.supports('position','sticky')) return;
  const cards = Array.from(grid.children).filter(el => el.classList.contains('qc-course-card'));
  if (cards.length < 2) return;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let wantsStack = !motion.matches, active = false, frame = 0, resizeFrame = 0;
  toolbar.hidden = false;
  function reset() {
    root.classList.remove('qc-stack-on');
    for (const card of cards) for (const key of ['--qc-pin','--qc-z','--qc-scale','--qc-dim']) card.style.removeProperty(key);
    active = false;
  }
  function update() {
    frame = 0;
    if (!active) return;
    const positions = cards.map(card => ({top:card.getBoundingClientRect().top, height:card.offsetHeight}));
    let depth = 0;
    for (let i = cards.length - 1; i >= 0; i--) {
      if (i < cards.length - 1) {
        const a = positions[i], b = positions[i+1];
        depth += Math.max(0, Math.min(1, (a.top + a.height - b.top) / Math.max(1, a.height - 12)));
      }
      cards[i].style.setProperty('--qc-scale', Math.max(.82, 1 - .045 * depth).toFixed(4));
      cards[i].style.setProperty('--qc-dim', Math.min(.38, 1 - Math.pow(.87, depth)).toFixed(3));
    }
  }
  function schedule() { if (active && !frame) frame = requestAnimationFrame(update); }
  function layout() {
    resizeFrame = 0;
    reset();
    const header = document.querySelector('.header');
    const nav = document.querySelector('.navigation');
    const top = Math.max(12, header ? header.getBoundingClientRect().bottom + 14 : 12);
    const bottom = nav && getComputedStyle(nav).position === 'fixed' && nav.getBoundingClientRect().bottom >= innerHeight - 2 && nav.getBoundingClientRect().height < innerHeight / 2 ? nav.getBoundingClientRect().height : 0;
    // Avoid sticky layouts inside an unexpected scroll/overflow container.
    let safe = true;
    for (let p=grid.parentElement; p && p!==document.body && p!==document.documentElement; p=p.parentElement) {
      if (['hidden','auto','scroll','overlay'].includes(getComputedStyle(p).overflowY)) { safe=false; break; }
    }
    if (wantsStack && !motion.matches && safe) {
      root.classList.add('qc-stack-on');
      const maxOffset = Math.min(48, (cards.length-1)*12);
      const available = innerHeight - top - bottom - maxOffset - 16;
      if (available >= 180 && cards.every(c => c.offsetHeight <= available)) {
        cards.forEach((c,i) => { c.style.setProperty('--qc-pin',`${top+i*maxOffset/(cards.length-1)}px`); c.style.setProperty('--qc-z',String(i+1)); });
        active=true;
      } else reset();
    }
    toggle.textContent = active ? 'Exibir em lista' : 'Exibir em pilha';
    toggle.setAttribute('aria-pressed',String(active));
    toggle.disabled = motion.matches;
    root.querySelector('[data-qc-stack-hint]').textContent = active ? 'Role a página para explorar os preparatórios.' : (motion.matches ? 'Animação reduzida nas preferências do dispositivo.' : 'Visualização em lista. A pilha é ativada quando há espaço suficiente na tela.');
    schedule();
  }
  function scheduleLayout(){ if (!resizeFrame) resizeFrame=requestAnimationFrame(layout); }
  toggle.addEventListener('click', () => { wantsStack = !active; layout(); });
  // Keyboard navigation always reveals every link in the normal grid.
  document.addEventListener('keydown', e => { if(e.key==='Tab' && active) { wantsStack=false; layout(); } }, true);
  window.addEventListener('scroll', schedule, {passive:true});
  window.addEventListener('resize', scheduleLayout, {passive:true});
  if (motion.addEventListener) motion.addEventListener('change',()=>{ wantsStack=!motion.matches; scheduleLayout(); });
  if(document.fonts && document.fonts.ready) document.fonts.ready.then(scheduleLayout);
  layout();
})();
