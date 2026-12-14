"""Two result figures: start, hibernate and wake times (one column), and the Ghost Proxy
load test (two columns).

Numbers are copied from benchmarks/RESULTS.md (lifecycle) and
benchmarks/RESULTS_async.md (proxy load test with the asyncio guest server).
"""

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

from style import (COLUMN_WIDTH, GREEN, GRID, INDIGO, INK, MUTED, ORANGE, RED, TEXT_WIDTH,
                   save)

# benchmarks/RESULTS.md, section 1 (milliseconds)
LIFECYCLE = [
    ("Cold start:\nVM started", 627.19, INDIGO),
    ("Cold start:\nSSH ready", 1805.71, INDIGO),
    ("Hibernate", 582.74, ORANGE),
    ("Wake through\nthe API", 6.31, ORANGE),
    ("Wake on traffic:\nSSH ready", 626.91, ORANGE),
]

# benchmarks/RESULTS_async.md: concurrency, succeeded, requests, req/s, p99 ms
PROXY = [
    (1, 400, 400, 2315.7, 0.52),
    (10, 400, 400, 3219.4, 3.42),
    (50, 400, 400, 3830.3, 15.06),
    (100, 400, 400, 3833.8, 29.22),
    (250, 500, 500, 8241.5, 26.71),
    (500, 1000, 1000, 900.7, 1052.43),
    (1000, 684, 2000, 67.5, 73.55),
]


def tidy(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=INK, width=0.8, length=3)
    ax.set_axisbelow(True)


def concurrency_axis(ax):
    """Concurrency levels as evenly spaced categories."""
    ax.set_xticks(range(len(PROXY)))
    ax.set_xticklabels([f"{c:g}" if c < 1000 else "1k" for c, *_ in PROXY])
    ax.set_xlim(-0.4, len(PROXY) - 0.6)
    ax.set_xlabel("Concurrent connections", color=INK)


def lifecycle_figure():
    """One column: start, hibernate and wake times as horizontal bars."""
    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH, 2.3))
    names = [n for n, _, _ in LIFECYCLE][::-1]
    values = [v for _, v, _ in LIFECYCLE][::-1]
    colors = [c for _, _, c in LIFECYCLE][::-1]
    bars = ax.barh(names, values, color=colors, height=0.68)
    for bar, v in zip(bars, values):
        ax.text(bar.get_width() + 30, bar.get_y() + bar.get_height() / 2,
                f"{v:,.0f} ms" if v >= 10 else f"{v:.2f} ms", va="center", ha="left",
                fontsize=6.5, color=INK)
    ax.set_xlim(0, 2250)
    ax.set_xticks([0, 500, 1000, 1500, 2000])
    ax.set_xlabel("Time (ms)", color=INK)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.tick_params(axis="y", length=0)
    tidy(ax)
    save(fig, "fig_results_lifecycle", COLUMN_WIDTH)


def proxy_figure():
    """Two columns: Ghost Proxy throughput and 99th percentile delay, side by side."""
    fig = plt.figure(figsize=(TEXT_WIDTH, 2.6))
    grid = fig.add_gridspec(1, 2, wspace=0.22)
    conc = list(range(len(PROXY)))  # category positions
    ok = [s == r for _, s, r, _, _ in PROXY]

    # (a) Throughput
    ax = fig.add_subplot(grid[0])
    rps = [v for *_, v, _ in PROXY]
    ax.plot(conc, rps, color=GREEN, lw=2.4, zorder=2)
    ax.scatter(conc, rps, s=42, zorder=3, color=[GREEN if k else RED for k in ok],
               edgecolor="white", linewidth=1.0)
    ax.annotate("peak 8,242", (4, 8241.5), xytext=(-6, 0), textcoords="offset points",
                fontsize=6.3, color=INK, ha="right", va="center")
    ax.text(-0.2, 7300, "red point (1k):\n684 of 2,000\nsucceeded", fontsize=6.3,
            color=RED, ha="left", va="top")
    ax.set_ylim(0, 9500)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:g}k" if v else "0"))
    ax.set_ylabel("Requests per second", color=INK)
    concurrency_axis(ax)
    ax.grid(axis="y", color=GRID, lw=0.6)
    tidy(ax)
    ax.set_title("(a) Throughput", fontsize=7.5, fontweight="bold", color=INK, loc="left")

    # (b) 99th percentile delay
    ax = fig.add_subplot(grid[1])
    p99 = [v for *_, v in PROXY]
    ax.plot(conc, p99, color=INDIGO, lw=2.4, zorder=2)
    ax.scatter(conc, p99, s=42, zorder=3, color=[INDIGO if k else RED for k in ok],
               edgecolor="white", linewidth=1.0)
    ax.annotate("1,052 ms", (5, 1052.43), xytext=(-6, 0), textcoords="offset points",
                fontsize=6.3, color=INK, ha="right", va="center")
    ax.set_yscale("log")
    ax.set_ylim(0.3, 3000)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_ylabel("99th percentile delay (ms)", color=INK)
    concurrency_axis(ax)
    ax.grid(axis="y", color=GRID, lw=0.6)
    tidy(ax)
    ax.set_title("(b) Delay", fontsize=7.5, fontweight="bold", color=INK, loc="left")

    save(fig, "fig_results_proxy", TEXT_WIDTH)


def main():
    lifecycle_figure()
    proxy_figure()


if __name__ == "__main__":
    main()
