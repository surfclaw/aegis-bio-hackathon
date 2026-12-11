#!/usr/bin/env bash
# P5.12: run the directed gate tests with the Pavona SVA compiled in
# (Verilator --assert --timing -UVERILATOR, no SYNTHESIS; build option of P5.11).
# Usage: pavona_assert_run.sh OUTDIR [SED_EXPR FILE]
#   With SED_EXPR/FILE, a copy of the Pavona FILE is edited first (liveness control);
#   the files under rtl/ are never touched.
# Prints the number of failures per assertion name.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
S=${CAD_SUITE:-$HOME/tools/p5_9/oss-cad-suite}; export PATH="$S/bin:$PATH"
unset PYTHONHOME PYTHONPATH PYTHONEXECUTABLE
OUT=$1; mkdir -p "$OUT/src"; OUT=$(cd "$OUT" && pwd)
cp -r "$ROOT/rtl/p5_9/." "$OUT/src/"
if [ $# -ge 3 ]; then
  f="$OUT/src/third_party/pavona/$3"; cp "$f" "$f.orig"; sed -i -E "$2" "$f"
  diff "$f.orig" "$f" > "$OUT/control.diff"; [ -s "$OUT/control.diff" ] || { echo "control edit changed nothing"; exit 2; }
fi
cd "$OUT"
verilator --cc --exe --build -O1 --assert --timing -UVERILATOR --top-module aegis_gate -Wno-fatal \
  -Isrc/third_party/pavona $(sed 's#^rtl/p5_9/#src/#' "$ROOT/rtl/p5_9/files.f") \
  "$ROOT/experiments/p5_12/mcy/tb/gate_tb_rst.cpp" --Mdir obj > build.log 2>&1 || { echo "BUILD_FAILED"; exit 1; }
# Assertion messages share stdout with the harness lines; split them.
printf '#!/bin/bash\n"%s/obj/Vaegis_gate" +verilator+error+limit+100000000 | tee >(grep -v "^[0-9]" >> "%s/assert_raw.log") | grep --line-buffered "^[0-9]"\n' "$OUT" "$OUT" > sim.sh
chmod +x sim.sh; : > assert_raw.log
python3 "$ROOT/tools/p5_12/gate_targeted.py" --sim "$OUT/sim.sh" --out targeted.json > targeted.txt 2>&1
echo "targeted: $(tail -1 targeted.txt | cut -c1-200)"
sleep 1
grep -o 'Assertion failed in [^:]*' assert_raw.log | sed -E 's/.*\.([A-Za-z0-9_]+)$/\1/' | sort | uniq -c > assert_counts.txt
echo "assertion_failures=$(grep -c 'Assertion failed' assert_raw.log)"; cat assert_counts.txt
