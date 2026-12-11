// Shared layout, Alpine Daylight/Moonlight theme + animated backdrop, and xterm.js modal for CryoSpawn Admin

(function applyInitialAdminTheme() {
    try {
        if (localStorage.getItem('cryospawn_theme') === 'moonlight') {
            document.documentElement.classList.add('moonlight');
        }
    } catch (_) {}
})();

function ensureAdminCss() {
    if (!document.getElementById('cryo-admin-css')) {
        const link = document.createElement('link');
        link.id = 'cryo-admin-css';
        link.rel = 'stylesheet';
        link.href = '/admin.css?v=4';
        document.head.appendChild(link);
    }
}

function isAdminMoonlight() {
    return document.documentElement.classList.contains('moonlight');
}

function updateAdminThemeToggleUI() {
    const dark = isAdminMoonlight();
    const label = dark ? '☀️ Alpine Daylight' : '🌙 Alpine Moonlight';
    document.querySelectorAll('[data-admin-theme-btn]').forEach(btn => {
        btn.textContent = label;
    });
}

function setAdminMoonlight(dark) {
    document.documentElement.classList.toggle('moonlight', !!dark);
    try { localStorage.setItem('cryospawn_theme', dark ? 'moonlight' : 'daylight'); } catch (_) {}
    updateAdminThemeToggleUI();
}

function toggleAdminTheme() {
    setAdminMoonlight(!isAdminMoonlight());
}

