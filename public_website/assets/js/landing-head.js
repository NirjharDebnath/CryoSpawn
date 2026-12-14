// Runs in <head>: Tailwind CDN font config and the saved theme, before first paint.
tailwind.config = {
    theme: {
        extend: {
            fontFamily: {
                display: ['"Instrument Serif"', 'Georgia', 'serif'],
                sans: ['"Bricolage Grotesque"', 'system-ui', '-apple-system', '"Segoe UI"', 'sans-serif'],
                mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace']
            }
        }
    }
};
document.documentElement.classList.add('js');
try { if (localStorage.getItem('cryospawn_theme') === 'moonlight') document.documentElement.classList.add('moonlight'); } catch (_) {}
// Start every load at the top instead of restoring the last scroll position.
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
