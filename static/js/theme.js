/* Preferência visual local; não contém dados pessoais nem credenciais. */
(() => {
    'use strict';
    const root = document.documentElement;
    const storageKey = 'qcurso-theme';
    let current = 'dark';
    try {
        const saved = localStorage.getItem(storageKey);
        if (saved === 'light' || saved === 'dark') current = saved;
    } catch (_) { /* A interface funciona sem armazenamento local. */ }
    root.dataset.theme = current;
    function update() {
        root.dataset.theme = current;
        const meta = document.getElementById('theme-color');
        if (meta) {
            const fallback = current === 'dark' ? '#101114' : '#f4f5f7';
            const color = document.body ? getComputedStyle(document.body).backgroundColor : fallback;
            meta.content = color && color !== 'transparent' && color !== 'rgba(0, 0, 0, 0)' ? color : fallback;
        }
        const button = document.querySelector('[data-theme-toggle]');
        if (button) {
            const label = current === 'dark' ? 'Ativar tema claro' : 'Ativar tema escuro';
            button.setAttribute('aria-label', label);
            button.title = label;
        }
    }
    document.addEventListener('DOMContentLoaded', () => {
        update();
        const button = document.querySelector('[data-theme-toggle]');
        if (button) button.addEventListener('click', () => {
            current = current === 'dark' ? 'light' : 'dark';
            try { localStorage.setItem(storageKey, current); } catch (_) {}
            update();
        });
        const home = document.querySelector('[data-nav="home"]');
        const catalog = document.querySelector('[data-nav="catalogo"]');
        if (home && catalog && location.pathname === new URL(home.href).pathname) {
            const syncNav = () => {
                const exploring = location.hash === '#catalogo';
                home.removeAttribute('aria-current');
                catalog.removeAttribute('aria-current');
                (exploring ? catalog : home).setAttribute('aria-current', exploring ? 'location' : 'page');
            };
            syncNav();
            window.addEventListener('hashchange', syncNav);
        }
    });
})();