function initAdminAlpineBackdrop() {
    ensureAdminCss();
    if (typeof document === 'undefined' || !document.head || !document.body) return;
    if (!document.querySelector('link[rel="icon"]')) {
        const iconLink = document.createElement('link');
        iconLink.rel = 'icon';
        iconLink.type = 'image/svg+xml';
        iconLink.href = '/favicon.svg';
        document.head.appendChild(iconLink);
    }
    if (document.getElementById('cryo-alpine-backdrop')) return;
    document.body.classList.remove('bg-[#f0f7fc]');

    if (!document.querySelector('.alpine-horizon')) {
        const horizon = document.createElement('div');
        horizon.className = 'alpine-horizon';
        horizon.setAttribute('aria-hidden', 'true');
        document.body.insertBefore(horizon, document.body.firstChild);
    }

    if (!document.querySelector('.alpine-weather-layer')) {
        const weather = document.createElement('div');
        weather.className = 'alpine-weather-layer';
        weather.setAttribute('aria-hidden', 'true');
        weather.innerHTML = `
            <span class="wind-streak wind-streak--1"></span>
            <span class="wind-streak wind-streak--2"></span>
            <span class="wind-streak wind-streak--3"></span>
            <span class="wind-streak wind-streak--4"></span>
            <span class="wind-streak wind-streak--5"></span>
            <span class="wind-streak wind-streak--6"></span>
            <span class="snow-mote snow-mote--1"></span>
            <span class="snow-mote snow-mote--2"></span>
            <span class="snow-mote snow-mote--3"></span>
            <span class="snow-mote snow-mote--4"></span>
            <span class="snow-mote snow-mote--5"></span>
            <span class="snow-mote snow-mote--6"></span>
            <span class="snow-mote snow-mote--7"></span>
            <span class="snow-mote snow-mote--8"></span>
            <span class="snow-mote snow-mote--9"></span>
            <span class="snow-mote snow-mote--10"></span>
            <span class="snow-mote snow-mote--11"></span>
            <span class="snow-mote snow-mote--12"></span>
        `;
        document.body.insertBefore(weather, document.body.firstChild);
    }

    const backdrop = document.createElement('div');
    backdrop.id = 'cryo-alpine-backdrop';
    backdrop.setAttribute('aria-hidden', 'true');
    backdrop.style.cssText = 'position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden;';
    backdrop.innerHTML = `
        <svg viewBox="0 0 120 120" class="cryo-moon" style="position:absolute;top:6%;right:8%;width:78px;height:78px;">
            <circle cx="60" cy="60" r="34" fill="#e0f2fe" opacity="0.92"/>
            <circle cx="74" cy="52" r="30" fill="#050d1a"/>
        </svg>
        <svg viewBox="0 0 1440 200" preserveAspectRatio="none" class="cryo-moon" style="position:absolute;top:0;left:0;width:100%;height:26vh;min-height:140px;">
            <g fill="#bae6fd">
                <circle cx="92" cy="42" r="1.4" opacity="0.55"/>
                <circle cx="215" cy="78" r="1.1" opacity="0.45"/>
                <circle cx="348" cy="28" r="1.6" opacity="0.6"/>
                <circle cx="490" cy="64" r="1.1" opacity="0.4"/>
                <circle cx="640" cy="36" r="1.5" opacity="0.55"/>
                <circle cx="790" cy="85" r="1.2" opacity="0.45"/>
                <circle cx="940" cy="44" r="1.4" opacity="0.5"/>
                <circle cx="1095" cy="24" r="1.3" opacity="0.55"/>
                <circle cx="1190" cy="74" r="1.1" opacity="0.4"/>
                <circle cx="1365" cy="50" r="1.5" opacity="0.5"/>
            </g>
        </svg>
        <svg viewBox="0 0 1440 320" preserveAspectRatio="none" style="position:absolute;bottom:0;left:0;width:100%;height:34vh;min-height:190px;opacity:0.52;">
            <path class="cryo-mtn-far" d="M0,260 L140,145 L260,210 L420,95 L590,205 L760,115 L930,215 L1110,105 L1280,195 L1440,130 L1440,320 L0,320 Z"/>
            <path class="cryo-mtn-snow" d="M420,95 L370,135 L402,130 L420,148 L442,130 L472,138 Z"/>
            <path class="cryo-mtn-snow" d="M760,115 L718,148 L746,144 L760,158 L778,144 L802,150 Z" style="opacity:0.82;"/>
            <path class="cryo-mtn-snow" d="M1110,105 L1065,142 L1094,138 L1110,152 L1130,138 L1158,144 Z"/>
            <path class="cryo-meadow-1" d="M0,265 Q240,210 480,255 T960,245 T1440,260 L1440,320 L0,320 Z"/>
            <path class="cryo-meadow-2" d="M0,285 Q360,245 720,280 T1440,275 L1440,320 L0,320 Z"/>
            <g transform="translate(1235,214) scale(0.55)" opacity="0.72">
                <rect class="cryo-torii" x="0" y="0" width="56" height="5" rx="2"/>
                <rect class="cryo-torii" x="6" y="10" width="44" height="4" rx="1"/>
                <rect class="cryo-torii" x="12" y="4" width="5" height="34"/>
                <rect class="cryo-torii" x="39" y="4" width="5" height="34"/>
            </g>
            <g class="cryo-pine" opacity="0.62">
                <polygon points="72,272 82,238 92,272"/>
                <polygon points="95,276 108,232 121,276"/>
                <polygon points="126,278 135,248 144,278"/>
                <polygon points="1310,270 1322,232 1334,270"/>
                <polygon points="1338,274 1348,244 1358,274"/>
            </g>
        </svg>
    `;
    document.body.insertBefore(backdrop, document.body.firstChild);

    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const canvas = document.createElement('canvas');
    canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none;';
    backdrop.appendChild(canvas);
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const resize = () => {
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener('resize', resize);

    const flakes = Array.from({ length: 24 }, (_, i) => ({
        x: Math.random() * canvas.width,
        y: Math.random() * canvas.height,
        size: 10 + Math.random() * 8,
        vy: 0.28 + Math.random() * 0.45,
        vx: (Math.random() - 0.5) * 0.25,
        a: 0.35 + Math.random() * 0.35,
        glyph: (i % 3 === 0) ? '❅' : '❄️'
    }));

    function tick() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        const flakeColor = isAdminMoonlight() ? '#bae6fd' : '#7dd3fc';
        for (const f of flakes) {
            f.y += f.vy;
            f.x += f.vx + Math.sin(f.y * 0.015) * 0.15;
            if (f.y > canvas.height + 16) { f.y = -16; f.x = Math.random() * canvas.width; }
            if (f.x > canvas.width + 16) f.x = -16;
            if (f.x < -16) f.x = canvas.width + 16;
            ctx.globalAlpha = f.a;
            ctx.font = `${f.size}px sans-serif`;
            ctx.fillStyle = flakeColor;
            ctx.fillText(f.glyph, f.x, f.y);
        }
        ctx.globalAlpha = 1;
        requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAdminAlpineBackdrop);
} else {
    initAdminAlpineBackdrop();
}

