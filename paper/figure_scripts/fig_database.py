"""Figure (two columns): entity-relationship diagram of the shared SQLite database.

Columns and types come from internal/database.hpp (VM manager tables) and
frontend/app.py and frontend/quotas.py (web app tables). Relationships use
"1" and "*" end labels, in the plain style of tools such as dbdiagram.io.
The links are ID columns; SQLite does not enforce them.
"""

import math

from matplotlib.patches import FancyBboxPatch

from style import DATA, INK, KINDS, MUTED, TEXT_WIDTH, Box, _text_width, canvas, icon, save

W = TEXT_WIDTH
LOOP = 0.16  # room left of column 1 for the users -> projects line
COL_W = (1.5, 3.25, 1.55)
COL_GAP = (W - LOOP - sum(COL_W)) / 2
COL_LEFT = (LOOP, LOOP + COL_W[0] + COL_GAP, LOOP + COL_W[0] + COL_W[1] + 2 * COL_GAP)

HEAD_H = 0.18
ROW = 0.13
TOP = 3.55
KEY = DATA  # primary-key icon
SEP = "#e5e7eb"  # row separator lines
REL = MUTED  # relationship lines: plain links between tables

# (column, type, badge)
USERS = [("id", "INTEGER", "PK"), ("username", "TEXT", "UQ"), ("password_hash", "TEXT", ""),
         ("role", "TEXT", "")]
PROJECTS = [("id", "INTEGER", "PK"), ("owner_id", "INTEGER", "FK"), ("name", "TEXT", ""),
            ("description", "TEXT", ""), ("created_at", "TEXT", ""),
            ("UNIQUE (owner_id, name)", "", "note")]
QUOTAS = [("id", "INTEGER = 1", "PK"), ("rootfs_soft_limit_gb", "INTEGER", ""),
          ("rootfs_hard_limit_gb", "INTEGER", ""), ("max_vm_rootfs_gb", "INTEGER", ""),
          ("volumes_hard_limit_gb", "INTEGER", ""), ("max_vms_per_user", "INTEGER", "")]
VMS = [("slot_id", "INTEGER", "PK"), ("uuid", "TEXT", ""), ("name", "TEXT", ""),
       ("owner_id", "INTEGER", "FK"), ("project_name", "TEXT", "FK"), ("pid", "INTEGER", ""),
       ("status", "TEXT", ""), ("vcpus", "INTEGER", ""), ("mem_mib", "INTEGER", ""),
       ("rootfs_gb", "INTEGER", ""), ("guest_ip", "TEXT", ""), ("host_ip", "TEXT", ""),
       ("tap_name", "TEXT", ""), ("mac", "TEXT", ""), ("host_port", "INTEGER", ""),
       ("ssh_exposed", "INTEGER", ""), ("http_exposed", "INTEGER", ""),
       ("https_exposed", "INTEGER", ""), ("wake_cron", "TEXT", ""), ("sleep_cron", "TEXT", ""),
       ("next_wake_epoch", "INTEGER", ""), ("next_sleep_epoch", "INTEGER", ""),
       ("idle_timeout_mins", "INTEGER", ""), ("prevent_hibernation", "INTEGER", ""),
       ("allow_interproject_routing", "INTEGER", "")]
TOKENS = [("id", "INTEGER", "PK"), ("token_hash", "TEXT (SHA-256)", "UQ"),
          ("target_vm_id", "INTEGER", "FK"), ("owner_id", "INTEGER", "FK"),
          ("expires_at", "INTEGER", ""), ("uses_left", "INTEGER", ""),
          ("created_at", "INTEGER", "")]
VOLUMES = [("id", "INTEGER", "PK"), ("uuid", "TEXT", "UQ"), ("name", "TEXT", ""),
           ("size_gb", "INTEGER", ""), ("owner_id", "INTEGER", "FK"),
           ("attached_vm_id", "INTEGER", "FK"), ("attached_vm_id = -1: not attached", "", "note")]
LINKS = [("id", "INTEGER", "PK"), ("owner_id", "INTEGER", "FK"), ("project_name", "TEXT", ""),
         ("vm1_id", "INTEGER", "FK"), ("vm2_id", "INTEGER", "FK"),
         ("UNIQUE (vm1_id, vm2_id)", "", "note")]
