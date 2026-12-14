"""Figure (one column): the states a MicroVM moves through, from creation to removal."""

from style import COLUMN_WIDTH, GREEN, INK, ORANGE, RED, arrow, box, canvas, label, save

# Three columns and three rows on a shared grid, so every box lines up.
COLS = (0.46, 1.75, 3.04)
ROWS = (2.29, 1.39, 0.49)
BW, BH = 0.92, 0.5


def main():
    W, H = COLUMN_WIDTH, 2.67
    fig, ax = canvas(W, H)
    L, C, R = COLS
    TOP, MID, BOT = ROWS

    def state(x, y, name, sub, kind, icon_name):
        return box(ax, x, y, BW, BH, name, sub, kind=kind, size=7, sub_size=5.8,
                   icon_name=icon_name)

    restart = state(C, TOP, "Restarting", "process\nreplaced", "core", "rotate")
    boot = state(L, MID, "Booting", "operating\nsystem starts", "core", "power-off")
    run = state(C, MID, "Running", "uses CPU\nand memory", "vm", "play")
    gone = state(R, MID, "Removed", "all resources\nfreed", "danger", "trash-can")
    wake = state(L, BOT, "Waking", "loading the\nsnapshot", "sleep", "sun")
    hib = state(C, BOT, "Hibernated", "saved to disk,\nno memory used", "sleep", "moon")

    # Start and restart
    arrow(ax, boot.right, run.left, color=GREEN)
    label(ax, (boot.right[0] + run.left[0]) / 2, MID + 0.11, "booted", size=5.8)
    arrow(ax, run.top, restart.bottom, color=INK)
    label(ax, C + 0.05, (TOP + MID) / 2, "restart or\ndisk change", size=5.8, ha="left")
    arrow(ax, restart.left, boot.top, color=INK, path=[(L, TOP)])
    label(ax, (L + restart.left[0]) / 2 + 0.12, TOP + 0.1, "new process", size=5.8)

    # Removal
    arrow(ax, run.right, gone.left, color=RED)
    label(ax, (run.right[0] + gone.left[0]) / 2, MID + 0.15, "delete\nor crash", size=5.8)
    arrow(ax, hib.right, gone.bottom, color=RED, path=[(R, BOT)])
    label(ax, R + 0.06, (MID + BOT) / 2 - 0.08, "delete", size=5.8, ha="left")

    # Hibernate and wake
    arrow(ax, run.at("bottom", 0.18), hib.at("top", 0.18), color=ORANGE)
    label(ax, C + 0.23, (MID + BOT) / 2, "idle timer,\nschedule\nor request", size=5.8, ha="left")
    arrow(ax, hib.left, wake.right, color=ORANGE)
    label(ax, (hib.left[0] + wake.right[0]) / 2, BOT - BH / 2 - 0.12, "incoming traffic or wake request",
          size=5.8, bg=False)
    arrow(ax, wake.at("top", 0.25), run.at("bottom", -0.25), color=GREEN)
    label(ax, (L + C) / 2 - 0.02, (MID + BOT) / 2 + 0.02, "resumed", size=5.8)

    save(fig, "fig_lifecycle", W)


if __name__ == "__main__":
    main()
