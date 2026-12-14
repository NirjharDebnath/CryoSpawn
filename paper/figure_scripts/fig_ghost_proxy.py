"""Figure (one column): how a Ghost Proxy handles a connection to a running or a hibernated VM."""

from style import COLUMN_WIDTH, GREEN, INK, ORANGE, arrow, box, canvas, label, save

# Full-width boxes span the same left and right edges as the two branch columns.
LEFT_EDGE, RIGHT_EDGE, GAP = 0.0, COLUMN_WIDTH, 0.16
FULL_X = (LEFT_EDGE + RIGHT_EDGE) / 2
FULL_W = RIGHT_EDGE - LEFT_EDGE
HALF_W = (FULL_W - GAP) / 2
L = LEFT_EDGE + HALF_W / 2
R = RIGHT_EDGE - HALF_W / 2


def main():
    W, H = COLUMN_WIDTH, 3.85
    fig, ax = canvas(W, H)

    src = box(ax, FULL_X, 3.6, FULL_W, 0.4, "Incoming connections",
              "from the browser terminal, Nginx or an SSH client", kind="outside", sub_size=6,
              icon_name="users")
    lis = box(ax, FULL_X, 2.9, FULL_W, 0.48, "Listening sockets",
              "one local socket per VM port (22, 80, 443)  ·  optional TCP port 2200 + VM number",
              kind="core", sub_size=6, icon_name="plug")
    pool = box(ax, FULL_X, 2.2, FULL_W, 0.4, "Shared worker pool",
               "event-driven, up to 2048 open connections", kind="core", sub_size=6,
               icon_name="gears")
    fast = box(ax, L, 1.5, HALF_W, 0.5, "Fast path", "VM is running:\nconnect to it at once",
               kind="vm", sub_size=6, icon_name="bolt")
    wake = box(ax, R, 1.5, HALF_W, 0.5, "Wake waiting room",
               "VM is hibernated: the first\nconnection starts the wake-up", kind="sleep", sub_size=6,
               icon_name="hourglass-half")
    wait = box(ax, R, 0.88, HALF_W, 0.44, None,
               "check every 40 ms, for up to 10 s;\nlater connections wait in line",
               kind="sleep", sub_size=6)
    relay = box(ax, FULL_X, 0.27, FULL_W, 0.46, "Two-way relay to the VM",
                "copies data in 32 KB pieces  ·  each direction closes on its own  ·  "
                "30 s idle limit", kind="core", sub_size=6,
                icon_name="arrow-right-arrow-left")

    arrow(ax, src.bottom, lis.top)
    arrow(ax, lis.bottom, pool.top)
    arrow(ax, pool.at("bottom", L - FULL_X), fast.top, color=GREEN)
    arrow(ax, pool.at("bottom", R - FULL_X), wake.top, color=ORANGE)
    label(ax, L + 0.05, 1.885, "running", size=6, ha="left", color=GREEN, bg=False)
    label(ax, R + 0.05, 1.885, "hibernated", size=6, ha="left", color=ORANGE, bg=False)
    arrow(ax, wake.bottom, wait.top, color=ORANGE)
    arrow(ax, fast.bottom, relay.at("top", L - FULL_X), color=GREEN)
    arrow(ax, wait.bottom, relay.at("top", R - FULL_X), color=ORANGE)
    label(ax, R + 0.05, 0.57, "VM answers", size=6, ha="left", color=ORANGE, bg=False)

    save(fig, "fig_ghost_proxy", W)


if __name__ == "__main__":
    main()
