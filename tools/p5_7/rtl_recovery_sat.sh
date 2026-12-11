#!/usr/bin/env bash
# All-assertion bounded check (depth 40) of the P5.6 recovery reference and
# its four negative-control variants with the Yosys built-in SAT pass
# (MiniSAT) instead of z3. Same RTL, same formal/p5_6/recovery_props.v,
# same depth; cover statements are removed because the pass cannot import
# them. Bounded, reference RTL only.
# Usage: tools/p5_7/rtl_recovery_sat.sh <out_dir>
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}; mkdir -p "$OUT"
yosys -V > "$OUT/versions.txt"
for v in good mut_no_latch mut_fault_ready mut_recover_ignored mut_dec_ready; do
  [ $v = good ] && rtl=rtl-ref/p5_6/aegis_recovery.v || rtl=rtl-ref/p5_6/aegis_recovery_${v}.v
  [ $v = mut_recover_ignored ] && x=-DNO_RECOVER_PORT || x=
  s=$(date +%s.%N)
  timeout 600 yosys -p "read_verilog -formal -DFORMAL $x $rtl rtl-ref/policy_fsm.v formal/p5_6/recovery_props.v; prep -top recovery_props; flatten; memory_map; chformal -cover -remove; opt_clean; sat -seq 40 -prove-asserts -set-assumes -show-inputs -show-outputs" > "$OUT/$v.log" 2>&1
  rc=$?
  r=$(grep -ao 'SAT proof finished - .*' "$OUT/$v.log" | tail -1)
  printf '%s exit=%s seconds=%.1f result=%s\n' "$v" "$rc" "$(echo "$(date +%s.%N) - $s" | bc)" "${r:-NO_RESULT}" | tee -a "$OUT/summary.txt"
done
