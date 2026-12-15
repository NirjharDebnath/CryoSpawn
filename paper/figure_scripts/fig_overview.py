"""Figure (one column, first page): CryoSpawn from the user's and the server's side.

Two lanes over three phases. The top lane shows what the user does: works,
goes away, comes back. The bottom lane shows what the server does at the same
time: the VM runs, hibernates and frees its memory, then wakes on the first
request. The numbers come from benchmarks/RESULTS.md.
"""

from style import (COLUMN_WIDTH, FROZEN, HOST, INK, MUTED, OUTSIDE, WAKE, _text_width, arrow,
                   box, canvas, icon, label, save)

W = COLUMN_WIDTH
# The lane-name column is as wide as its widest label, so the drawing starts at x = 0.
LABEL_W = _text_width("Server", 6.6, True)
LABEL_X = LABEL_W / 2
LANE_LABEL = LABEL_W + 0.12  # left edge of the phase boxes
GAP = 0.2
PHASE_W = (W - LANE_LABEL - 2 * GAP) / 3
PX = [LANE_LABEL + PHASE_W / 2 + i * (PHASE_W + GAP) for i in range(3)]

USER_Y, SERVER_Y, BH = 1.42, 0.72, 0.44
RESULT_Y, RESULT_H = 0.15, 0.30


def main():
    fig, ax = canvas(W, 1.9)

    # Phase headers
    for x, text in zip(PX, ("1. Working", "2. Away", "3. Back")):
        ax.text(x, USER_Y + BH / 2 + 0.11, text, fontsize=6.8, fontweight="bold", color=MUTED, ha="center",
                va="center")

    # Lane names
    for y, name, icon_name, color in ((USER_Y, "User", "user", OUTSIDE),
                                      (SERVER_Y, "Server", "server", HOST)):
        icon(ax, LABEL_X, y + 0.08, icon_name, size=9, color=color)
        ax.text(LABEL_X, y - 0.1, name, fontsize=6.6, fontweight="bold",
                color=color, ha="center", va="center")

    # User lane: what the user does and sees
    u1 = box(ax, PX[0], USER_Y, PHASE_W, BH, "Uses the VM", "SSH or the web", kind="outside",
             size=6.6, sub_size=5.8, icon_name="laptop-code")
    u2 = box(ax, PX[1], USER_Y, PHASE_W, BH, "Goes away", "the VM is idle",
             kind="outside", size=6.6, sub_size=5.8, icon_name="mug-hot")
    u3 = box(ax, PX[2], USER_Y, PHASE_W, BH, "Comes back", "SSH ready in 0.29 s",
             kind="outside", size=6.6, sub_size=5.8, icon_name="terminal")

    # Server lane: what CryoSpawn does at the same time
    s1 = box(ax, PX[0], SERVER_Y, PHASE_W, BH, "VM running", "uses 512 MB", kind="run",
             size=6.6, sub_size=5.8, icon_name="play")
    s2 = box(ax, PX[1], SERVER_Y, PHASE_W, BH, "Hibernated", "uses 0 MB:\nsaved to disk",
             kind="frozen", size=6.6, sub_size=5.8, icon_name="snowflake")
    s3 = box(ax, PX[2], SERVER_Y, PHASE_W, BH, "Woken up", "by the Ghost Proxy\non the request",
             kind="run", size=6.6, sub_size=5.8, icon_name="ghost")

    # User actions reach the server
    arrow(ax, u1.bottom, s1.top, color=INK, both=True)
    arrow(ax, u3.bottom, s3.top, color=INK, both=True)
    label(ax, PX[1], (USER_Y + SERVER_Y) / 2, "no traffic", size=5.9, color=MUTED, bg=False)

    # Server state changes
    arrow(ax, s1.right, s2.left, color=FROZEN)
    arrow(ax, s2.right, s3.left, color=WAKE)
    label(ax, (s1.right[0] + s2.left[0]) / 2, SERVER_Y - BH / 2 - 0.1, "idle timer",
          size=5.8, color=FROZEN, bg=False)
    label(ax, (s2.right[0] + s3.left[0]) / 2, SERVER_Y - BH / 2 - 0.1, "request",
          size=5.8, color=WAKE, bg=False)

    # Takeaway, aligned with the phase boxes and labelled like the two lanes
    left = LANE_LABEL
    box(ax, (left + W) / 2, RESULT_Y, W - left, RESULT_H, "The user always finds the VM.",
        "The server spends memory only on VMs that are in use.", kind="plain", size=6.8,
        sub_size=6.0)
    icon(ax, LABEL_X, RESULT_Y + 0.07, "lightbulb", size=8, color=INK)
    ax.text(LABEL_X, RESULT_Y - 0.09, "Result", fontsize=6.6, fontweight="bold",
            color=INK, ha="center", va="center")

    save(fig, "fig_overview", W)


if __name__ == "__main__":
    main()
