(() => {
  'use strict';
  const form = document.getElementById('qc-presence-form');
  if (!form || !window.fetch) return;
  const token = form.querySelector('[name="csrfmiddlewaretoken"]');
  if (!token || !token.value) return;
  let running = false, stopped = false, last = 0;
  async function ping() {
    if (stopped || running || document.hidden || Date.now()-last < 60000) return;
    running = true; last = Date.now();
    try {
      const response = await fetch(form.action, {method:'POST', credentials:'same-origin',
        cache:'no-store', redirect:'manual', headers:{'X-CSRFToken':token.value}});
      if (response.type === 'opaqueredirect' || [401,403,405].includes(response.status)) stopped = true;
    } catch (_) { /* no retries in a tight loop */ }
    finally { running = false; }
  }
  document.addEventListener('visibilitychange', ping);
  window.addEventListener('pageshow', ping);
  setInterval(ping, 120000);
  ping();
})();
