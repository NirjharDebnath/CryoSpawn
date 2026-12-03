// Shared layout, API helper, and xterm.js modal for CryoSpawn God-Mode Admin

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
    window.location.href = '/login';
}

function renderAdminShell(activeKey) {
    if (!document.getElementById('cryo-admin-css')) {
        const link = document.createElement('link');
        link.id = 'cryo-admin-css';
        link.rel = 'stylesheet';
        link.href = '/admin.css';
        document.head.appendChild(link);
    }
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
            <div class="p-3 border-t border-sky-200/80">
                <button onclick="adminLogout()" class="w-full px-3.5 py-2 rounded-xl text-xs font-semibold text-rose-700 bg-rose-50 hover:bg-rose-100 border border-rose-200 transition-colors">Logout</button>
            </div>
        `;
    }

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
        if (!tab.ws || tab.ws.readyState !== WebSocket.OPEN) connectAdminTab(tab);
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

(function initAdminAlpineAtmosphere() {
    if (typeof document === 'undefined' || !document.head || !document.body) return;
    if (!document.querySelector('link[rel="icon"]')) {
        const link = document.createElement('link');
        link.rel = 'icon';
        link.type = 'image/svg+xml';
        link.href = '/favicon.svg';
        document.head.appendChild(link);
    }
    if (document.getElementById('cryo-alpine-backdrop')) return;
    const backdrop = document.createElement('div');
    backdrop.id = 'cryo-alpine-backdrop';
    backdrop.setAttribute('aria-hidden', 'true');
    backdrop.style.cssText = 'position:fixed;inset:0;z-index:-1;pointer-events:none;overflow:hidden;background:linear-gradient(180deg,#f3f8fc 0%,#e9f3fa 55%,#edf6f1 100%);';
    backdrop.innerHTML = `
        <svg viewBox="0 0 1440 320" preserveAspectRatio="none" style="position:absolute;bottom:0;left:0;width:100%;height:30vh;min-height:170px;opacity:0.35;">
            <path d="M0,260 L140,145 L260,210 L420,95 L590,205 L760,115 L930,215 L1110,105 L1280,195 L1440,130 L1440,320 L0,320 Z" fill="#cbdbe9"/>
            <path d="M420,95 L370,135 L402,130 L420,148 L442,130 L472,138 Z" fill="#ffffff" opacity="0.85"/>
            <path d="M760,115 L718,148 L746,144 L760,158 L778,144 L802,150 Z" fill="#ffffff" opacity="0.82"/>
            <path d="M1110,105 L1065,142 L1094,138 L1110,152 L1130,138 L1158,144 Z" fill="#ffffff" opacity="0.85"/>
            <path d="M0,265 Q240,210 480,255 T960,245 T1440,260 L1440,320 L0,320 Z" fill="#cfe5d7"/>
            <g transform="translate(1235,214) scale(0.55)" opacity="0.6">
                <rect x="0" y="0" width="56" height="5" rx="2" fill="#c94a4a"/>
                <rect x="6" y="10" width="44" height="4" rx="1" fill="#c94a4a"/>
                <rect x="12" y="4" width="5" height="34" fill="#b83b3b"/>
                <rect x="39" y="4" width="5" height="34" fill="#b83b3b"/>
            </g>
        </svg>
    `;
    document.body.insertBefore(backdrop, document.body.firstChild);
})();
