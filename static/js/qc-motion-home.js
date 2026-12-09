/* QCurso Motion: non-blocking brand intro, native carousel, optional reveal. */
(() => {
 'use strict';
 const motion = matchMedia('(prefers-reduced-motion: reduce)');
 const intro = document.querySelector('.qm-intro');
 let introAnimation;
 const dismiss = () => { if (intro) intro.hidden = true; if (introAnimation) introAnimation.cancel(); };
 if (intro && !motion.matches && intro.animate && !location.hash && !document.hidden) {
   let first = false;
   try { first = sessionStorage.getItem('qc-motion-intro-v2') !== '1'; if (first) sessionStorage.setItem('qc-motion-intro-v2','1'); } catch (_) {}
   if (first) {
     intro.hidden = false;
     introAnimation = intro.animate([{clipPath:'inset(0 0 0 0)'},{clipPath:'inset(0 0 100% 0)'}], {duration:640,easing:'cubic-bezier(.76,0,.24,1)'});
     introAnimation.finished.then(dismiss,dismiss);
     window.addEventListener('pointerdown',dismiss,{once:true,capture:true});
     window.addEventListener('keydown',dismiss,{once:true,capture:true});
     window.addEventListener('pagehide',dismiss,{once:true});
   }
 }
 const root = document.querySelector('[data-qc-scroll-catalog]');
 if (root) {
   const grid = root.querySelector('.qc-course-grid'), controls = root.querySelector('.qm-slide-controls');
   const cards = grid ? [...grid.querySelectorAll('.qc-course-card')] : [];
   if (grid && controls && cards.length > 1) {
     const prev=controls.querySelector('[data-qm-prev]'), next=controls.querySelector('[data-qm-next]'), status=controls.querySelector('[data-qm-slide-status]');
     const index = () => cards.reduce((best,card,i)=>Math.abs(card.getBoundingClientRect().left-grid.getBoundingClientRect().left)<Math.abs(cards[best].getBoundingClientRect().left-grid.getBoundingClientRect().left)?i:best,0);
     const update = () => {
       const max = grid.scrollWidth-grid.clientWidth;
       controls.hidden=root.classList.contains('qc-stack-on') || max<4;
       prev.disabled=grid.scrollLeft<4; next.disabled=grid.scrollLeft>=max-4;
       const value = `${String(index()+1).padStart(2,'0')} / ${String(cards.length).padStart(2,'0')}`;
       if(status.textContent!==value)status.textContent=value;
     };
     const step = direction => {const target=cards[Math.max(0,Math.min(cards.length-1,index()+direction))];grid.scrollTo({left:grid.scrollLeft+target.getBoundingClientRect().left-grid.getBoundingClientRect().left,behavior:motion.matches?'auto':'smooth'});};
     prev.addEventListener('click',()=>step(-1));next.addEventListener('click',()=>step(1));
     grid.addEventListener('scroll',update,{passive:true});window.addEventListener('resize',update,{passive:true});
     new MutationObserver(update).observe(root,{attributes:true,attributeFilter:['class']});
     if(window.ResizeObserver)new ResizeObserver(update).observe(grid);
     update();
   }
 }
 const running=new Set();
 let observer;
 if (!motion.matches && window.IntersectionObserver && Element.prototype.animate) {
   const targets=document.querySelectorAll('.qm-hero-copy > *, .qm-hero-art, .qc-motion-home .section-heading, .qc-motion-home .feature-card, .qc-motion-home .qc-account-panel');
   observer=new IntersectionObserver(entries=>{for(const e of entries){if(!e.isIntersecting)continue;observer.unobserve(e.target);if(motion.matches||e.target.contains(document.activeElement))continue;const a=e.target.animate([{opacity:0.4,transform:'translateY(18px)'},{opacity:1,transform:'translateY(0)'}],{duration:480,easing:'cubic-bezier(.22,1,.36,1)'});running.add(a);a.finished.then(()=>running.delete(a),()=>running.delete(a));}},{threshold:.12});
   targets.forEach(t=>observer.observe(t));
 }
 document.addEventListener('focusin',e=>{dismiss();for(const a of running){if(a.effect.target.contains(e.target))a.cancel();}});
 if(motion.addEventListener)motion.addEventListener('change',()=>{if(motion.matches){dismiss();if(observer)observer.disconnect();running.forEach(a=>a.cancel());}});
})();
