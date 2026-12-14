// CryoSpawn landing page: theme toggle, live host probe, portal links, count-up numbers,
// scroll reveals and snowfall that drifts away from the pointer.
function applyTheme(dark) {
    document.documentElement.classList.toggle('moonlight', dark);
    const icon = document.getElementById('theme-icon');
    icon.className = 'bi ' + (dark ? 'bi-sun' : 'bi-moon-stars');
    document.getElementById('theme-label').textContent = dark ? 'Daylight' : 'Moonlight';
    document.getElementById('theme-toggle').setAttribute('aria-label', 'Switch to ' + (dark ? 'daylight' : 'moonlight') + ' theme');
    try { localStorage.setItem('cryospawn_theme', dark ? 'moonlight' : 'daylight'); } catch (_) {}
}
function toggleTheme() {
    applyTheme(!document.documentElement.classList.contains('moonlight'));
}
(function initTheme() {
    let saved = '';
    try { saved = localStorage.getItem('cryospawn_theme') || ''; } catch (_) {}
    if (saved === 'moonlight') applyTheme(true);
})();

const DEFAULT_LIVE_HOST = 'https://cryospawn.zibai.space';

function getConfiguredHostUrl() {
    try {
        const params = new URLSearchParams(window.location.search);
        const paramHost = (params.get('host') || '').trim();
        if (paramHost && /^https?:\/\//i.test(paramHost)) {
            const clean = paramHost.replace(/\/+$/, '');
            localStorage.setItem('cryospawn_host_url', clean);
            return clean;
        }
        const saved = (localStorage.getItem('cryospawn_host_url') || '').trim();
        if (saved && /^https?:\/\//i.test(saved)) return saved.replace(/\/+$/, '');
    } catch (_) {}
    return DEFAULT_LIVE_HOST;
}

function getPagesRoot() {
    if (window.location.protocol === 'file:') return './';
    if (window.location.hostname.endsWith('github.io')) {
        const seg = window.location.pathname.split('/').filter(Boolean)[0] || '';
        return seg ? ('/' + seg + '/') : '/';
    }
    return '/';
}

function updatePortalLinks() {
    const pagesRoot = getPagesRoot();
    document.querySelectorAll('[data-pages-path]').forEach((el) => {
        const rel = el.getAttribute('data-pages-path') || '';
        el.setAttribute('href', pagesRoot + rel);
    });
}

function setHostStatus(state, main, note) {
    const pill = document.getElementById('host-status-pill');
    const dot = document.getElementById('host-status-dot');
    const mainEl = document.getElementById('host-status-main');
    const noteEl = document.getElementById('host-status-note');
    dot.className = 'status-dot ' + state;
    mainEl.textContent = main;
    noteEl.textContent = note || '';
    noteEl.hidden = !note;
    pill.title = note ? main + ' · ' + note : main;
}

function probeLiveHost() {
    const hostBase = getConfiguredHostUrl();
    const hostLabel = hostBase.replace(/^https?:\/\//i, '');
    setHostStatus('checking', `Checking live host (${hostLabel})...`);
    let settled = false;
    const img = new Image();
    const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        setHostStatus('offline', `Host Offline (${hostLabel})`, 'Browsing static GitHub Pages');
    }, 3500);
    img.onload = () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        setHostStatus('online', `Host Online · ${hostLabel}`);
    };
    img.onerror = () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        setHostStatus('offline', `Host Offline (${hostLabel})`, 'Browsing static GitHub Pages');
    };
    img.src = `${hostBase}/favicon.svg?probe=${Date.now()}`;
}

// Set Host URL: an inline form under the status pill (no browser prompt or alert)
const hostForm = document.getElementById('host-form');
const hostInput = document.getElementById('host-input');
const hostError = document.getElementById('host-error');
const hostButton = document.getElementById('host-config-btn');

function setHostFormOpen(open) {
    hostForm.hidden = !open;
    hostButton.setAttribute('aria-expanded', String(open));
    if (open) {
        hostInput.value = getConfiguredHostUrl();
        showHostError(false);
        hostInput.focus();
        hostInput.select();
    } else {
        hostButton.focus();
    }
}

