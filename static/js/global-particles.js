/* QCurso - Canvas 2D inspirado no Particles (React Bits). Sem dependencias. */
(() => {
  'use strict';
  const canvas = document.getElementById('qc-global-particles');
  if (!canvas || !document.body || canvas.dataset.started) return;
  const ctx = canvas.getContext('2d', { alpha: true });
  if (!ctx) return;
  canvas.dataset.started = 'true';
  const root = document.documentElement;
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const coarse = window.matchMedia('(pointer: coarse)');
  let width = 1, height = 1, ratio = 1, dots = [], sprites = [], raf = 0;
  let last = 0, elapsed = 0, light = false;
  let targetX = 0, targetY = 0, offsetX = 0, offsetY = 0;
  let stopped = false;
  const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
  const wrap = (n, span) => ((n % span) + span) % span;
  const active = () => !motion.matches && !document.hidden && !stopped;
  function makeSprite(rgb) {
    const image = document.createElement('canvas');
    image.width = image.height = 48;
    const c = image.getContext('2d');
    const gradient = c.createRadialGradient(24, 24, 0, 24, 24, 24);
    gradient.addColorStop(0, `rgba(${rgb},1)`);
    gradient.addColorStop(.24, `rgba(${rgb},.94)`);
    gradient.addColorStop(.43, `rgba(${rgb},.32)`);
    gradient.addColorStop(1, `rgba(${rgb},0)`);
    c.fillStyle = gradient; c.fillRect(0, 0, 48, 48);
    return image;
  }
  function palette() {
    light = root.dataset.theme === 'light';
    sprites = (light ? ['85,92,111','132,79,90','66,73,90'] : ['255,255,255','226,231,244','255,255,255']).map(makeSprite);
  }
  function rebuild() {
    const mobile = width <= 768 || coarse.matches;
    const count = Math.min(mobile ? 80 : 200, Math.max(45, Math.round(width * height / (mobile ? 5500 : 6800))));
    dots = Array.from({length: count}, () => ({
      x: Math.random(), y: Math.random(), z: Math.random(),
      phase: Math.random() * Math.PI * 2, wave: .45 + Math.random() * .6,
      vx: (Math.random() - .5) * 4, vy: (Math.random() - .5) * 4,
      color: Math.floor(Math.random() * 3)
    }));
  }
  function draw() {
    ctx.clearRect(0, 0, width, height);
    for (const p of dots) {
      const depth = .3 + p.z * .7;
      const x = wrap(p.x * width + p.vx * elapsed + Math.sin(elapsed * .22 + p.phase) * 9 * depth + offsetX * depth + 20, width + 40) - 20;
      const y = wrap(p.y * height + p.vy * elapsed + Math.cos(elapsed * .19 + p.phase) * 9 * depth + offsetY * depth + 20, height + 40) - 20;
      const twinkle = .82 + .18 * Math.sin(elapsed * p.wave + p.phase);
      const size = 3.3 + 9 * p.z * p.z;
      ctx.globalAlpha = (light ? .12 + .24 * depth : .19 + .48 * depth) * twinkle;
      ctx.drawImage(sprites[p.color], x - size / 2, y - size / 2, size, size);
    }
    ctx.globalAlpha = 1;
  }
  function cancel() { if (raf) cancelAnimationFrame(raf); raf = 0; last = 0; }
  function frame(now) {
    raf = 0;
    if (!active()) return;
    if (!last || now - last >= 1000 / 30 - 1) {
      const dt = last ? clamp((now - last) / 1000, 0, .08) : 0;
      last = now; elapsed += dt;
      const smoothing = 1 - Math.exp(-dt * 4);
      offsetX += (targetX - offsetX) * smoothing;
      offsetY += (targetY - offsetY) * smoothing;
      draw();
    }
    raf = requestAnimationFrame(frame);
  }
  function wake() { if (active() && !raf) raf = requestAnimationFrame(frame); }
  function resize() {
    width = Math.max(1, canvas.clientWidth); height = Math.max(1, canvas.clientHeight);
    ratio = Math.min(window.devicePixelRatio || 1, 1.5, Math.sqrt(2500000 / (width * height)));
    canvas.width = Math.max(1, Math.round(width * ratio));
    canvas.height = Math.max(1, Math.round(height * ratio));
    ctx.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
    rebuild(); draw(); wake();
  }
  function sync() { cancel(); targetX = targetY = offsetX = offsetY = 0; if (!document.hidden && !stopped) draw(); wake(); }
  window.addEventListener('pointermove', e => {
    if (e.pointerType !== 'mouse' || !active() || coarse.matches) return;
    targetX = -(e.clientX / Math.max(width, 1) - .5) * 24;
    targetY = -(e.clientY / Math.max(height, 1) - .5) * 24;
  }, { passive: true });
  root.addEventListener('pointerleave', () => { targetX = targetY = 0; });
  window.addEventListener('resize', resize, { passive: true });
  document.addEventListener('visibilitychange', sync);
  motion.addEventListener('change', sync);
  coarse.addEventListener('change', resize);
  new MutationObserver(() => { if (light !== (root.dataset.theme === 'light')) { palette(); draw(); } }).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
  window.addEventListener('pagehide', () => { stopped = true; cancel(); });
  window.addEventListener('pageshow', () => { stopped = false; sync(); });
  document.body.classList.add('qc-particles-enabled');
  palette(); resize();
})();
