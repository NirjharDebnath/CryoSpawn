"""Figure (two columns): sequence of messages to create, hibernate and wake a MicroVM."""

from matplotlib.patches import FancyBboxPatch

from style import (GREEN, INDIGO, INK, MUTED, ORANGE, TEXT_WIDTH, arrow, box, canvas, label, save,
                   tint)

LANE_W, HEAD_H = 1.4, 0.44
# Four evenly spaced lanes; the space right of the last lane holds the timing note.
_FIRST, _LAST = LANE_W / 2, TEXT_WIDTH - 0.72 - LANE_W / 2
_STEP = (_LAST - _FIRST) / 3
LANES = {k: _FIRST + i * _STEP for i, k in enumerate(("client", "dash", "core", "vm"))}
BAND_ALPHA = 0.08


def main():
    W, H = TEXT_WIDTH, 3.95
    fig, ax = canvas(W, H)
    top = H - 0.27

    heads = [
        ("client", "User or client", "browser, Nginx, SSH", "outside", "users"),
        ("dash", "User dashboard", "Python web app", "web", "window-maximize"),
        ("core", "VM manager", "with Ghost Proxies", "core", "server"),
        ("vm", "MicroVM", "Firecracker process", "vm", "microchip"),
    ]
    for key, name, sub, kind, icon_name in heads:
        box(ax, LANES[key], top, LANE_W, HEAD_H, name, sub, kind=kind, size=7, sub_size=6,
            icon_name=icon_name)
        ax.plot([LANES[key]] * 2, [top - HEAD_H / 2, 0.08], color="#9ca3af", lw=0.7,
                linestyle=(0, (2, 2)), zorder=0)

    def band(y0, y1, title, color):
        ax.add_patch(FancyBboxPatch((0, y1), W, y0 - y1,
                                    boxstyle="round,pad=0,rounding_size=0.05",
                                    facecolor=tint(color, BAND_ALPHA), edgecolor="none",
                                    zorder=-1))
        ax.text(0.08, y0 - 0.08, title, fontsize=7, fontweight="bold", color=color, va="top",
                ha="left", zorder=4,
                bbox=dict(boxstyle="square,pad=0.08", facecolor=tint(color, BAND_ALPHA),
                          edgecolor="none"))

    def msg(a, b, y, text, phase, color=INK, dashed=False, both=False):
        xa, xb = LANES[a], LANES[b]
        arrow(ax, (xa, y), (xb, y), color=color, dashed=dashed, both=both)
        label(ax, (xa + xb) / 2, y + 0.1, text, size=6.3, color=INK,
              bg_color=tint(phase, BAND_ALPHA))

    # 1. Create
    band(3.38, 2.28, "1. Create", GREEN)
    msg("client", "dash", 3.08, "create a VM", GREEN)
    msg("dash", "core", 2.8, "check the user's limits, send with secret key", GREEN)
    msg("core", "vm", 2.48, "start process, send boot settings", GREEN, color=GREEN)

    # 2. Hibernate
    band(2.22, 1.22, "2. Hibernate", ORANGE)
    msg("dash", "core", 1.95, "hibernate request (or the idle timer)", ORANGE)
    msg("core", "vm", 1.68, "pause, save memory to disk", ORANGE, color=ORANGE)
    msg("core", "vm", 1.40, "stop process: memory freed", ORANGE, color=ORANGE, dashed=True)

    # 3. Wake on traffic
    band(1.16, 0.08, "3. Wake on traffic", INDIGO)
    msg("client", "core", 0.9, "connect to the VM's local socket (VM is hibernated)", INDIGO)
    msg("core", "vm", 0.63, "new process, load snapshot, resume", INDIGO, color=ORANGE)
    msg("core", "vm", 0.36, "try to connect every 40 ms", INDIGO, color=MUTED, dashed=True)
    arrow(ax, (LANES["client"], 0.2), (LANES["vm"], 0.2), color=GREEN, both=True)
    label(ax, (LANES["client"] + LANES["core"]) / 2, 0.2, "data relayed in both directions",
          size=6.3, color=GREEN, bg_color=tint(INDIGO, BAND_ALPHA))

    # Measured wake time, as a bracket on the right edge
    x = LANES["vm"] + LANE_W / 2 + 0.06
    ax.plot([x - 0.05, x, x, x - 0.05], [0.9, 0.9, 0.2, 0.2], color=INDIGO, lw=0.9)
    label(ax, x + 0.05, 0.55, "626.91 ms\nto SSH\nready", size=6.3, color=INDIGO, ha="left",
          fontweight="bold", bg=False)

    save(fig, "fig_sequence", W)


if __name__ == "__main__":
    main()
