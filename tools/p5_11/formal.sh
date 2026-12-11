#!/usr/bin/env bash
# One SymbiYosys task in a fresh, never-reused directory.
# Usage: tools/p5_11/formal.sh <run-id> <task> [DEF=SYNTHESIS|YOSYS] [CHAN=<aegis_gate_chan.sv>] [TOP=<aegis_gate.sv>] [SBY=<task file>] [TIMEOUT=secs]
# Output: evidence/p5_11/formal/<run-id>/<task>/ (sby dir) and <task>.result
# The result line is taken from sby's own "DONE (...)" line and its exit code;
# a missing DONE line is reported as NO_STATUS, never as PASS.
set -u
cd "$(dirname "$0")/../.."
RUN=${1:?run id}; TASK=${2:?task}; shift 2
DEF=SYNTHESIS; CHAN=rtl/p5_9/aegis_gate_chan.sv; TIMEOUT=3600; SBY=formal/p5_10/full.sby; TOP=rtl/p5_9/aegis_gate.sv
for kv in "$@"; do eval "$kv"; done
OUT=evidence/p5_11/formal/$RUN
D=$OUT/$TASK
[ -e "$D" ] || [ -e "$D.result" ] && { echo "refusing to reuse $D"; exit 3; }
mkdir -p "$OUT"
SRC="prim_util_pkg.sv prim_mubi_pkg.sv prim_count_pkg.sv prim_flop.sv prim_buf.sv prim_flop_2sync.sv prim_rst_sync.sv prim_count.sv prim_fifo_sync_cnt.sv prim_fifo_sync.sv aegis_recovery_uart.v aegis_recovery_spi.v aegis_gate_chan.sv aegis_gate.sv policy_fsm.v"
S=$(mktemp -p . .p511_XXXXXX.sby)
sed -e "s#\${CHAN}#$CHAN#" -e "s#\${DEF}#$DEF#g" -e "s#\${TOP}#$TOP#" -e "s#\${SRC}#$SRC#" -e "s#\${TIMEOUT}#$TIMEOUT#" "$SBY" > "$S"
sby -d "$D" "$S" "$TASK" > "$D.log" 2>&1; rc=$?
rm -f "$S"
st=$(grep -o 'DONE ([A-Z]*' "$D.log" | tail -1 | sed 's/DONE (//')
checks=$(grep -o '[0-9]* *\$check' "$D/model/design.log" 2>/dev/null | tail -1 | grep -o '^[0-9]*')
secs=$(grep -o 'Elapsed clock time.*' "$D.log" | grep -o '([0-9]*)' | tr -d '()')
echo "task=$TASK def=$DEF chan=$CHAN top=$TOP sby=$(basename $SBY) status=${st:-NO_STATUS} sby_rc=$rc check_cells=${checks:-?} seconds=${secs:-?}" | tee "$D.result"
grep -c . "$D/model/design.log" >/dev/null 2>&1 && grep -A12 'Number of cells' "$D/model/design.log" | grep -i 'check\|assert\|cover\|assume' > "$D.cells" 2>/dev/null
rm -rf "$D/src" "$D/model"/*.il "$D/model"/*.smt2 "$D/model"/*.aig "$D/model"/*.ys "$D"/status.sqlite*
chmod -R a-w "$D" "$D.log" "$D.result"
