# 🖼️ Paper figure scripts

> **Written for:** authors and contributors who change or rebuild the figures in the CryoSpawn paper.

These Python scripts draw every figure in [`../main.tex`](../main.tex). Each script writes one PDF to [`../figures/`](../figures/), and the paper includes those PDFs. The figures are vector files, so they stay sharp at any zoom.

## 🚀 Rebuild the figures

1. Install the two dependencies:

   ```bash
   pip install -r paper/figure_scripts/requirements.txt
   ```

2. Run the build script from the repository root:

   ```bash
   python paper/figure_scripts/make_all.py
   ```

3. Build the paper with `paper/build.sh` (Linux, macOS) or `paper\build.bat` (Windows).

For each figure, the script prints its final size in inches. If a figure does not fill its target width, the script prints a warning.

## 📁 Files

| File | Figure in the paper | Width |
| --- | --- | --- |
| `style.py` | Shared colors, fonts, boxes, arrows, icons and the save step | n/a |
| `fig_overview.py` | The idea at a glance, on the first page | One column |
| `fig_architecture.py` | Services, shared database and MicroVMs | One column |
| `fig_database.py` | Tables in the shared database | Two columns |
| `fig_lifecycle.py` | States of a MicroVM | One column |
| `fig_network.py` | Firewall rules and the packet watcher | Two columns |
| `fig_ghost_proxy.py` | How a Ghost Proxy handles a connection | One column |
| `fig_sequence.py` | Create, hibernate and wake, step by step | Two columns |
| `fig_access.py` | Three ways to reach a VM without a public IP | Two columns |
| `fig_results.py` | Start, hibernate and wake times (`fig_results_lifecycle`) | One column |
| `fig_results.py` | Ghost Proxy load test (`fig_results_proxy`) | Two columns |
| `make_all.py` | Runs every script above | n/a |

## 🎨 Style rules

- **Widths:** a figure is one column (3.5 in) or two columns (7.16 in) wide. The save step crops each figure to its drawing, so the figure has no outer margin.
- **Font:** sans-serif. The scripts use Arial or Helvetica when one is installed. Otherwise they use DejaVu Sans, which ships with matplotlib.
- **Icons:** icons come from the Font Awesome Free icon font in the `fontawesomefree` package. Use them by name, for example `icon_name="server"`. Do not draw icons by hand.
- **Colors:** each color has one meaning in every figure, for boxes, arrows, bands and chart marks. A plain request or connection is a black arrow. Use the names from `style.py` (for example `kind="frozen"` or `color=WAKE`), not raw color codes.

| Name in `style.py` | Color | Meaning |
| --- | --- | --- |
| `OUTSIDE` | Pink | Outside world: people, browsers, the Internet, Cloudflare |
| `HOST` | Slate | Host system: firewall, virtual cables, Nginx, tunnel client |
| `WEB` | Blue | Web apps: user dashboard, admin panel, browser terminal |
| `CORE` | Violet | The VM manager and its parts: Ghost Proxy, packet watcher |
| `DATA` | Gold | Data and storage: database, keys |
| `RUN` | Green | Running VM, allowed traffic, success, starting a VM |
| `FROZEN` | Ice cyan | Hibernated VM, hibernating (cold) |
| `WAKE` | Orange | Waking a VM, the wake path (warm) |
| `FAIL` | Red | Blocked traffic, removed VM, failure. Boxes have a dashed edge. |
| `NEUTRAL` | Gray | States in between (booting, restarting), frames and summaries |

Hibernated VMs use the snowflake icon.

> [!IMPORTANT]
> Some captions in `main.tex` name colors (the lifecycle, Ghost Proxy and results figures). If you change a color, update those captions too.

> [!NOTE]
> The results chart copies its numbers from `benchmarks/RESULTS.md` and `benchmarks/RESULTS_async.md`. If you run the benchmarks again, update the numbers in `fig_results.py` and in the paper's tables.

## ⚖️ Icon license

Font Awesome Free icons are licensed under [CC BY 4.0](https://fontawesome.com/license/free). The font files are licensed under the SIL Open Font License 1.1.
