"""Figure (two columns): how VM traffic leaves, is blocked, or wakes a VM at the host firewall."""

from style import (FAIL, HOST, INK, RUN, TEXT_WIDTH, WAKE, _text_width, arrow, box, canvas, icon,
                   label, save)

W = TEXT_WIDTH
# Four columns across the full width with equal gaps between them.
WIDTHS = (1.25, 1.15, 2.3, 1.4)
GAP = (W - sum(WIDTHS)) / 3
_lefts = [sum(WIDTHS[:i]) + i * GAP for i in range(4)]
VM_X, NIC_X, FW_X, OUT_X = (l + w / 2 for l, w in zip(_lefts, WIDTHS))
VM_W, NIC_W, FW_W, OUT_W = WIDTHS

ROW_A, ROW_B, BH = 1.58, 0.88, 0.46


def main():
    fig, ax = canvas(W, 1.9)

    vm_a = box(ax, VM_X, ROW_A, VM_W, BH, "MicroVM A", "running  \u00b7  172.16.0.2", kind="run",
               size=7, sub_size=6.2, icon_name="play")
    vm_b = box(ax, VM_X, ROW_B, VM_W, BH, "MicroVM B", "hibernated  \u00b7  172.16.0.6",
               kind="frozen", size=7, sub_size=6.2, icon_name="snowflake")
    nic_a = box(ax, NIC_X, ROW_A, NIC_W, BH, "Virtual cable", "host end 172.16.0.1",
                kind="host", size=7, sub_size=6.2, icon_name="ethernet")
    nic_b = box(ax, NIC_X, ROW_B, NIC_W, BH, "Virtual cable", "host end 172.16.0.5",
                kind="host", size=7, sub_size=6.2, icon_name="ethernet")

    # Firewall box with its four rules listed inside.
    fw_top, fw_bot = ROW_A + BH / 2, ROW_B - BH / 2
    fw = box(ax, FW_X, (fw_top + fw_bot) / 2, FW_W, fw_top - fw_bot, None, kind="host")
    left = FW_X - FW_W / 2
    title_w = _text_width("Host firewall", 7.5, True)
    title_left = FW_X - (title_w + 0.16) / 2
    icon(ax, title_left + 0.05, fw_top - 0.14, "shield-halved", size=8, color=HOST)
    ax.text(title_left + 0.16, fw_top - 0.14, "Host firewall", fontsize=7.5, fontweight="bold",
            color=INK, ha="left", va="center_baseline", zorder=4)
    rules = [
        ("circle-check", RUN, "to the Internet, with address translation"),
        ("circle-check", RUN, "between two VMs the user linked"),
        ("circle-xmark", FAIL, "from one VM to another VM"),
        ("circle-xmark", FAIL, "to the local network or the host"),
    ]
    for i, (name, color, text) in enumerate(rules):
        y = fw_top - 0.38 - i * 0.215
        icon(ax, left + 0.15, y, name, size=7.5, color=color)
        ax.text(left + 0.27, y, text, fontsize=6.3, color=INK, ha="left",
                va="center_baseline", zorder=4)

    inet = box(ax, OUT_X, ROW_A, OUT_W, BH, "Internet", "allowed, through the\nhost's main network",
               kind="outside", size=7, sub_size=6.1, icon_name="globe")
    lan = box(ax, OUT_X, ROW_B, OUT_W, BH, "Local network", "blocked: 192.168.x.x,\n10.x.x.x and the host",
              kind="fail", size=7, sub_size=6.1, icon_name="network-wired")

    watch = box(ax, FW_X, 0.21, FW_W, 0.42, "Packet watcher",
                "wakes a hibernated VM when\na linked VM sends traffic to it", kind="core", size=7,
                sub_size=6.1, icon_name="eye")

    arrow(ax, vm_a.right, nic_a.left, both=True)
    arrow(ax, vm_b.right, nic_b.left, both=True)
    arrow(ax, nic_a.right, (fw.left[0], ROW_A), both=True)
    arrow(ax, nic_b.right, (fw.left[0], ROW_B), both=True)
    arrow(ax, (fw.right[0], ROW_A), inet.left, color=RUN)
    arrow(ax, (fw.right[0], ROW_B), lan.left, color=FAIL, dashed=True)

    arrow(ax, fw.bottom, watch.top, color=INK, dashed=True)
    arrow(ax, watch.left, vm_b.bottom, color=WAKE, dashed=True, path=[(vm_b.x, watch.y)])
    label(ax, NIC_X, watch.y + 0.09, "wake", size=6.3, color=WAKE, bg=False)

    save(fig, "fig_network", W)


if __name__ == "__main__":
    main()
