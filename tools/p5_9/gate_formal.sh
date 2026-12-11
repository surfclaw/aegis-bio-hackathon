#!/usr/bin/env bash
# SymbiYosys runs for the hardware gate: good RTL (bmc, cover, k-induction,
# PDR; UART and SPI channel) and the D2 variants M1..M5 (bmc, expected FAIL).
# MUTS="M5" runs only the listed variants.
# Requires tools/p5_9/gate_mutants.sh to have produced build/p5_9/mut/*.
# Usage: tools/p5_9/gate_formal.sh <out_dir>
set -u
cd "$(dirname "$0")/../.."
OUT=${1:?out dir}; mkdir -p "$OUT"
run() { # name chan_file task
  sed "s#\${CHAN}#$2#" formal/p5_9/gate.sby > .p59_$1.sby
  sby -f -d "$OUT/$1" .p59_$1.sby $3 > "$OUT/$1.log" 2>&1
  rm -f .p59_$1.sby
  st=$(grep -o 'DONE ([A-Z]*' "$OUT/$1.log" | tail -1 | sed 's/DONE (//')
  asserts=$(grep -o '[0-9]* *\$check' "$OUT/$1/model/design.log" | tail -1 | grep -o '^[0-9]*')
  secs=$(grep -o 'Elapsed clock time.*' "$OUT/$1.log" | grep -o '([0-9]*)' | tr -d '()')
  echo "$1 task=$3 status=$st check_cells=${asserts:-?} seconds=${secs:-?}" | tee -a "$OUT/summary.txt"
}
if [ -z "${MUTS:-}" ]; then
for t in bmc_uart bmc_spi cover_uart cover_spi prove_uart prove_spi pdr_uart pdr_spi; do
  run good_$t rtl/p5_9/aegis_gate_chan.sv $t &
done
wait
fi
for m in ${MUTS:-M1 M2 M3 M4 M5}; do
  for t in bmc_uart bmc_spi; do run ${m}_$t build/p5_9/mut/$m/aegis_gate_chan.sv $t & done
done
wait
for d in "$OUT"/*/; do rm -rf "$d/src"; done
sort -o "$OUT/summary.txt" "$OUT/summary.txt"
