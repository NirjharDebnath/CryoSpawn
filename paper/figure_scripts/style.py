"""Shared style and drawing helpers for the paper figures.

Every diagram is drawn on an axes whose data units are inches, so the
positions in the figure scripts read directly as physical sizes on the page.
"""

import json
import logging
from functools import lru_cache
from pathlib import Path

import fontawesomefree
import matplotlib

matplotlib.use("Agg")
# The font list falls back silently when Arial or Helvetica is missing.
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)

import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from matplotlib.textpath import TextPath

# Output folder: paper/figures
FIG_DIR = Path(__file__).resolve().parent.parent / "figures"

# IEEE two-column page sizes (inches)
COLUMN_WIDTH = 3.5
TEXT_WIDTH = 7.16

# Sans-serif font. Arial or Helvetica when installed, otherwise the
# matplotlib-bundled DejaVu Sans, so the scripts run on every machine.
matplotlib.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
        "mathtext.fontset": "dejavusans",
        "font.size": 8,
        "axes.labelsize": 8,
        "axes.titlesize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "pdf.fonttype": 42,  # embed TrueType fonts, as IEEE PDF checks ask
        "ps.fonttype": 42,
        "savefig.bbox": "standard",  # keep the exact page width, so figures line up
    }
)

# Neutral colors: text, plain arrows (requests and connections) and chart grids.
INK = "#111827"
MUTED = "#4b5563"
GRID = "#e5e7eb"
NEUTRAL = "#9ca3af"

# Semantic colors. Each color has exactly one meaning in every figure, for boxes,
# arrows, bands and chart marks alike. A plain request or connection uses INK.
# Parts of the system (what a box is):
OUTSIDE = "#db2777"  # outside world: people, browsers, the Internet, Cloudflare
HOST = "#475569"  # host system: firewall, virtual cables, Nginx, tunnel client
WEB = "#2563eb"  # web apps: user dashboard, admin panel, browser terminal
CORE = "#7c3aed"  # the VM manager and its parts: Ghost Proxy, packet watcher
DATA = "#ca8a04"  # data and storage: database, keys, disks
# States of a VM and of traffic (what is happening):
RUN = "#16a34a"  # running VM, allowed traffic, success, starting
FROZEN = "#0891b2"  # hibernated VM, hibernating ("cryo": cold)
WAKE = "#ea580c"  # waking a VM, the wake path ("thaw": warm)
FAIL = "#dc2626"  # blocked traffic, removed VM, failure (always dashed in boxes)

# Box styles: edge color, fill color, title color, dashed edge
KINDS = {
    "outside": (OUTSIDE, "#fdeaf3", "#9d174d", False),
    "host": (HOST, "#eef1f5", "#1f2937", False),
    "web": (WEB, "#e8f0ff", "#1e40af", False),
    "core": (CORE, "#f1eafe", "#5b21b6", False),
    "data": (DATA, "#fdf6d8", "#854d0e", False),
    "run": (RUN, "#e7f8ec", "#166534", False),
    "frozen": (FROZEN, "#e0f5fa", "#155e75", False),
    "wake": (WAKE, "#fff0e5", "#9a3412", False),
    "fail": (FAIL, "#fdecec", "#991b1b", True),
    "plain": (NEUTRAL, "white", INK, False),
}

LINE_HEIGHT = 1.28  # line spacing as a multiple of the font size

# Icons come from the Font Awesome Free icon font (package "fontawesomefree",
# icons under CC BY 4.0). Icons are looked up by their Font Awesome name.
_FA_DIR = Path(fontawesomefree.__file__).parent / "static" / "fontawesomefree"
_FA_SOLID = FontProperties(fname=_FA_DIR / "webfonts" / "fa-solid-900.ttf")


@lru_cache(maxsize=None)
def _icon_table():
    with open(_FA_DIR / "metadata" / "icon-families.json", encoding="utf-8") as f:
        return json.load(f)