SETTINGS = [("key", "TEXT", "PK"), ("value", "TEXT", "")]


def card_height(rows, split=1):
    return HEAD_H + ROW * math.ceil(len(rows) / split)


class Card(Box):
    def __init__(self, x, y, w, h, rows):
        super().__init__(x, y, w, h)
        self.rows = rows  # column name -> y

    def row(self, name):
        return self.rows[name]


def draw_row(ax, left, w, y, name, typ, mark):
    if mark == "note":
        ax.text(left + 0.07, y, name, fontsize=5.5, style="italic", color=MUTED, ha="left",
                va="center_baseline", zorder=4)
        return
    if mark == "PK":
        icon(ax, left + 0.1, y, "key", size=5, color=KEY)
    if mark == "UQ":
        typ = f"{typ}  unique"
    ax.text(left + 0.2, y, name, fontsize=5.8, fontweight="bold" if mark == "PK" else "normal",
            color=INK, ha="left", va="center_baseline", zorder=4)
    ax.text(left + w - 0.06, y, typ, fontsize=5.0, color=MUTED, ha="right",
            va="center_baseline", zorder=4)


def card(ax, col, top, name, rows, kind, icon_name, split=1):
    edge = KINDS[kind][0]
    left, w = COL_LEFT[col], COL_W[col]
    h = card_height(rows, split)
    ax.add_patch(FancyBboxPatch((left, top - h), w, h, boxstyle="round,pad=0,rounding_size=0.04",
                                linewidth=0.8, edgecolor="#cbd5e1", facecolor="white", zorder=2))
    ax.add_patch(FancyBboxPatch((left, top - HEAD_H), w, HEAD_H,
                                boxstyle="round,pad=0,rounding_size=0.04", linewidth=0.8,
                                edgecolor=edge, facecolor=edge, zorder=2))
    hy = top - HEAD_H / 2
    icon(ax, left + 0.11, hy, icon_name, size=5.8, color="white")
    ax.text(left + 0.22, hy, name, fontsize=6.4, fontweight="bold", color="white", ha="left",
            va="center_baseline", zorder=4)
    per_col = math.ceil(len(rows) / split)
    sub_w = w / split
    ys = {}
    for i, (cname, typ, mark) in enumerate(rows):
        c, r = divmod(i, per_col)
        y = top - HEAD_H - ROW * (r + 0.5)
        if r > 0:
            ax.plot([left + c * sub_w + 0.02, left + (c + 1) * sub_w - 0.02],
                    [y + ROW / 2] * 2, color=SEP, lw=0.5, zorder=3)
        draw_row(ax, left + c * sub_w, sub_w, y, cname, typ, mark)
        ys.setdefault(cname, y)
    if split == 2:
        mid = left + sub_w
        ax.plot([mid, mid], [top - HEAD_H, top - h], color=SEP, lw=0.8, zorder=3)
    return Card(left + w / 2, top - h / 2, w, h, ys)


def relation(ax, points, start_label="1", end_label="*"):
    """A line between two columns with cardinality labels at both ends."""
    xs, ys = zip(*points)
    ax.plot(xs, ys, color=REL, lw=0.9, zorder=1, solid_joinstyle="miter")
    for p, q, text in ((points[0], points[1], start_label), (points[-1], points[-2], end_label)):
        dx, dy = q[0] - p[0], q[1] - p[1]
        if dx:  # horizontal end: label above the line, just off the card
            x, y, ha, va = p[0] + (0.035 if dx > 0 else -0.035), p[1] + 0.02, \
                "left" if dx > 0 else "right", "bottom"
        else:  # vertical end: label beside the line
            x, y, ha, va = p[0] + 0.035, p[1] + (0.03 if dy > 0 else -0.03), "left", \
                "bottom" if dy > 0 else "top"
        ax.text(x, y, text, fontsize=6, fontweight="bold", color=REL, ha=ha, va=va, zorder=4)