function showHostError(show) {
    hostError.hidden = !show;
    hostInput.setAttribute('aria-invalid', String(show));
}

function configureHostUrl() {
    setHostFormOpen(hostForm.hidden);
}

hostForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const cleaned = hostInput.value.trim().replace(/\/+$/, '');
    if (!/^https?:\/\/\S+$/i.test(cleaned)) {
        showHostError(true);
        hostInput.focus();
        return;
    }
    try { localStorage.setItem('cryospawn_host_url', cleaned); } catch (_) {}
    setHostFormOpen(false);
    probeLiveHost();
});
hostInput.addEventListener('input', () => { if (!hostError.hidden) showHostError(false); });
document.getElementById('host-cancel').addEventListener('click', () => setHostFormOpen(false));
hostForm.addEventListener('keydown', (e) => { if (e.key === 'Escape') setHostFormOpen(false); });

updatePortalLinks();
probeLiveHost();

// Count-up numbers and filling bars. Each card starts when it scrolls into view:
// its bar grows from 0 to its percentage in step with its number.
// Final values are already in the HTML for no-JS and reduced motion.
const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function formatCount(value, dec) {
    return dec > 0 ? value.toFixed(dec) : Math.round(value).toLocaleString();
}

function finishGroup(group) {
    group.querySelectorAll('.count-up').forEach((el) => {
        el.textContent = formatCount(parseFloat(el.dataset.target || '0'), parseInt(el.dataset.decimals || '0', 10));
    });
    group.querySelectorAll('.fill-bar').forEach((bar) => {
        bar.style.width = bar.dataset.width || '100%';
        bar.classList.add('filled');
    });
}

function runGroup(group) {
    if (group.dataset.counted) return;
    group.dataset.counted = '1';
    if (reduceMotion) { finishGroup(group); return; }
    const counts = Array.from(group.querySelectorAll('.count-up')).map((el) => ({
        el, target: parseFloat(el.dataset.target || '0'), dec: parseInt(el.dataset.decimals || '0', 10)
    }));
    const bars = Array.from(group.querySelectorAll('.fill-bar')).map((bar) => ({
        bar, target: parseFloat(bar.dataset.width || '100')
    }));
    // Wait for the card's own fade-in (staggered by --d) before counting
    const order = parseInt(getComputedStyle(group).getPropertyValue('--d'), 10) || 0;
    const dur = 1400;
    setTimeout(() => {
        const start = performance.now();
        function step(now) {
            const p = Math.min(1, (now - start) / dur);
            const eased = 1 - Math.pow(1 - p, 3);
            counts.forEach((c) => { c.el.textContent = formatCount(c.target * eased, c.dec); });
            bars.forEach((b) => { b.bar.style.width = (b.target * eased).toFixed(2) + '%'; });
            if (p < 1) requestAnimationFrame(step);
            else finishGroup(group);
        }
        requestAnimationFrame(step);
    }, 250 + order * 80);
}

const countGroups = new Set();
document.querySelectorAll('.count-up, .fill-bar').forEach((el) => countGroups.add(el.closest('.glass-card') || el));

if (reduceMotion || !('IntersectionObserver' in window)) {
    countGroups.forEach(finishGroup);
} else {
    countGroups.forEach((group) => {
        group.querySelectorAll('.count-up').forEach((el) => { el.textContent = '0'; });
    });
    const countObserver = new IntersectionObserver((entries) => {
        entries.forEach((e) => {
            if (!e.isIntersecting) return;
            runGroup(e.target);
            countObserver.unobserve(e.target);
        });
    }, { threshold: 0.4 });
    countGroups.forEach((group) => countObserver.observe(group));
}