def icon_char(name):
    """The character for a Font Awesome solid icon, by its name (e.g. "server")."""
    entry = _icon_table().get(name)
    if entry is None:
        raise KeyError(f"Font Awesome has no icon named {name!r}")
    styles = entry["familyStylesByLicense"]["free"]
    if not any(st["style"] == "solid" for st in styles):
        raise KeyError(f"Font Awesome icon {name!r} has no free solid style")
    return chr(int(entry["unicode"], 16))


def icon(ax, x, y, name, size=8, color=INK, ha="center", zorder=4):
    """Draw one Font Awesome icon centred vertically on (x, y)."""
    ax.text(x, y, icon_char(name), fontproperties=_FA_SOLID, fontsize=size, color=color,
            ha=ha, va="center", zorder=zorder)


def _text_width(text, size, bold):
    """Width in inches of one line of text in the figure font."""
    prop = FontProperties(family=matplotlib.rcParams["font.sans-serif"],
                          weight="bold" if bold else "normal")
    return TextPath((0, 0), text, size=size, prop=prop).get_extents().width / 72


class Box:
    """A drawn box. Gives anchor points on its edges for arrows."""

    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    @property
    def left(self):
        return (self.x - self.w / 2, self.y)

    @property
    def right(self):
        return (self.x + self.w / 2, self.y)

    @property
    def top(self):
        return (self.x, self.y + self.h / 2)

    @property
    def bottom(self):
        return (self.x, self.y - self.h / 2)

    def at(self, side, offset):
        """A point on one side, moved along that side by offset inches."""
        if side == "top":
            return (self.x + offset, self.y + self.h / 2)
        if side == "bottom":
            return (self.x + offset, self.y - self.h / 2)
        if side == "left":
            return (self.x - self.w / 2, self.y + offset)
        return (self.x + self.w / 2, self.y + offset)


def canvas(width, height):
    """Make a figure whose axes use inches as data units."""
    fig = plt.figure(figsize=(width, height))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")
    fig._is_diagram = True
    return fig, ax


def box(ax, x, y, w, h, title, sub=None, kind="core", size=7.5, sub_size=None, title_bold=True,
        icon_name=None):
    """Draw a rounded box centred on (x, y) with a title and optional smaller lines below it.

    icon_name puts a Font Awesome icon just left of the title; the icon and the
    title are centred together.
    """
    edge, fill, title_color, dashed = KINDS[kind]
    ax.add_patch(
        FancyBboxPatch(
            (x - w / 2, y - h / 2),
            w,
            h,
            boxstyle="round,pad=0,rounding_size=0.06",
            linewidth=1.1,
            edgecolor=edge,
            facecolor=fill,
            linestyle=(0, (3, 2)) if dashed else "-",
            zorder=2,
        )
    )
    sub_size = sub_size or size - 1
    t_lines = title.count("\n") + 1 if title else 0
    s_lines = sub.count("\n") + 1 if sub else 0
    t_h = t_lines * size * LINE_HEIGHT / 72
    s_h = s_lines * sub_size * LINE_HEIGHT / 72
    gap = 0.03 if (title and sub) else 0
    top = y + (t_h + s_h + gap) / 2
    title_x = x
    if title and icon_name:
        icon_w = size * 1.15 / 72
        space = size * 0.45 / 72
        first_line = max(title.split("\n"), key=len)
        text_w = _text_width(first_line, size, title_bold)
        left = x - (icon_w + space + text_w) / 2
        icon(ax, left + icon_w / 2, top - t_h / 2, icon_name, size=size * 1.05,
             color=edge)
        title_x = left + icon_w + space + text_w / 2
    if title:
        ax.text(
            title_x, top - t_h / 2, title, ha="center", va="center_baseline", fontsize=size,
            fontweight="bold" if title_bold else "normal", color=title_color, zorder=3,
            linespacing=LINE_HEIGHT,
        )
    if sub:
        ax.text(
            x, top - t_h - gap - s_h / 2, sub, ha="center", va="center_baseline", fontsize=sub_size,
            color=MUTED, zorder=3, linespacing=LINE_HEIGHT,
        )
    return Box(x, y, w, h)


