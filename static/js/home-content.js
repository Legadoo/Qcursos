(() => {
  'use strict';
  if (!window.IntersectionObserver || !window.matchMedia || !Element.prototype.animate) return;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  if (motion.matches) return;
  const groups = document.querySelectorAll('[data-qc-home-reveal]');
  const running = new Set();
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      observer.unobserve(entry.target);
      if (motion.matches) continue;
      const targets = entry.target.classList.contains('feature-grid') ? [...entry.target.children] : [entry.target];
      targets.forEach((el, i) => {
        // Do not move focused elements or interfere with the ScrollStack transforms.
        if (el.contains(document.activeElement)) return;
        const animation = el.animate([{opacity:0,transform:'translateY(100px)'},{opacity:1,transform:'translateY(0)'}],{
          duration:800,delay:i*80,easing:'cubic-bezier(.22,1,.36,1)',fill:'backwards'
        });
        running.add(animation);
        animation.finished.then(()=>running.delete(animation),()=>running.delete(animation));
      });
    }
  }, {threshold:.1});
  groups.forEach(el=>observer.observe(el));
  function stop(){observer.disconnect();running.forEach(a=>a.cancel());running.clear();}
  if (motion.addEventListener) motion.addEventListener('change',()=>{if(motion.matches)stop();});
  document.addEventListener('focusin',e=>{for(const a of running){if(a.effect?.target?.contains(e.target))a.cancel();}});
})();
