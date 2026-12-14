// Runs in <head>: apply the saved theme before first paint.
try {
  if (localStorage.getItem("cryospawn_theme") === "moonlight") {
    document.documentElement.classList.add("moonlight");
    document.documentElement.dataset.bsTheme = "dark";
  }
} catch (_) {}
// Start every load at the top instead of restoring the last scroll position.
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