// Scroll reveals: sections fade up once; grids stagger their children
(function initReveal() {
    const targets = document.querySelectorAll('[data-reveal], [data-stagger]');
    document.querySelectorAll('[data-stagger]').forEach((grid) => {
        Array.from(grid.children).forEach((child, i) => child.style.setProperty('--d', i));
    });
    if (reduceMotion || !('IntersectionObserver' in window)) {
        targets.forEach((el) => el.classList.add('in'));
        return;
    }
    const io = new IntersectionObserver((entries) => {
        entries.forEach((e) => {
            if (!e.isIntersecting) return;
            e.target.classList.add('in');
            io.unobserve(e.target);
        });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    targets.forEach((el) => io.observe(el));
})();

// Pointer position, used only by the snowfall below
const pointer = { x: -9999, y: -9999, active: false };
if (!reduceMotion && window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches) {
    window.addEventListener('pointermove', (e) => { pointer.x = e.clientX; pointer.y = e.clientY; pointer.active = true; }, { passive: true });
    document.addEventListener('pointerleave', () => { pointer.active = false; });
}

// Gentle snowfall (text glyphs, so fillStyle tints them in both themes).
// Flakes swirl away from the pointer and drift back into the wind.
(function initSnow() {
    if (reduceMotion) return;
    const canvas = document.getElementById('snow-canvas');
    const ctx = canvas && canvas.getContext('2d');
    if (!ctx) return;
    // Sharp on high-density screens; fewer, smaller flakes on small screens
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    let small = false;
    const resize = () => {
        canvas.width = Math.round(window.innerWidth * dpr);
        canvas.height = Math.round(window.innerHeight * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        small = window.innerWidth < 640;
    };
    resize();
    window.addEventListener('resize', resize);
    const W = () => window.innerWidth, Hh = () => window.innerHeight;
    const count = window.innerWidth < 640 ? 16 : 34;
    const flakes = Array.from({ length: count }, (_, i) => ({
        x: Math.random() * W(),
        y: Math.random() * Hh(),
        size: 10 + Math.random() * 8,
        vy: 0.25 + Math.random() * 0.4,
        vx: (Math.random() - 0.5) * 0.25,
        px: 0,
        py: 0,
        rot: Math.random() * Math.PI,
        spin: (Math.random() - 0.5) * 0.01,
        a: 0.3 + Math.random() * 0.35,
        glyph: (i % 3 === 0) ? '\u2745' : '\u2744\uFE0E'
    }));
    const RADIUS = 130;
    function tick() {
        ctx.clearRect(0, 0, W(), Hh());
        const dark = document.documentElement.classList.contains('moonlight');
        ctx.fillStyle = dark ? '#bae6fd' : '#7dd3fc';
        for (const f of flakes) {
            if (pointer.active) {
                const dx = f.x - pointer.x, dy = f.y - pointer.y;
                const dist = Math.hypot(dx, dy);
                if (dist < RADIUS && dist > 0.1) {
                    const force = (1 - dist / RADIUS) * 0.9;
                    f.px += (dx / dist) * force - (dy / dist) * force * 0.35;
                    f.py += (dy / dist) * force + (dx / dist) * force * 0.35;
                    f.spin += 0.004 * force;
                }
            }
            f.px *= 0.92;
            f.py *= 0.92;
            f.spin = f.spin * 0.99 + (f.spin > 0 ? 0.00004 : -0.00004);
            f.rot += f.spin;
            f.y += f.vy + f.py;
            f.x += f.vx + f.px + Math.sin(f.y * 0.015) * 0.15;
            if (f.y > Hh() + 16) { f.y = -16; f.x = Math.random() * W(); }
            if (f.y < -24) f.y = Hh() + 12;
            if (f.x > W() + 16) f.x = -16;
            if (f.x < -16) f.x = W() + 16;
            ctx.save();
            ctx.globalAlpha = f.a;
            ctx.translate(f.x, f.y);
            ctx.rotate(f.rot);
            const size = small ? f.size * 0.75 : f.size;
            ctx.font = `${size}px sans-serif`;
            ctx.fillText(f.glyph, -size / 2, size / 3);
            ctx.restore();
        }
        requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
})();
