#!/usr/bin/env bash
# Build main.pdf from main.tex and references.bib.
set -euo pipefail
cd "$(dirname "$0")"

for tool in pdflatex bibtex; do
    command -v "$tool" >/dev/null || { echo "$tool not found. Install TeX Live, then run this script again." >&2; exit 1; }
done

latex() {
    pdflatex -interaction=nonstopmode -halt-on-error -output-directory=build main.tex >/dev/null ||
        { echo "LaTeX failed. Read paper/build/main.log." >&2; exit 1; }
}

mkdir -p build
cp references.bib IEEEtran.bst build/
latex
(cd build && bibtex main >/dev/null) || { echo "BibTeX failed. Read paper/build/main.blg." >&2; exit 1; }
latex
latex
cp build/main.pdf main.pdf
rm -rf build
echo "Done: paper/main.pdf"
