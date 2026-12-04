(() => {
  'use strict';
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const fine = matchMedia('(hover: hover) and (pointer: fine)');
  document.querySelectorAll('[data-qc-id-card]').forEach(root => {
    const metal = root.querySelector('.qc-id-metal');
    if (!metal) return;
    let frame = 0, x = 50, y = 20, rx = 0, ry = 0;
    const update = () => {
      frame = 0;
      metal.style.setProperty('--qc-id-x', `${x}%`);
      metal.style.setProperty('--qc-id-y', `${y}%`);
      metal.style.setProperty('--qc-id-rx', `${rx}deg`);
      metal.style.setProperty('--qc-id-ry', `${ry}deg`);
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(update); };
    const reset = () => { x = 50; y = 20; rx = ry = 0; schedule(); };
    root.addEventListener('pointermove', e => {
      if (reduced.matches || !fine.matches || e.pointerType !== 'mouse') return;
      const rect = root.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      x = Math.max(0, Math.min(100, (e.clientX - rect.left) / rect.width * 100));
      y = Math.max(0, Math.min(100, (e.clientY - rect.top) / rect.height * 100));
      rx = (50 - y) * .14; ry = (x - 50) * .14;
      schedule();
    }, {passive:true});
    root.addEventListener('pointerleave', reset);
    root.addEventListener('pointercancel', reset);
    reduced.addEventListener?.('change', reset);
    fine.addEventListener?.('change', reset);
  });
})();
