#!/usr/bin/env bash
# AEGIS-BIO RTL formal (bounded) proofs for policy reference FSMs.
# Usage: tools/rtl_formal.sh [rtl_file] [out_subdir]
# Default: rtl-ref/policy_fsm.v -> evidence/p2/rtl_formal
#          rtl-ref/aegis_policy_hardcaml.v -> evidence/p2/rtl_formal_hardcaml
# Scope: combinational (depth-1) universal proofs over the 3-word header plus
# concrete accept/reject vectors. Does NOT verify Baochip silicon or firmware.
set -u
cd "$(dirname "$0")/.."
RTL=${1:-rtl-ref/policy_fsm.v}
OUT=${2:-evidence/p2/rtl_formal}
mkdir -p "$OUT"
TOP=${3:-$(basename "$RTL" .v)}
P="read_verilog $RTL; hierarchy -top $TOP; proc; sat"

run() { # name extra_args...
  local name=$1; shift
  { echo "# yosys: $P $*"; yosys -p "$P $*" 2>&1 | grep -E "SAT proof finished|ERROR|error"; } > "$OUT/$name.log"
  echo "$name: $(tail -1 "$OUT/$name.log")"
}

for v in viol_len viol_timeout viol_proto viol_endpoint viol_code; do
  run "prove_$v" "-verify -prove $v 0"
done

run pos_uart    "-set w0 32'hA5100000 -set w1 32'h11010008 -set w2 32'hF4240 -prove pin_en 1"
run pos_spi     "-set w0 32'hA5311000 -set w1 32'h11010008 -set w2 32'hF4240 -prove pin_en 1"
run pos_ping    "-set w0 32'hA5200000 -set w1 32'h11010000 -set w2 32'hF4240 -prove pin_en 1"
run neg_magic   "-set w0 32'hA4100000 -set w1 32'h11010008 -set w2 32'hF4240 -prove status 8'd1"
run neg_opcode  "-set w0 32'hA5F00000 -set w1 32'h11010008 -set w2 32'hF4240 -prove status 8'd2"
run neg_len17   "-set w0 32'hA5311000 -set w1 32'h11010011 -set w2 32'hF4240 -prove status 8'd5"
run neg_timeout "-set w0 32'hA5100000 -set w1 32'h11010008 -set w2 32'h989680 -prove status 8'd6"
