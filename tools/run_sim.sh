#!/usr/bin/env bash
# Run one bio-sim config inside the pinned container image with this repo mounted.
# Usage: tools/run_sim.sh <config-relative-path> [logfile]
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIG="$1"
LOG="${2:-}"
RUN=(docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/work" -w /work bio-sim:latest "$CONFIG")
if [ -n "$LOG" ]; then
    "${RUN[@]}" | tee "$LOG"
else
    "${RUN[@]}"
fi
