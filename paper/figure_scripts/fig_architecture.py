"""Figure (one column): the three services, their shared database and the MicroVMs."""

from style import COLUMN_WIDTH, DATA, INK, arrow, box, canvas, label, save

W = COLUMN_WIDTH
SIDE_W, DB_W = 1.12, 0.9  # three boxes in the middle row
VM_W = (W - 0.2) / 2  # two boxes in the bottom row, 0.2 in apart


def main():
    fig, ax = canvas(W, 2.45)

    entry = box(ax, W / 2, 2.19, W, 0.36, "Web entry point (optional)",
                "Nginx web server and Cloudflare Tunnel", kind="host", icon_name="globe")
    dash = box(ax, SIDE_W / 2, 1.56, SIDE_W, 0.4, "User dashboard", "Python web app",
               kind="web", size=7, icon_name="users")
    db = box(ax, W / 2, 1.56, DB_W, 0.4, "Database", "SQLite file", kind="data", size=7,
             icon_name="database")
    admin = box(ax, W - SIDE_W / 2, 1.56, SIDE_W, 0.4, "Admin panel", "Python web app",
                kind="web", size=7, icon_name="user-gear")
    core = box(ax, W / 2, 0.82, W, 0.46, "VM manager service",
               "C++ program, reachable only from the server itself\n"
               "starts, stops and hibernates VMs \u00b7 networking \u00b7 Ghost Proxies",
               kind="core", sub_size=6.3, icon_name="server")
    vm1 = box(ax, VM_W / 2, 0.18, VM_W, 0.36, "MicroVM 1", "running", kind="run", size=7,
              icon_name="play")
    vmn = box(ax, W - VM_W / 2, 0.18, VM_W, 0.36, "MicroVM N", "hibernated: uses no memory",
              kind="frozen", size=7, icon_name="snowflake")

    arrow(ax, entry.at("bottom", dash.x - entry.x), dash.top)
    arrow(ax, entry.at("bottom", admin.x - entry.x), admin.top)

    # Every service reads and writes the shared database.
    arrow(ax, dash.right, db.left, color=DATA, both=True)
    arrow(ax, admin.left, db.right, color=DATA, both=True)
    arrow(ax, core.at("top", 0), db.bottom, color=DATA, both=True)

    arrow(ax, dash.bottom, core.at("top", dash.x - core.x), color=INK)
    arrow(ax, admin.bottom, core.at("top", admin.x - core.x), color=INK)
    label(ax, dash.x, 1.205, "secret key", size=6)
    label(ax, admin.x, 1.205, "secret key", size=6)

    arrow(ax, core.at("bottom", vm1.x - core.x), vm1.top)
    arrow(ax, core.at("bottom", vmn.x - core.x), vmn.top)

    save(fig, "fig_architecture", W)


if __name__ == "__main__":
    main()
