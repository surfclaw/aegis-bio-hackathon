#!/usr/bin/env bash
# P5.13 test model only: bio-sim (pinned, with the P5 driven-mode patch) plus
# one changed line, so that core_clk_count starts at 2^30 - 4,000,000 instead
# of 0 when a core is enabled. Everything else is the same RTL. Image tag
# bio-sim:aegis-p513-seed. The demo image bio-sim:aegis-p5 is not touched.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SRC="$ROOT/build/bio-sim-p5"
DEST="$ROOT/build/p5_13/bio-sim-seed"
[[ -f "$SRC/.aegis-p5-build-copy" ]] || { echo "run tools/build_sim_p5.sh first" >&2; exit 1; }
rm -rf -- "$DEST"; mkdir -p "$(dirname "$DEST")"; cp -r "$SRC" "$DEST"
patch --batch -p1 -d "$DEST" -i "$ROOT/tools/p5_13/bio-sim-seed/0002-seeded-clk-count.patch"
docker build --tag bio-sim:aegis-p513-seed "$DEST"
