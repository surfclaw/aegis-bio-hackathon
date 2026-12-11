#!/usr/bin/env bash
# P5.13: Verilator line + toggle coverage of rtl/p5_9 (aegis_gate) under the
# P5.12 targeted gate tests (tools/p5_12/gate_targeted.py). Simulation only.
# Usage: gate_coverage.sh OUTDIR
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
S=${CAD_SUITE:-$HOME/tools/p5_9/oss-cad-suite}; export PATH="$S/bin:$PATH"
unset PYTHONHOME PYTHONPATH PYTHONEXECUTABLE
OUT=$1; mkdir -p "$OUT/cov"; OUT=$(cd "$OUT" && pwd)
cd "$OUT"
verilator --version > verilator_version.txt
sed -e 's/^  return 0;$/  cov_write(); return 0;/' -e 's/^int main(/void cov_write();\nint main(/' \
  "$ROOT/experiments/p5_12/mcy/tb/gate_tb_rst.cpp" > gate_tb_cov.cpp
[ "$(grep -c cov_write gate_tb_cov.cpp)" = 2 ] || { echo HARNESS_EDIT_FAILED; exit 1; }
verilator --cc --exe --build -O1 --coverage-line --coverage-toggle -DSYNTHESIS --top-module aegis_gate -Wno-fatal \
  -I"$ROOT/rtl/p5_9/third_party/pavona" $(sed "s#^rtl/p5_9/#$ROOT/rtl/p5_9/#" "$ROOT/rtl/p5_9/files.f") \
  "$OUT/gate_tb_cov.cpp" "$ROOT/experiments/p5_13/coverage/cov_write.cpp" \
  --Mdir obj > build.log 2>&1 || { echo BUILD_FAILED; tail -5 build.log; exit 1; }
printf '#!/bin/bash\nCOV_DIR="%s/cov" exec "%s/obj/Vaegis_gate"\n' "$OUT" "$OUT" > sim.sh; chmod +x sim.sh
python3 "$ROOT/tools/p5_12/gate_targeted.py" --sim "$OUT/sim.sh" --out targeted.json > targeted.txt 2>&1
echo "targeted: $(tail -1 targeted.txt | cut -c1-160)"
echo "coverage files: $(ls cov | wc -l)"
verilator_coverage --write merged.dat cov/*.dat > merge.log 2>&1
verilator_coverage --annotate annotated --annotate-min 1 merged.dat > summary.txt 2>&1
cat summary.txt
