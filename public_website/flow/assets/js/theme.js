// Flow map: theme toggle, and alpine snowfall that drifts away from the pointer.
(() => {
  const root = document.documentElement;
  const button = document.getElementById("flow-theme-toggle");
  const icon = button.querySelector("i");
  const label = button.querySelector("span");
  const syncThemeControl = () => {
    const moonlight = root.classList.contains("moonlight");
    root.dataset.bsTheme = moonlight ? "dark" : "light";
    icon.className = `bi ${moonlight ? "bi-sun" : "bi-moon-stars"}`;
    label.textContent = moonlight ? "Daylight" : "Moonlight";
    button.setAttribute("aria-label", `Switch to ${moonlight ? "daylight" : "moonlight"} theme`);
  };
  button.addEventListener("click", () => {
    const moonlight = !root.classList.contains("moonlight");
    root.classList.toggle("moonlight", moonlight);
    try { localStorage.setItem("cryospawn_theme", moonlight ? "moonlight" : "daylight"); } catch (_) {}
    syncThemeControl();
  });
  syncThemeControl();

  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const pointer = { x: -9999, y: -9999, active: false };
  if (window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
    window.addEventListener("pointermove", (e) => { pointer.x = e.clientX; pointer.y = e.clientY; pointer.active = true; }, { passive: true });
    document.addEventListener("pointerleave", () => { pointer.active = false; });
  }

  const backdrop = document.querySelector(".alpine-backdrop");
  if (!backdrop) return;
  const canvas = document.createElement("canvas");
  canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;pointer-events:none;";
  backdrop.appendChild(canvas);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const resize = () => {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
  };
  resize();
  window.addEventListener("resize", resize);
  const flakes = Array.from({ length: 24 }, (_, i) => ({
    x: Math.random() * canvas.width,
    y: Math.random() * canvas.height,
    size: 10 + Math.random() * 8,
    vy: 0.28 + Math.random() * 0.45,
    vx: (Math.random() - 0.5) * 0.25,
    px: 0,
    py: 0,
    a: 0.35 + Math.random() * 0.35,
    glyph: (i % 3 === 0) ? "\u2745" : "\u2744\uFE0E"
  }));
  function tick() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const flakeColor = root.classList.contains("moonlight") ? "#bae6fd" : "#7dd3fc";
    for (const f of flakes) {
      if (pointer.active) {
        const dx = f.x - pointer.x, dy = f.y - pointer.y;
        const dist = Math.hypot(dx, dy);
        if (dist < 130 && dist > 0.1) {
          const force = (1 - dist / 130) * 0.9;
          f.px += (dx / dist) * force - (dy / dist) * force * 0.35;
          f.py += (dy / dist) * force + (dx / dist) * force * 0.35;
        }
      }
      f.px *= 0.92;
      f.py *= 0.92;
      f.y += f.vy + f.py;
      f.x += f.vx + f.px + Math.sin(f.y * 0.015) * 0.15;
      if (f.y < -24) f.y = canvas.height + 12;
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
})();
