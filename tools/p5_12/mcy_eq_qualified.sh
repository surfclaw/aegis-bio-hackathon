#!/usr/bin/env bash
# P5.12: ABC PDR miter of one MCY mutation against the unmutated design with
# qualifier-masked outputs (experiments/p5_12/mcy/eq_top_qualified.sv).
# Usage: tools/p5_12/mcy_eq_qualified.sh OUTDIR ID   -> prints "ID PASS|FAIL|TIMEOUT|ERROR"
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
S=${CAD_SUITE:-$HOME/tools/p5_9/oss-cad-suite}; export PATH="$S/bin:$PATH"
DB="$ROOT/experiments/p5_11/mcy/gate/database"
d="$1/m$2"; mkdir -p "$d"; cd "$d"
echo "1 $(sed -n "${2}p" "$DB/mutations.txt")" > input.txt
bash "$S/share/mcy/scripts/create_mutated.sh" -c -o mutated.il -d "$DB/design.il" > create.log 2>&1 || { echo "$2 ERROR create"; exit 0; }
cp "$ROOT/experiments/p5_12/mcy/eq_top_qualified.sv" eq_top.sv
printf '[options]\nmode prove\ntimeout %s\n[engines]\nabc pdr\n[script]\nread_rtlil mutated.il\nread_verilog -sv -formal eq_top.sv\nprep -top eq_top\nflatten\nasync2sync\n[files]\nmutated.il\neq_top.sv\n' "${EQ_TIMEOUT:-300}" > eq.sby
sby -f eq.sby > sby.log 2>&1
echo "$2 $(grep -oE 'DONE \([A-Z]+' sby.log | tail -1 | cut -c7-)"
