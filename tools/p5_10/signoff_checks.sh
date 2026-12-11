#!/usr/bin/env bash
# Multi-corner STA, antenna, reset-path and power reports on an ORFS result.
# Usage: tools/p5_10/signoff_checks.sh <asic_work_dir> <out_dir(new)>
set -u
cd "$(dirname "$0")/../.."
W=$(cd "$1" && pwd); OUT=$2
[ -e "$OUT" ] && { echo "refusing to reuse $OUT"; exit 3; }
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
IMG=${ORFS_IMAGE:-mirror.gcr.io/openroad/orfs@sha256:f9aecc32b6c4557b4744998ac249704057c9962327a0437b569736573cb001a3}
R=/work/results/ihp-sg13g2/aegis_gate/base
L=/OpenROAD-flow-scripts/flow/platforms/ihp-sg13g2/lib
for c in typ_1p20V_25C slow_1p08V_125C fast_1p32V_m40C; do
  docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e CORNER=$c -e ODB=$R/6_final.odb \
    -e SPEF=$R/6_final.spef -e SDC=$R/6_final.sdc -e LIB=$L/sg13g2_stdcell_$c.lib \
    -v "$PWD":/aegis:ro -v "$W":/work:ro "$IMG" bash -lc \
    "cd /OpenROAD-flow-scripts && source ./env.sh >/dev/null && openroad -exit -no_splash /aegis/asic/p5_10/signoff_checks.tcl" > "$OUT/$c.log" 2>&1
  echo "corner=$c rc=$? done=$(grep -c CHECKS_DONE "$OUT/$c.log")" | tee -a "$OUT/summary.txt"
done