function esc(s) {
    return String(s ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    if (res.status === 401) {
        window.location.href = '/login';
        throw new Error('Unauthorized');
    }
    return res;
}

async function adminLogout() {
    await fetch('/api/admin/logout', { method: 'POST' });
    window.location.replace('/login');
}

if (typeof window !== 'undefined') {
    window.addEventListener('pageshow', (evt) => {
        if (evt.persisted && window.location.pathname !== '/login') {
            fetch('/api/admin/me').then(r => {
                if (!r.ok) window.location.replace('/login');
            }).catch(() => {});
        }
    });
}

function renderAdminShell(activeKey) {
    initAdminAlpineBackdrop();
    const navItems = [
        { key: 'overview', href: '/', icon: '⚡', label: 'Overview & Daemon' },
        { key: 'vms', href: '/vms', icon: '🖥️', label: 'Global MicroVMs' },
        { key: 'rootfs', href: '/rootfs', icon: '💿', label: 'RootFS Studio' },
        { key: 'database', href: '/database', icon: '🗄️', label: 'Users & SQLite' },
    ];

    const navHtml = navItems.map(item => {
        const active = item.key === activeKey;
        const cls = active
            ? 'bg-[#0b4f7c] text-white shadow-sm'
            : 'text-[#1e3a52] hover:bg-sky-100/80';
        return `<a href="${item.href}" class="flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl text-sm font-semibold transition-colors ${cls}"><span>${item.icon}</span><span>${item.label}</span></a>`;
    }).join('');

    const sidebar = document.getElementById('admin-sidebar');
    if (sidebar) {
        sidebar.classList.add('relative', 'z-10');
        if (sidebar.nextElementSibling) sidebar.nextElementSibling.classList.add('relative', 'z-10');
        sidebar.innerHTML = `
            <div class="p-5 border-b border-sky-200/80">
                <div class="flex items-center gap-2.5">
                    <span class="w-9 h-9 rounded-xl bg-[#0b4f7c] text-white flex items-center justify-center font-bold shadow-sm">⚡</span>
                    <div>
                        <div class="text-base font-bold text-[#0c2238] leading-none">CryoSpawn</div>
                        <div class="text-[11px] font-medium text-[#486581] mt-1">God-Mode Controller</div>
                    </div>
                </div>
                <div id="host-priv-badge" class="mt-3 text-[11px] font-semibold text-[#0b4f7c] bg-sky-50 border border-sky-200 rounded-lg px-2.5 py-1.5">Checking privileges...</div>
            </div>
            <nav class="flex-1 p-3 space-y-1">${navHtml}</nav>
            <div class="p-3 border-t border-sky-200/80 space-y-2">
                <button type="button" data-admin-theme-btn onclick="toggleAdminTheme()" class="w-full px-3.5 py-2 rounded-xl text-xs font-semibold text-[#0b4f7c] bg-sky-50 hover:bg-sky-100 border border-sky-200 transition-colors"></button>
                <button onclick="adminLogout()" class="w-full px-3.5 py-2 rounded-xl text-xs font-semibold text-rose-700 bg-rose-50 hover:bg-rose-100 border border-rose-200 transition-colors">Logout</button>
            </div>
        `;
    }

    const mobileHeader = document.querySelector('header.md\\:hidden');
    if (mobileHeader && !mobileHeader.querySelector('[data-admin-theme-btn]')) {
        const themeBtn = document.createElement('button');
        themeBtn.type = 'button';
        themeBtn.setAttribute('data-admin-theme-btn', '');
        themeBtn.onclick = toggleAdminTheme;
        themeBtn.className = 'text-xs font-semibold px-2.5 py-1 rounded-lg bg-sky-50 text-[#0b4f7c] border border-sky-200 ml-auto mr-2';
        const logoutBtn = mobileHeader.querySelector('button');
        if (logoutBtn) mobileHeader.insertBefore(themeBtn, logoutBtn);
    }

    updateAdminThemeToggleUI();

    const mobileNav = document.getElementById('admin-mobile-nav');
    if (mobileNav) {
        mobileNav.innerHTML = navItems.map(item => {
            const active = item.key === activeKey;
            const cls = active ? 'bg-[#0b4f7c] text-white' : 'bg-white text-[#1e3a52] border border-sky-200';
            return `<a href="${item.href}" class="px-2.5 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap ${cls}">${item.icon} ${item.label}</a>`;
        }).join('');
    }

    api('/api/admin/me').then(r => r.json()).then(me => {
        const el = document.getElementById('host-priv-badge');
        if (el) {
            el.textContent = `${me.username} • ${me.is_root ? 'ROOT (UID 0)' : 'NON-ROOT'}`;
        }
    }).catch(() => {});
}

let adminTermTabs = [];
let activeAdminTabId = null;
let adminResizeBound = false;

function ensureAdminTabBar(host) {
    let bar = document.getElementById('admin-term-tabs');
    if (!bar && host && host.parentNode) {
        bar = document.createElement('div');
        bar.id = 'admin-term-tabs';
        bar.className = 'flex items-center gap-1.5 px-3 py-1.5 bg-[#09121e] border-b border-sky-900/60 overflow-x-auto shrink-0';
        host.parentNode.insertBefore(bar, host);
        host.innerHTML = '';
    }
    return bar;
}

function setAdminTermStatus(label, tone) {
    const st = document.getElementById('term-status');
    if (!st) return;
    const classes = {
        connecting: 'bg-amber-950/70 text-amber-300 border-amber-700/60',
        connected: 'bg-emerald-950/70 text-emerald-300 border-emerald-700/60',
        disconnected: 'bg-rose-950/70 text-rose-300 border-rose-700/60'
    };
    st.textContent = label;
    st.className = `text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${classes[tone] || classes.disconnected}`;
}

function renderAdminTabBar() {
    const bar = document.getElementById('admin-term-tabs');
    if (!bar) return;
    const tabsHtml = adminTermTabs.map(t => {
        const isActive = t.id === activeAdminTabId;
        const cls = isActive
            ? 'bg-sky-900/70 text-white border-sky-500/70'
            : 'bg-slate-900/60 text-slate-300 border-slate-700/60 hover:bg-slate-800/80';
        return `<div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs font-medium shrink-0 cursor-pointer ${cls}" onclick="selectAdminTab('${t.id}')">
            <span class="font-mono text-sky-400">&gt;_</span>
            <span>${esc(t.title)} <span class="text-slate-400">· ${esc(t.session)}</span></span>
            <button type="button" onclick="event.stopPropagation(); closeAdminTab('${t.id}')" class="ml-1 text-slate-400 hover:text-rose-300 leading-none">&times;</button>
        </div>`;
    }).join('');
    const cur = adminTermTabs.find(t => t.id === activeAdminTabId);
    const newBtn = (cur && cur.wsPath.startsWith('/ws/admin/console/'))
        ? `<button type="button" onclick="newAdminConsoleTab()" class="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-dashed border-sky-700/70 text-sky-300 hover:bg-sky-900/40 text-xs font-semibold shrink-0">+ New Tab</button>`
        : '';
    bar.innerHTML = tabsHtml + newBtn;
}

function selectAdminTab(tabId) {
    const tab = adminTermTabs.find(t => t.id === tabId);
    if (!tab) return;
    activeAdminTabId = tabId;
    for (const t of adminTermTabs) {
        if (t.el) t.el.classList.toggle('hidden', t.id !== tabId);
    }
    const titleEl = document.getElementById('term-title');
    if (titleEl) titleEl.textContent = `${tab.title} [${tab.session}]`;
    setAdminTermStatus(tab.statusLabel || 'Disconnected', tab.statusTone || 'disconnected');
    renderAdminTabBar();
    if (!tab.ws || (tab.ws.readyState !== WebSocket.OPEN && tab.ws.readyState !== WebSocket.CONNECTING)) {
        connectAdminTab(tab);
    }
    if (tab.fit) setTimeout(() => tab.fit.fit(), 20);
    if (tab.term) tab.term.focus();
}

function connectAdminTab(tab) {
    if (!tab || !tab.term) return;
    if (tab.ws) {
        try { tab.ws.close(); } catch (_) {}
        tab.ws = null;
    }
    const sep = tab.wsPath.includes('?') ? '&' : '?';
    const fullPath = tab.wsPath.startsWith('/ws/admin/console/')
        ? `${tab.wsPath}${sep}session=${encodeURIComponent(tab.session)}`
        : tab.wsPath;

    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${location.host}${fullPath}`);
    tab.ws = ws;
    tab.statusLabel = 'Connecting...';
    tab.statusTone = 'connecting';
    if (tab.id === activeAdminTabId) setAdminTermStatus(tab.statusLabel, tab.statusTone);

    ws.onopen = () => {
        tab.statusLabel = 'Connected';
        tab.statusTone = 'connected';
        if (tab.id === activeAdminTabId) setAdminTermStatus(tab.statusLabel, tab.statusTone);
        if (tab.term.buffer.active.cursorX > 0) tab.term.writeln('');
        if (tab.fit) tab.fit.fit();
        ws.send(JSON.stringify({ type: 'resize', cols: tab.term.cols, rows: tab.term.rows }));
        if (tab.id === activeAdminTabId) tab.term.focus();
    };
    ws.onmessage = (e) => tab.term.write(e.data);
    ws.onclose = () => {
        if (tab.ws === ws) {
            tab.ws = null;
            tab.statusLabel = 'Disconnected';
            tab.statusTone = 'disconnected';
            if (tab.id === activeAdminTabId) setAdminTermStatus(tab.statusLabel, tab.statusTone);
            tab.term.writeln('\r\n\x1b[33m[!] Session detached.\x1b[0m');
        }
    };
    ws.onerror = () => {
        tab.statusLabel = 'Error';
        tab.statusTone = 'disconnected';
        if (tab.id === activeAdminTabId) setAdminTermStatus(tab.statusLabel, tab.statusTone);
    };
}

function openAdminTerm(wsPath, title, session = 'main') {
    const modal = document.getElementById('admin-term-modal');
    const host = document.getElementById('admin-xterm');
    if (!modal || !host) return;
    ensureAdminTabBar(host);
    modal.classList.remove('hidden');

    if (!adminResizeBound) {
        adminResizeBound = true;
        window.addEventListener('resize', () => {
            const cur = adminTermTabs.find(t => t.id === activeAdminTabId);
            if (cur && cur.fit && !modal.classList.contains('hidden')) cur.fit.fit();
        });
    }

    const tabId = `${wsPath}::${session}`;
    let tab = adminTermTabs.find(t => t.id === tabId);
    if (tab) {
        selectAdminTab(tab.id);
        return;
    }

    const tabEl = document.createElement('div');
    tabEl.className = 'w-full h-full';
    host.appendChild(tabEl);

    const term = new Terminal({
        cursorBlink: true,
        fontSize: 13,
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
        theme: { background: '#0c1624', foreground: '#e2e8f0', cursor: '#38bdf8' }
    });
    const fit = new FitAddon.FitAddon();
    term.loadAddon(fit);
    term.open(tabEl);

    tab = { id: tabId, wsPath, title, session, term, fit, ws: null, el: tabEl, statusLabel: 'Connecting...', statusTone: 'connecting' };
    term.onData(d => {
        if (tab.ws && tab.ws.readyState === WebSocket.OPEN) tab.ws.send(JSON.stringify({ type: 'input', data: d }));
    });
    term.onResize(({ cols, rows }) => {
        if (tab.ws && tab.ws.readyState === WebSocket.OPEN) tab.ws.send(JSON.stringify({ type: 'resize', cols, rows }));
    });

    adminTermTabs.push(tab);
    selectAdminTab(tab.id);
    connectAdminTab(tab);
}

function newAdminConsoleTab() {
    const cur = adminTermTabs.find(t => t.id === activeAdminTabId);
    if (!cur) return;
    let idx = 2;
    while (adminTermTabs.some(t => t.wsPath === cur.wsPath && t.session === `tab-${idx}`)) idx++;
    openAdminTerm(cur.wsPath, cur.title, `tab-${idx}`);
}

function closeAdminTab(tabId) {
    const idx = adminTermTabs.findIndex(t => t.id === tabId);
    if (idx < 0) return;
    const [tab] = adminTermTabs.splice(idx, 1);
    if (tab.ws) { try { tab.ws.close(); } catch (_) {} }
    if (tab.term) { try { tab.term.dispose(); } catch (_) {} }
    if (tab.el && tab.el.parentNode) tab.el.parentNode.removeChild(tab.el);
    if (adminTermTabs.length === 0) {
        activeAdminTabId = null;
        renderAdminTabBar();
        closeAdminTerm();
        return;
    }
    selectAdminTab(adminTermTabs[Math.max(0, idx - 1)].id);
}

function closeAdminTerm() {
    const modal = document.getElementById('admin-term-modal');
    if (modal) modal.classList.add('hidden');
    for (const t of adminTermTabs) {
        if (t.ws) { try { t.ws.close(); } catch (_) {} t.ws = null; }
    }
}

function showAdminToast(message, type = 'info', durationMs = 4000) {
    let container = document.getElementById('cryo-toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'cryo-toast-container';
        document.body.appendChild(container);
    }
    const toast = document.createElement('div');
    const cls = type === 'success' ? 'cryo-toast-success' : (type === 'error' ? 'cryo-toast-error' : '');
    toast.className = `cryo-toast ${cls}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transition = 'opacity 0.2s ease';
        setTimeout(() => toast.remove(), 220);
    }, durationMs);
}