def arrow(ax, start, end, color=INK, dashed=False, both=False, lw=0.9, path=None):
    """Draw an arrow from start to end. path is an optional list of corner points."""
    points = [start] + (path or []) + [end]
    style = (0, (3, 2)) if dashed else "-"
    for a, b in zip(points[:-2], points[1:-1]):
        ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=lw, linestyle=style, zorder=1,
                solid_capstyle="butt")
    head = "<|-|>" if both else "-|>"
    ax.add_patch(
        FancyArrowPatch(
            points[-2], points[-1], arrowstyle=head, mutation_scale=7, color=color, lw=lw,
            linestyle=style, shrinkA=0, shrinkB=0, zorder=1,
        )
    )


def tint(color, amount):
    """Mix a color with white. amount=0 gives white, amount=1 gives the color."""
    from matplotlib.colors import to_rgb

    return tuple(1 - amount * (1 - c) for c in to_rgb(color))


def label(ax, x, y, text, size=6.5, color=MUTED, ha="center", va="center", bg=True,
          bg_color="white", **kw):
    """Small label text, with a background so it sits cleanly on lines."""
    bbox = dict(boxstyle="square,pad=0.08", facecolor=bg_color, edgecolor="none") if bg else None
    ax.text(x, y, text, fontsize=size, color=color, ha=ha, va=va, bbox=bbox, zorder=4,
            linespacing=LINE_HEIGHT, **kw)


def _crop_to_content(fig):
    """Shrink a diagram canvas so the drawing touches all four edges (no outer margin).

    The diagram axes use inches as data units, so the union of the drawn
    artists gives the new limits and the new page size directly.
    """
    ax = fig.axes[0]
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    boxes = []
    for artist in ax.get_children():
        if artist is ax.patch or not artist.get_visible() or artist in ax.spines.values():
            continue
        try:
            extent = artist.get_window_extent(renderer)
        except (TypeError, RuntimeError):
            continue
        if extent.width > 0 or extent.height > 0:
            boxes.append(extent)
        # Text background boxes reach past the text itself.
        patch = getattr(artist, "get_bbox_patch", lambda: None)()
        if patch is not None:
            boxes.append(patch.get_window_extent(renderer))
    x0 = min(b.x0 for b in boxes)
    x1 = max(b.x1 for b in boxes)
    y0 = min(b.y0 for b in boxes)
    y1 = max(b.y1 for b in boxes)
    # Half of the thickest outline, so edge strokes are not clipped.
    stroke = 1.0 * fig.dpi / 72
    x0, y0, x1, y1 = x0 - stroke, y0 - stroke, x1 + stroke, y1 + stroke
    inv = ax.transData.inverted()
    (dx0, dy0), (dx1, dy1) = inv.transform([(x0, y0), (x1, y1)])
    ax.set_xlim(dx0, dx1)
    ax.set_ylim(dy0, dy1)
    fig.set_size_inches(dx1 - dx0, dy1 - dy0)


def save(fig, name, width=None):
    """Write the figure to paper/figures/<name>.pdf with no outer margin and close it.

    width is the intended page width (COLUMN_WIDTH or TEXT_WIDTH). The script
    prints the final size and warns if the drawing does not fill that width.
    """
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = FIG_DIR / f"{name}.pdf"
    if getattr(fig, "_is_diagram", False):
        _crop_to_content(fig)
        fig.savefig(out)
    else:
        fig.savefig(out, bbox_inches="tight", pad_inches=0)
    w, h = fig.get_size_inches()
    note = ""
    if width and abs(w - width) > 0.04:
        note = f"  WARNING: drawing is {w:.2f} in wide, target is {width:.2f} in"
    plt.close(fig)
    print(f"wrote {out.relative_to(FIG_DIR.parent)} ({w:.2f} x {h:.2f} in){note}")
