#!/usr/bin/env bash
# D2: textual negative-control variants of the hardware gate, each run
# through the D1 differential. Usage: tools/p5_9/gate_mutants.sh <out_dir>
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}; mkdir -p "$OUT"
W=build/p5_9/mut
for m in ${MUTS:-M1 M2 M3 M4 M5}; do
  rm -rf $W/$m; mkdir -p $W/$m
  cp rtl/p5_9/aegis_gate_chan.sv $W/$m/
  f=$W/$m/aegis_gate_chan.sv
  case $m in
    M1) python3 - "$f" <<'PY'
import sys; p=sys.argv[1]; t=open(p).read(); i=t.rindex(".clr_i   (recover_i)"); open(p,'w').write(t[:i]+".clr_i   (1'b0)"+t[i+20:])
PY
    ;;
    M2) python3 - "$f" <<'PY'
import sys; p=sys.argv[1]; t=open(p).read(); i=t.index(".clr_i   (recover_i)"); open(p,'w').write(t[:i]+".clr_i   (1'b0)"+t[i+20:])
PY
    ;;
    M3) sed -i 's/aegis_recovery_spi u_core/aegis_recovery_uart u_core/' $f ;;
    M4) sed -i 's/ & granted_q & ~recover_i/ \& ~recover_i/' $f ;;
    # M5 (forced grant): every decided request is granted, whatever the policy says.
    M5) sed -i 's/assign grant_o         = start & ~recover_i;/assign grant_o         = status_valid \& ~recover_i;/' $f ;;
  esac
  diff rtl/p5_9/aegis_gate_chan.sv $f > "$OUT/$m.diff"
  sed "s#rtl/p5_9/aegis_gate_chan.sv#$f#" rtl/p5_9/files.f > $W/$m/files.f
  verilator --cc --exe --build -O2 --top-module aegis_gate -DSYNTHESIS -Wno-fatal \
    -Irtl/p5_9/third_party/pavona experiments/p5_9/tb/gate_tb.cpp --Mdir $W/$m/obj -f $W/$m/files.f > "$OUT/$m.build.log" 2>&1
  python3 tools/p5_9/gate_differential.py --sim $W/$m/obj/Vaegis_gate --streams 300 --seed 0x5A00 --out "$OUT/$m.json" > "$OUT/$m.txt"
  n=$(python3 -c "import json;print(json.load(open('$OUT/$m.json'))['mismatches'])")
  echo "$m diff_lines=$(grep -c '^[<>]' "$OUT/$m.diff") mismatches=$n $([ "$n" -gt 0 ] && echo DETECTED || echo NOT_DETECTED)" | tee -a "$OUT/summary.txt"
done
