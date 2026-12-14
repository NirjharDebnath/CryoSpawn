"""Rebuild every paper figure into paper/figures/.

Run from any folder:  python paper/figure_scripts/make_all.py
"""

import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

FIGURES = [
    "fig_overview",
    "fig_architecture",
    "fig_database",
    "fig_lifecycle",
    "fig_network",
    "fig_ghost_proxy",
    "fig_sequence",
    "fig_access",
    "fig_results",
]

if __name__ == "__main__":
    for name in FIGURES:
        importlib.import_module(name).main()
