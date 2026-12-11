#!/usr/bin/env bash
# ECP5 block-level flow for aegis_gate: synthesis, place and route, timing,
# bitstream. Device LFE5U-85F CABGA756 (the ECP5 package with enough I/O for
# the unwrapped 318 port bits). Usage: tools/p5_9/ecp5.sh <out_dir>
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}; mkdir -p "$OUT"
yosys -l "$OUT/yosys.log" -q -p "read_slang -DSYNTHESIS -I rtl/p5_9/third_party/pavona --top aegis_gate -f rtl/p5_9/files.f; synth_ecp5 -top aegis_gate -json $OUT/aegis_gate.json; write_verilog -noattr $OUT/aegis_gate_ecp5.v; tee -o $OUT/stat.txt stat"
echo "synth_rc=$?" | tee "$OUT/status.txt"
nextpnr-ecp5 --85k --package CABGA756 --speed 6 --json "$OUT/aegis_gate.json" --lpf fpga/p5_9/aegis_gate.lpf \
  --lpf-allow-unconstrained --seed 1 --textcfg "$OUT/aegis_gate.config" --report "$OUT/report.json" \
  --log "$OUT/nextpnr.log" -q
echo "pnr_rc=$?" | tee -a "$OUT/status.txt"
ecppack --compress "$OUT/aegis_gate.config" "$OUT/aegis_gate.bit" > "$OUT/ecppack.log" 2>&1
echo "ecppack_rc=$?" | tee -a "$OUT/status.txt"
