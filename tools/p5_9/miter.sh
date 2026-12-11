#!/usr/bin/env bash
# Usage: tools/p5_9/miter.sh <out_dir> <netlist.v> <yosys cell-library command> [task]
# RTL_F=<file list> replaces the RTL side (negative control with a variant).
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?}; NET=$(realpath "${2:?}"); CELLS=${3:?}; mkdir -p "$OUT"
RTL=$(sed "s#^#$PWD/#" ${RTL_F:-rtl/p5_9/files.f} | tr "\n" " ")
for t in ${4:-bmc}; do
  sed -e "s#\${ROOT}#$PWD#g" -e "s#\${RTL}#$RTL#" -e "s#\${NETLIST}#$NET#" -e "s#\${CELLS}#$CELLS#" formal/p5_9/miter.sby > .p59_miter_$$_$t.sby
  sby -f -d "$OUT/$t" .p59_miter_$$_$t.sby $t > "$OUT/$t.log" 2>&1
  rm -f .p59_miter_$$_$t.sby
  echo "$t: $(tail -1 "$OUT/$t.log" | sed 's/.*DONE/DONE/')"
done
