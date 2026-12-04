(() => {
  const stage = document.querySelector('[data-qc-lanyard]');
  if (!stage) return;
  const card = stage.querySelector('[data-qc-flip]');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  let start = null, dragged = false;
  card.addEventListener('pointerdown', e => {
    if (reduce.matches || e.pointerType !== 'mouse' || e.button !== 0) return;
    start = e.clientX; dragged = false;
    card.setPointerCapture(e.pointerId);
  });
  card.addEventListener('pointermove', e => {
    if (start === null) return;
    const delta = e.clientX - start;
    if (Math.abs(delta) > 7) dragged = true;
    if (!dragged) return;
    stage.classList.add('is-dragging');
    stage.style.setProperty('--qc-swing', `${Math.max(-12,Math.min(12,delta / 7))}deg`);
  });
  function release() {
    start = null; stage.classList.remove('is-dragging');
    stage.style.setProperty('--qc-swing','0deg');
  }
  card.addEventListener('pointerup', release);
  card.addEventListener('pointercancel', () => {release(); dragged = false;});
  card.addEventListener('lostpointercapture', release);
  card.addEventListener('click', e => {
    if (dragged && e.detail !== 0) {dragged = false; return;}
    dragged = false;
    const flip = card.getAttribute('aria-pressed') !== 'true';
    card.setAttribute('aria-pressed', String(flip));
    card.querySelector('.qc-lanyard-front').setAttribute('aria-hidden', String(flip));
    card.querySelector('.qc-lanyard-back').setAttribute('aria-hidden', String(!flip));
  });
})();
