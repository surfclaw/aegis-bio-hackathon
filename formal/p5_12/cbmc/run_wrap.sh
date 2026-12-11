#!/usr/bin/env bash
# CBMC with the P5.12 wrapping-clock model (include_wrap/bio.h).
# Usage: run_wrap.sh <out-dir> <name> <CHAN_SPI|CHAN_UART> <source>
set -u
cd "$(dirname "$0")/../../.."
OUT=${1:?}; NAME=${2:?}; CHAN=${3:?}; SRC=${4:?}
[ -e "$OUT" ] && { echo "refusing to reuse $OUT"; exit 3; }
mkdir -p "$OUT"
CBMC=${CBMC:-$HOME/tools/p5_11/cbmc/root/usr/bin/cbmc}
$CBMC --version > "$OUT/cbmc_version.txt"
[ $CHAN = CHAN_SPI ] && LOOP=main.5 || LOOP=main.6
ulimit -v 14000000
t0=$(date +%s)
timeout ${TIMEOUT:-4500} $CBMC "$SRC" -I formal/p5_12/cbmc/include_wrap -I "$(dirname "$SRC")" -D$CHAN -DTIME_WRAP30 \
  --32 --function main --unwind 17 --unwindset $LOOP:3,main.0:5,wait_until.0:3 -DREQS_MAX=2 --unwinding-assertions \
  --bounds-check --pointer-check --signed-overflow-check --conversion-check \
  --div-by-zero-check --undefined-shift-check > "$OUT/$NAME.log" 2>&1
rc=$?
st=$(grep -o 'VERIFICATION [A-Z]*' "$OUT/$NAME.log" | tail -1)
echo "$NAME status=${st:-NO_STATUS} rc=$rc seconds=$(( $(date +%s)-t0 )) props=$(grep -o '[0-9]* of [0-9]* failed' "$OUT/$NAME.log" | tail -1)" | tee -a "$OUT/RESULTS.txt"
