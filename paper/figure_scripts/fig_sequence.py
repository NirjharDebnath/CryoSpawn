"""Figure (two columns): sequence of messages to create, hibernate and wake a MicroVM."""

from matplotlib.patches import FancyBboxPatch

from style import (FROZEN, INK, MUTED, RUN, TEXT_WIDTH, WAKE, arrow, box, canvas, label, save,
                   tint)

LANE_W, HEAD_H = 1.4, 0.38
# Four evenly spaced lanes; the space right of the last lane holds the timing note.
_FIRST, _LAST = LANE_W / 2, TEXT_WIDTH - 0.72 - LANE_W / 2
_STEP = (_LAST - _FIRST) / 3
LANES = {k: _FIRST + i * _STEP for i, k in enumerate(("client", "dash", "core", "vm"))}
BAND_ALPHA = 0.08


def main():
    W, H = TEXT_WIDTH, 3.1
    fig, ax = canvas(W, H)
    top = H - HEAD_H / 2
    STEP = 0.22  # space between two messages
    PAD = 0.24  # space from the band top to its first message (holds the band title)
    GAP = 0.04  # space between two bands

    # Bands from the top: (title, color, number of message rows)
    b1_top = top - HEAD_H / 2 - 0.06
    b1_bot = b1_top - PAD - 2 * STEP - 0.12
    b2_top = b1_bot - GAP
    b2_bot = b2_top - PAD - 2 * STEP - 0.12
    b3_top = b2_bot - GAP
    b3_bot = b3_top - PAD - 3 * STEP - 0.12

    heads = [
        ("client", "User or client", "browser, Nginx, SSH", "outside", "users"),
        ("dash", "User dashboard", "Python web app", "web", "window-maximize"),
        ("core", "VM manager", "with Ghost Proxies", "core", "server"),
        ("vm", "MicroVM", "Firecracker process", "run", "microchip"),
    ]
    for key, name, sub, kind, icon_name in heads:
        box(ax, LANES[key], top, LANE_W, HEAD_H, name, sub, kind=kind, size=7, sub_size=6,
            icon_name=icon_name)
        ax.plot([LANES[key]] * 2, [top - HEAD_H / 2, b3_bot], color="#9ca3af", lw=0.7,
                linestyle=(0, (2, 2)), zorder=0)

    def band(y0, y1, title, color):
        ax.add_patch(FancyBboxPatch((0, y1), W, y0 - y1,
                                    boxstyle="round,pad=0,rounding_size=0.05",
                                    facecolor=tint(color, BAND_ALPHA), edgecolor="none",
                                    zorder=-1))
        ax.text(0.08, y0 - 0.06, title, fontsize=7, fontweight="bold", color=color, va="top",
                ha="left", zorder=4,
                bbox=dict(boxstyle="square,pad=0.08", facecolor=tint(color, BAND_ALPHA),
                          edgecolor="none"))

    def msg(a, b, y, text, phase, color=INK, dashed=False, both=False):
        xa, xb = LANES[a], LANES[b]
        arrow(ax, (xa, y), (xb, y), color=color, dashed=dashed, both=both)
        label(ax, (xa + xb) / 2, y + 0.09, text, size=6.3, color=INK,
              bg_color=tint(phase, BAND_ALPHA))

    def rows(band_top, n):
        return [band_top - PAD - i * STEP for i in range(n)]

    # 1. Create
    band(b1_top, b1_bot, "1. Create", RUN)
    y = rows(b1_top, 3)
    msg("client", "dash", y[0], "create a VM", RUN)
    msg("dash", "core", y[1], "check the user's limits, send with secret key", RUN)
    msg("core", "vm", y[2], "start process, send boot settings", RUN, color=RUN)

    # 2. Hibernate
    band(b2_top, b2_bot, "2. Hibernate", FROZEN)
    y = rows(b2_top, 3)
    msg("dash", "core", y[0], "hibernate request (or the idle timer)", FROZEN)
    msg("core", "vm", y[1], "pause, save memory to disk", FROZEN, color=FROZEN)
    msg("core", "vm", y[2], "stop process: memory freed", FROZEN, color=FROZEN, dashed=True)

    # 3. Wake on traffic
    band(b3_top, b3_bot, "3. Wake on traffic", WAKE)
    y = rows(b3_top, 4)
    msg("client", "core", y[0], "connect to the VM's local socket (VM is hibernated)", WAKE)
    msg("core", "vm", y[1], "new process, load snapshot, resume", WAKE, color=WAKE)
    msg("core", "vm", y[2], "try to connect every 40 ms", WAKE, color=MUTED, dashed=True)
    arrow(ax, (LANES["client"], y[3]), (LANES["vm"], y[3]), color=RUN, both=True)
    label(ax, (LANES["client"] + LANES["core"]) / 2, y[3], "data relayed in both directions",
          size=6.3, color=RUN, bg_color=tint(WAKE, BAND_ALPHA))

    # Measured wake time, as a bracket on the right edge
    x = LANES["vm"] + LANE_W / 2 + 0.06
    ax.plot([x - 0.05, x, x, x - 0.05], [y[0], y[0], y[3], y[3]], color=WAKE, lw=0.9)
    label(ax, x + 0.05, (y[0] + y[3]) / 2, "626.91 ms\nto SSH\nready", size=6.3, color=WAKE,
          ha="left", fontweight="bold", bg=False)

    save(fig, "fig_sequence", W)


if __name__ == "__main__":
    main()
