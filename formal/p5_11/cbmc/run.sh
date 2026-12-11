#!/usr/bin/env bash
# CBMC on the unmodified firmware sources. Usage: run.sh <out-dir>
# One log per (channel, time model); a missing VERIFICATION line is NO_STATUS.
set -u
cd "$(dirname "$0")/../../.."
OUT=${1:?out dir}; [ -e "$OUT" ] && { echo "refusing to reuse $OUT"; exit 3; }
mkdir -p "$OUT"
CBMC=${CBMC:-$HOME/tools/p5_11/cbmc/root/usr/bin/cbmc}
$CBMC --version > "$OUT/cbmc_version.txt"
run() { # name chan src timeflag outer-loop
  ulimit -v ${MEM_KB:-14000000}
  local t0=$(date +%s)
  timeout ${TIMEOUT:-3600} $CBMC "$3" -I formal/p5_11/cbmc/include -I "$(dirname "$3")" -D$2 $4 \
    --32 --function main --unwind ${UNWIND:-17} --unwindset $5:$((${REQS:-2}+1)),main.0:5,wait_until.0:3 -DREQS_MAX=${REQS:-2} --unwinding-assertions \
    --bounds-check --pointer-check --signed-overflow-check --conversion-check \
    --div-by-zero-check --undefined-shift-check ${EXTRA:-} > "$OUT/$1.log" 2>&1
  local rc=$?
  local st=$(grep -o 'VERIFICATION [A-Z]*' "$OUT/$1.log" | tail -1)
  echo "$1 status=${st:-NO_STATUS} rc=$rc seconds=$(( $(date +%s)-t0 )) props=$(grep -o '[0-9]* of [0-9]* failed' "$OUT/$1.log" | tail -1)" | tee -a "$OUT/RESULTS.txt"
}
[ "${ONLY:-}" = uart ] || ( run ${NAME:-spi_ideal}  CHAN_SPI  ${SPI_SRC:-sw/aegis12_spi/main.c}  -DTIME_IDEAL main.5 ) &
[ "${ONLY:-}" = spi ] || ( run ${NAME:-uart_ideal} CHAN_UART ${UART_SRC:-sw/aegis12_uart/main.c} -DTIME_IDEAL main.6 ) &
wait
