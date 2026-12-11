#!/usr/bin/env bash
# P5.6 fault-isolation regression (simulation + reference-model checks).
# Prerequisites: same as `make judge-demo`, plus `make fw12` on this tree.
# Usage: tools/p5_6/fault_isolation_demo.sh   (about 3 minutes)
set -u
cd "$(dirname "$0")/../.."
out="evidence/p5_6/fault_isolation/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$out"
row() { printf '| %s | %s | %s |\n' "$1" "$2" "$3" | tee -a "$out/SUMMARY.md"; }
echo "| check | layer | result |" | tee "$out/SUMMARY.md"
echo "|---|---|---|" | tee -a "$out/SUMMARY.md"
fail=0

./tools/lean_p56.sh > "$out/lean_p56.log" 2>&1 && ! grep -q 'error' "$out/lean_p56.log" \
  && row "Lean fail-closed worker model (13 theorems)" "specification model" PASS \
  || { row "Lean fail-closed worker model" "specification model" FAIL; fail=1; }

(cd formal/hardcaml && opam exec --switch=aegis -- dune build sim_recovery.exe) > "$out/dune.log" 2>&1
python3 tools/p5_6/stream_differential.py --streams 300 --out "$out/stream_good.json" > "$out/stream.log" 2>&1 \
  && row "300 seeded streams, list model vs Hardcaml Cyclesim" "reference FSM" PASS \
  || { row "300 seeded streams, list model vs Hardcaml Cyclesim" "reference FSM" FAIL; fail=1; }
python3 tools/p5_6/stream_differential.py --streams 100 --variant no_latch --out "$out/stream_no_latch.json" >> "$out/stream.log" 2>&1 \
  && { row "negative control: FSM without latch" "reference FSM" "NOT DETECTED"; fail=1; } \
  || row "negative control: FSM without latch" "reference FSM" "DETECTED"

python3 tools/p5_6/fail_closed.py --run-dir "$out/bio_sim" --only F01 F10 F12 F14 F16 M1_F01 > "$out/bio_sim.log" 2>&1
verdict() { grep "^$1 " "$out/bio_sim.log" | awk '{print $2}'; }
for s in F01 F10 F12 F14; do
  [ "$(verdict $s)" = PASS ] && row "$s fixed firmware" "firmware binary in bio-sim, pins" PASS \
    || { row "$s fixed firmware" "firmware binary in bio-sim, pins" FAIL; fail=1; }
done
for s in F16 M1_F01; do
  [ "$(verdict $s)" = FAIL ] && row "$s pre-fix firmware (expected to fail)" "firmware binary in bio-sim, pins" "DEFECT REPRODUCED" \
    || { row "$s pre-fix firmware" "firmware binary in bio-sim, pins" "NOT REPRODUCED"; fail=1; }
done
echo "evidence: $out"
exit $fail
