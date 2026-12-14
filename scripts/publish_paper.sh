#!/usr/bin/env bash
# Build the paper, add it to an assembled site, and point the site's paper links at it.
#
# Usage: scripts/publish_paper.sh <site_dir>
#
# The PDF is saved as <site_dir>/paper/CryoSpawn-<hash>-<YYYYMMDD-HHMM>IST.pdf, where
# <hash> is the first 8 characters of the commit being built ($GITHUB_SHA in CI,
# otherwise the local HEAD) and the time is India Standard Time (UTC+05:30).
# Every "paper.pdf" link in <site_dir>/index.html and <site_dir>/flow/index.html is
# rewritten to that file.
set -euo pipefail

site_dir="${1:?Usage: publish_paper.sh <site_dir>}"
repo_root="$(cd "$(dirname "$0")/.." && pwd)"
pages=("$site_dir/index.html" "$site_dir/flow/index.html")

for page in "${pages[@]}"; do
    [ -f "$page" ] || { echo "Missing $page. Assemble the site before publishing the paper." >&2; exit 1; }
done

# 1. Build paper/main.pdf with the existing build script.
bash "$repo_root/paper/build.sh"

# 2. Name the file from the commit hash and the IST build time.
sha="${GITHUB_SHA:-$(git -C "$repo_root" rev-parse HEAD)}"
hash="${sha:0:8}"
# IST has no daylight saving time, so UTC + 5:30 is always correct.
stamp="$(date -u -d '+5 hours 30 minutes' +%Y%m%d-%H%M)"
name="CryoSpawn-${hash}-${stamp}IST.pdf"

mkdir -p "$site_dir/paper"
cp "$repo_root/paper/main.pdf" "$site_dir/paper/$name"

# 3. Point the paper links at the new file.
for page in "${pages[@]}"; do
    grep -q 'paper\.pdf' "$page" || { echo "No paper.pdf link found in $page." >&2; exit 1; }
    sed -i "s#paper\.pdf#paper/${name}#g" "$page"
done

echo "Published paper: paper/$name"
if [ -n "${GITHUB_OUTPUT:-}" ]; then
    echo "paper_file=paper/$name" >> "$GITHUB_OUTPUT"
fi
