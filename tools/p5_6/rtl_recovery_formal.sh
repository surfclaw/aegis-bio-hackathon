#!/usr/bin/env bash
# Bounded model check, k-induction and cover for the P5.6 recovery reference
# and its negative-control variants (Yosys + yosys-smtbmc + z3).
# Usage: tools/p5_6/rtl_recovery_formal.sh <out_dir>
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}; mkdir -p "$OUT"
DEPTH=40; KIND=3
{ yosys -V; z3 --version; echo "bmc depth $DEPTH (all assertions); induction: A3 k=1, control k=$KIND; cover depth $DEPTH"; } > "$OUT/versions.txt"
st() { local v; v=$(status "$1"); echo "${v:-NO_RESULT}"; }
status() { tr '\r' '\n' < "$1" | grep -ao 'Status: [A-Z]*' | tail -1 | cut -d' ' -f2; }
smt() { # dir tag defines
  yosys -q -p "read_verilog -formal -DFORMAL $3 $EXTRA $RTL rtl-ref/policy_fsm.v formal/p5_6/recovery_props.v; prep -top recovery_props; flatten; memory_map; opt_clean; write_smt2 -wires $1/$2.smt2" > "$1/yosys_$2.log" 2>&1
}
run_variant() { # name rtl
  local name=$1 d="$OUT/$1"; RTL=$2; EXTRA=${3:-}; mkdir -p "$d"
  smt "$d" full "" && smt "$d" a3 "-DA3_ONLY" && smt "$d" control "-DCONTROL_ONLY" \
    || { echo "$name YOSYS_ERROR"; return; }
  timeout 1200 yosys-smtbmc -s z3 --presat -t $DEPTH "$d/full.smt2" > "$d/bmc.log" 2>&1
  timeout 900 yosys-smtbmc -s z3 -t $DEPTH "$d/control.smt2" > "$d/bmc_control.log" 2>&1
  timeout 900 yosys-smtbmc -s z3 -i -t 1 "$d/a3.smt2" > "$d/induction_a3.log" 2>&1
  timeout 900 yosys-smtbmc -s z3 -i -t $KIND "$d/control.smt2" > "$d/induction_control.log" 2>&1
  timeout 900 yosys-smtbmc -s z3 -c -t $DEPTH "$d/control.smt2" > "$d/cover.log" 2>&1
  rm -f "$d"/*.smt2
  echo "$name bmc=$(st $d/bmc.log)" "bmc_control=$(st $d/bmc_control.log)" \
       "induction_a3=$(st $d/induction_a3.log)" \
       "induction_control=$(st $d/induction_control.log)" \
       "covers_reached=$(tr '\r' '\n' < $d/cover.log | grep -ac 'Reached cover statement')/6"
}
{
[ -n "${SKIP_GOOD:-}" ] || run_variant good rtl-ref/p5_6/aegis_recovery.v
for m in ${VARIANTS-no_latch fault_ready recover_ignored dec_ready}; do
  [ $m = recover_ignored ] && x=-DNO_RECOVER_PORT || x=
  run_variant mut_$m rtl-ref/p5_6/aegis_recovery_mut_$m.v $x
done
} | tee -a "$OUT/summary.txt"