def main():
    fig, ax = canvas(W, 4.1)

    web, core = KINDS["web"][0], KINDS["core"][0]
    for col, text, color, x1 in ((0, "Python web apps", web, COL_LEFT[0] + COL_W[0]),
                                 (1, "C++ VM manager", core, W)):
        ax.text(COL_LEFT[col], TOP + 0.13, text, fontsize=6.8, fontweight="bold", color=color,
                ha="left", va="center")
        ax.plot([COL_LEFT[col], x1], [TOP + 0.04] * 2, color=color, lw=0.8)

    vms = card(ax, 1, TOP, "vms", VMS, "core", "microchip", split=2)
    span = vms.h + 0.4 + card_height(TOKENS)
    tokens = card(ax, 1, TOP - vms.h - 0.4, "peering_tokens", TOKENS, "core", "key")

    def column(col, specs):
        gap = (span - sum(card_height(r) for _, r, _, _ in specs)) / (len(specs) - 1)
        top, out = TOP, []
        for name, rows, kind, icon_name in specs:
            out.append(card(ax, col, top, name, rows, kind, icon_name))
            top -= card_height(rows) + gap
        return out

    users, projects, _ = column(0, [("users", USERS, "web", "user"),
                                    ("projects", PROJECTS, "web", "folder-open"),
                                    ("quotas", QUOTAS, "web", "gauge-high")])
    volumes, links, _ = column(2, [("volumes", VOLUMES, "core", "hard-drive"),
                                   ("network_links", LINKS, "core", "link"),
                                   ("settings", SETTINGS, "core", "sliders")])

    ul, ur = users.x - users.w / 2, users.x + users.w / 2
    vl, vr = vms.x - vms.w / 2, vms.x + vms.w / 2
    sl = volumes.x - volumes.w / 2
    g1 = (vl - ur) / 3  # two elbow lanes in each gap
    g2 = (sl - vr) / 3

    # Lines join the exact columns. Elbows use separate lanes, so no lines cross.
    a, b = users.row("id"), vms.row("owner_id")
    relation(ax, [(ur, a), (ur + g1, a), (ur + g1, b), (vl, b)])
    a, b = projects.row("name"), vms.row("project_name")
    relation(ax, [(ur, a), (ur + 2 * g1, a), (ur + 2 * g1, b), (vl, b)])
    a, b = users.row("id"), projects.row("owner_id")
    relation(ax, [(ul, a), (ul - 0.13, a), (ul - 0.13, b), (ul, b)])
    a = vms.row("slot_id") - 1.5 * ROW
    for col_name, start in (("vm1_id", "1"), ("vm2_id", "")):  # one shared start, one label
        b = links.row(col_name)
        relation(ax, [(vr, a), (vr + g2, a), (vr + g2, b), (sl, b)], start, "*")
    a, b = vms.row("slot_id"), volumes.row("attached_vm_id")
    relation(ax, [(vr, a), (vr + 2 * g2, a), (vr + 2 * g2, b), (sl, b)], "0..1", "*")
    relation(ax, [(vms.x, vms.y - vms.h / 2), (vms.x, tokens.y + tokens.h / 2)])

    # Legend row
    ly = tokens.y - tokens.h / 2 - 0.17
    x = COL_LEFT[0]
    icon(ax, x + 0.05, ly, "key", size=5.5, color=KEY)
    ax.text(x + 0.15, ly, "primary key", fontsize=5.8, color=INK, ha="left", va="center_baseline")
    x += 0.15 + _text_width("primary key", 5.8, False) + 0.3
    for left_lab, right_lab, text in (("1", "*", "one to many"),
                                      ("0..1", "*", "zero or one to many")):
        ax.text(x, ly, left_lab, fontsize=6, fontweight="bold", color=REL, ha="left",
                va="center_baseline")
        lx = x + _text_width(left_lab, 6, True) + 0.05
        ax.plot([lx, lx + 0.3], [ly + 0.02] * 2, color=REL, lw=0.9)
        ax.text(lx + 0.35, ly, right_lab, fontsize=6, fontweight="bold", color=REL, ha="left",
                va="center_baseline")
        ax.text(lx + 0.45, ly, text, fontsize=5.8, color=INK, ha="left", va="center_baseline")
        x = lx + 0.45 + _text_width(text, 5.8, False) + 0.3
    ax.text(W, ly, "Every owner_id refers to users.id", fontsize=5.8, style="italic",
            color=MUTED, ha="right", va="center_baseline")

    save(fig, "fig_database", W)


if __name__ == "__main__":
    main()
