#!/usr/bin/env bash
# EQY logic equivalence: RTL vs netlist. Usage:
#   tools/p5_9/lec.sh <out_dir> <netlist.v> <yosys cell-library command>
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?}; NET=${2:?}; CELLS=${3:?}
mkdir -p "$(dirname "$OUT")"
sed -e "s#\${NETLIST}#$NET#" -e "s#\${CELLS}#$CELLS#" formal/p5_9/lec.eqy > .p59_lec.eqy
eqy -f -d "$OUT" .p59_lec.eqy > "$OUT.log" 2>&1; rc=$?
rm -f .p59_lec.eqy
tail -4 "$OUT.log"; echo "eqy_rc=$rc"
