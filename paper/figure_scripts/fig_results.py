"""Two result figures: start, hibernate and wake times (one column), and the Ghost Proxy
load test (two columns).

Numbers are copied from benchmarks/RESULTS.md (lifecycle) and
benchmarks/RESULTS_async.md (proxy load test with the asyncio guest server).
"""

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

from style import (COLUMN_WIDTH, CORE, FAIL, FROZEN, GRID, INK, MUTED, RUN, TEXT_WIDTH, WAKE,
                   save)

# benchmarks/RESULTS.md, section 1 (milliseconds)
LIFECYCLE = [
    ("Cold start:\nVM started", 1500.06, RUN),
    ("Cold start:\nSSH ready", 2677.95, RUN),
    ("Hibernate", 1135.41, FROZEN),
    ("Wake through\nthe API", 7.41, WAKE),
    ("Wake on traffic:\nSSH ready", 278.55, WAKE),
]

# benchmarks/RESULTS_async.md: concurrency, succeeded, requests, req/s, p99 ms
PROXY = [
    (1, 400, 400, 2272.2, 0.60),
    (10, 400, 400, 7975.5, 1.71),
    (50, 400, 400, 10263.0, 5.08),
    (100, 400, 400, 8523.3, 12.84),
    (250, 500, 500, 7224.7, 33.78),
    (500, 1000, 1000, 903.5, 1030.42),
    (1000, 788, 2000, 77.6, 108.85),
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
    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH, 2.0))
    names = [n for n, _, _ in LIFECYCLE][::-1]
    values = [v for _, v, _ in LIFECYCLE][::-1]
    colors = [c for _, _, c in LIFECYCLE][::-1]
    bars = ax.barh(names, values, color=colors, height=0.68)
    for bar, v in zip(bars, values):
        ax.text(bar.get_width() + 30, bar.get_y() + bar.get_height() / 2,
                f"{v:,.0f} ms" if v >= 10 else f"{v:.2f} ms", va="center", ha="left",
                fontsize=6.5, color=INK)
    ax.set_xlim(0, 3150)
    ax.set_xticks([0, 500, 1000, 1500, 2000, 2500, 3000])
    ax.set_xlabel("Time (ms)", color=INK)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.tick_params(axis="y", length=0)
    tidy(ax)
    save(fig, "fig_results_lifecycle", COLUMN_WIDTH)


def proxy_figure():
    """Two columns: Ghost Proxy throughput and 99th percentile delay, side by side."""
    fig = plt.figure(figsize=(TEXT_WIDTH, 1.9))
    grid = fig.add_gridspec(1, 2, wspace=0.22)
    conc = list(range(len(PROXY)))  # category positions
    ok = [s == r for _, s, r, _, _ in PROXY]

    # (a) Throughput
    ax = fig.add_subplot(grid[0])
    rps = [v for *_, v, _ in PROXY]
    ax.plot(conc, rps, color=CORE, lw=2.0, zorder=2)
    ax.scatter(conc, rps, s=30, zorder=3, color=[CORE if k else FAIL for k in ok],
               edgecolor="white", linewidth=1.0)
    ax.annotate("peak 10,263", (2, 10263), xytext=(0, 5), textcoords="offset points",
                fontsize=6.3, color=INK, ha="center", va="bottom")
    ax.annotate("788 of 2,000\nsucceeded", (6, 77.6), xytext=(4, 32),
                textcoords="offset points", fontsize=6.3, color=FAIL, ha="right",
                va="bottom")
    ax.set_ylim(0, 11800)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:g}k" if v else "0"))
    ax.set_ylabel("Requests per second", color=INK)
    concurrency_axis(ax)
    ax.grid(axis="y", color=GRID, lw=0.6)
    tidy(ax)
    ax.set_title("(a) Throughput", fontsize=7.5, fontweight="bold", color=INK, loc="left")

    # (b) 99th percentile delay
    ax = fig.add_subplot(grid[1])
    p99 = [v for *_, v in PROXY]
    ax.plot(conc, p99, color=CORE, lw=2.0, zorder=2)
    ax.scatter(conc, p99, s=30, zorder=3, color=[CORE if k else FAIL for k in ok],
               edgecolor="white", linewidth=1.0)
    ax.annotate("1,030 ms", (5, 1030.42), xytext=(-6, 0), textcoords="offset points",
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