(function initAdminDropdownManager() {
    function positionMenu(det) {
        const summary = det.querySelector('summary');
        const menu = det.querySelector('.cryo-menu');
        if (!summary || !menu) return;
        const rect = summary.getBoundingClientRect();

        // Reset to (0, 0) in whatever containing block (e.g. backdrop-filter ancestor) owns `fixed`
        menu.style.position = 'fixed';
        menu.style.top = '0px';
        menu.style.left = '0px';
        menu.style.right = 'auto';
        menu.style.bottom = 'auto';

        const cbOrigin = menu.getBoundingClientRect();
        const menuW = menu.offsetWidth || 192;
        const menuH = menu.offsetHeight || 160;

        const targetLeft = Math.max(8, Math.min(rect.right - menuW, window.innerWidth - menuW - 8));
        const spaceBelow = window.innerHeight - rect.bottom;
        const targetTop = (spaceBelow < menuH + 12 && rect.top > menuH + 12)
            ? (rect.top - menuH - 6)
            : (rect.bottom + 6);

        menu.style.left = `${Math.round(targetLeft - cbOrigin.left)}px`;
        menu.style.top = `${Math.round(targetTop - cbOrigin.top)}px`;
    }

    document.addEventListener('toggle', (e) => {
        const det = e.target;
        if (!det || !det.classList || !det.classList.contains('cryo-dropdown')) return;
        if (det.open) {
            document.querySelectorAll('details.cryo-dropdown[open]').forEach(other => {
                if (other !== det) other.removeAttribute('open');
            });
            positionMenu(det);
        }
    }, true);

    window.addEventListener('scroll', () => {
        document.querySelectorAll('details.cryo-dropdown[open]').forEach(positionMenu);
    }, true);
    window.addEventListener('resize', () => {
        document.querySelectorAll('details.cryo-dropdown[open]').forEach(positionMenu);
    });

    document.addEventListener('pointerdown', (e) => {
        document.querySelectorAll('details.cryo-dropdown[open]').forEach(det => {
            if (!det.contains(e.target)) det.removeAttribute('open');
        });
    });

    document.addEventListener('click', (e) => {
        const item = e.target && e.target.closest ? e.target.closest('.cryo-menu-item') : null;
        if (item) {
            const det = item.closest('details.cryo-dropdown');
            if (det) det.removeAttribute('open');
        }
    });
})();
