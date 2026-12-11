#!/usr/bin/env bash
# All-assertion BMC (depth 40) for the recovery reference, one variant at a
# time. z3 4.8.12 needs about 12 GB for this query; running variants in
# parallel ended in "Unexpected EOF response from solver".
# Usage: tools/p5_6/rtl_recovery_bmc_seq.sh <out_dir> <variant>...
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}; shift
for v in "$@"; do
  d="$OUT/$v"; mkdir -p "$d"
  [ $v = good ] && rtl=rtl-ref/p5_6/aegis_recovery.v || rtl=rtl-ref/p5_6/aegis_recovery_${v}.v
  [ $v = mut_recover_ignored ] && x=-DNO_RECOVER_PORT || x=
  yosys -q -p "read_verilog -formal -DFORMAL $x $rtl rtl-ref/policy_fsm.v formal/p5_6/recovery_props.v; prep -top recovery_props; flatten; memory_map; opt_clean; write_smt2 -wires $d/full.smt2" > "$d/yosys_full_seq.log" 2>&1
  timeout 1200 yosys-smtbmc -s z3 -t 40 "$d/full.smt2" > "$d/bmc_sequential.log" 2>&1
  rm -f "$d/full.smt2"
  s=$(tr '\r' '\n' < "$d/bmc_sequential.log" | grep -ao 'Status: [A-Z]*' | tail -1 | cut -d' ' -f2)
  echo "$v bmc_sequential=${s:-NO_RESULT}" | tee -a "$OUT/summary_bmc_sequential.txt"
done
