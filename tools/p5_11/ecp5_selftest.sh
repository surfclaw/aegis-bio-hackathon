#!/usr/bin/env bash
# ECP5 self-test wrapper: RTL simulation, negative controls, synthesis,
# place and route, bitstream, simulation of the synthesised netlist.
# Device LFE5U-25F CABGA256, no pin locations (no board selected).
# Usage: tools/p5_11/ecp5_selftest.sh <out_dir>   (needs the OSS CAD Suite on PATH)
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}; [ -e "$OUT" ] && { echo "refusing to reuse $OUT"; exit 3; }
mkdir -p "$OUT"; W=build/p5_11/ecp5/$(basename "$OUT"); rm -rf "$W"; mkdir -p "$W"
# Expected values. Counts are derived by hand from the script in the wrapper
# (v1: 2 faults, 32 results, 22 grants). v2 script: 2 / 30 / 24, see EXPERIMENT_FROZEN.md;
# the signature and the v2 result count are what the RTL simulation gave.
SIG=${SIG:-64e52de1664ed40f}; CNT=${CNT:-021e18}
P="-GExpSig=64'h$SIG -GExpCounts=24'h$CNT"
sim() { # name files.f
  verilator --cc --exe --build -O2 --top-module aegis_gate_selftest -DSYNTHESIS -Wno-fatal --public-flat-rw $P \
    -Irtl/p5_9/third_party/pavona fpga/p5_11/selftest_tb.cpp --Mdir "$W/$1" -f "$2" fpga/p5_11/aegis_gate_selftest.sv > "$OUT/$1.build.log" 2>&1
  echo "$1 $("$W/$1/Vaegis_gate_selftest" 2>&1)" | tee -a "$OUT/sim.txt"
}
sim rtl rtl/p5_9/files.f
MUTS="M1 M2 M3 M4 M5" tools/p5_9/gate_mutants.sh "$W/mutlogs" > /dev/null 2>&1   # only to regenerate build/p5_9/mut/*
for m in M1 M2 M3 M4 M5; do sim $m build/p5_9/mut/$m/files.f; done

yosys -l "$OUT/yosys.log" -q -p "read_slang -DSYNTHESIS -I rtl/p5_9/third_party/pavona --top aegis_gate_selftest $P -f rtl/p5_9/files.f fpga/p5_11/aegis_gate_selftest.sv; synth_ecp5 -top aegis_gate_selftest -json $W/selftest.json; write_verilog -noattr $OUT/selftest_ecp5.v; tee -o $OUT/stat.txt stat"
echo "synth_rc=$?" | tee "$OUT/status.txt"
nextpnr-ecp5 --25k --package CABGA256 --speed 6 --json "$W/selftest.json" --lpf fpga/p5_11/selftest.lpf \
  --lpf-allow-unconstrained --seed 1 --textcfg "$W/selftest.config" --report "$OUT/report.json" --log "$OUT/nextpnr.log" -q
echo "pnr_rc=$?" | tee -a "$OUT/status.txt"
ecppack --compress "$W/selftest.config" "$OUT/selftest.bit" > "$OUT/ecppack.log" 2>&1
echo "ecppack_rc=$?" | tee -a "$OUT/status.txt"

# synthesised netlist with the Yosys ECP5 cell models
CELLS=$(yosys-config --datdir)/ecp5/cells_sim.v
iverilog -g2012 -I "$(dirname "$CELLS")" -o "$W/net.vvp" -s selftest_net_tb fpga/p5_11/selftest_net_tb.v "$OUT/selftest_ecp5.v" "$CELLS" > "$OUT/netlist_sim.build.log" 2>&1
echo "netlist $(vvp -n "$W/net.vvp" 2>&1 | grep SELFTEST)" | tee -a "$OUT/sim.txt"
sha256sum "$OUT/selftest.bit" "$OUT/selftest_ecp5.v" | tee "$OUT/SHA256.txt"
