"""Figure (two columns): three ways to reach a VM on a server without a public IP address.

Each row is one path. All paths end at the Ghost Proxy, which forwards to the VMs.
"""

from matplotlib.patches import FancyBboxPatch

from style import (BLUE, INDIGO, SLATE, TEXT_WIDTH, VIOLET, _text_width, arrow, box, canvas,
                   icon, save, tint)

W = TEXT_WIDTH
WIDTHS = (0.95, 0.95, 0.95, 1.0, 0.95, 1.0)
FRAME_PAD = 0.1  # space between the server frame and the boxes inside it
GAP = (W - FRAME_PAD - sum(WIDTHS)) / 5
_lefts = [sum(WIDTHS[:i]) + i * GAP for i in range(6)]
X = [l + w / 2 for l, w in zip(_lefts, WIDTHS)]
ROWS = (2.0, 1.15, 0.3)
BH = 0.58


def main():
    fig, ax = canvas(W, 2.75)
    r1, r2, r3 = ROWS

    # The server frame: everything right of the Cloudflare column runs on the server.
    f_left = _lefts[2] - FRAME_PAD
    f_bot, f_top = r3 - BH / 2 - FRAME_PAD, r1 + BH / 2 + 0.3
    ax.add_patch(FancyBboxPatch((f_left, f_bot), W - f_left, f_top - f_bot,
                                boxstyle="round,pad=0,rounding_size=0.08", linewidth=1.0,
                                edgecolor=SLATE, facecolor=tint(SLATE, 0.04),
                                linestyle=(0, (4, 2)), zorder=0))
    title = "CryoSpawn server, behind home or campus NAT: no incoming ports are opened"
    tx = f_left + 0.1
    icon(ax, tx + 0.06, f_top - 0.15, "server", size=7.5, color=SLATE)
    ax.text(tx + 0.18, f_top - 0.15, title, fontsize=7, fontweight="bold", color="#1f2937",
            ha="left", va="center_baseline")

    def wide(row, a, b, name, sub, kind, icon_name):
        """A box spanning columns a..b (inclusive)."""
        left, right = _lefts[a], _lefts[b] + WIDTHS[b]
        return box(ax, (left + right) / 2, row, right - left, BH, name, sub, kind=kind,
                   size=7, sub_size=6, icon_name=icon_name)

    def cell(row, c, name, sub, kind, icon_name):
        return box(ax, X[c], row, WIDTHS[c], BH, name, sub, kind=kind, size=7, sub_size=6,
                   icon_name=icon_name)

    # Row 1: browser terminal in the user dashboard
    u1 = cell(r1, 0, "Web user", "any browser", "outside", "user")
    term = wide(r1, 2, 3, "Browser terminal", "SSH inside the user dashboard,\n"
                "one web address for every VM", "web", "terminal")

    # Row 2: Cloudflare Tunnel and Nginx
    u2 = cell(r2, 0, "Web visitor", "opens a VM's\nweb address", "outside", "globe")
    cf = cell(r2, 1, "Cloudflare", "public edge\nnetwork", "outside", "cloud")
    tun = cell(r2, 2, "Tunnel client", "link opened from\ninside the server", "core", "route")
    ngx = cell(r2, 3, "Nginx", "finds the VM from\nits web address", "core", "signs-post")

    # Row 3: direct port when no domain is set up
    u3 = cell(r3, 0, "Local user", "same network\nas the server", "outside", "laptop")
    port = wide(r3, 2, 3, "Direct port", "TCP port 2200 + VM number,\nwhen no domain is set up",
                "core", "plug")

    # Ghost Proxy spans all three rows; one VM per row on the right.
    gp_top, gp_bot = r1 + BH / 2, r3 - BH / 2
    gp = box(ax, X[4], (gp_top + gp_bot) / 2, WIDTHS[4], gp_top - gp_bot, "Ghost Proxy",
             "one local socket\nper VM and port\n\nwakes a VM that\nis hibernated", kind="core",
             size=7, sub_size=6, icon_name="ghost")
    vms = [
        cell(r1, 5, "MicroVM 0", "172.16.0.2", "vm", "play"),
        cell(r2, 5, "MicroVM 1", "172.16.0.6", "vm", "play"),
        cell(r3, 5, "MicroVM N", "hibernated", "sleep", "moon"),
    ]

    arrow(ax, u1.right, term.left, color=BLUE)
    arrow(ax, u2.right, cf.left, color=VIOLET)
    arrow(ax, cf.right, tun.left, color=VIOLET, both=True)
    arrow(ax, tun.right, ngx.left, color=INDIGO)
    arrow(ax, u3.right, port.left, color=INDIGO)
    for src in (term, ngx, port):
        arrow(ax, src.right, (gp.left[0], src.y), color=INDIGO)
    for vm in vms:
        arrow(ax, (gp.right[0], vm.y), vm.left, color=INDIGO)

    save(fig, "fig_access", W)


if __name__ == "__main__":
    main()
