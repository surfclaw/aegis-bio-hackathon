#!/usr/bin/env bash
# P5.12: run the directed gate tests on MCY mutations of the P5.11 campaign.
# Usage: tools/p5_12/mcy_targeted.sh OUTDIR ID [ID...]   (ID 1 = unmutated control)
# Reuses the frozen P5.11 mutation database; nothing in it is regenerated.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
S=${CAD_SUITE:-$HOME/tools/p5_9/oss-cad-suite}
DB="$ROOT/experiments/p5_11/mcy/gate/database"
OUT=$1; shift; mkdir -p "$OUT"
for id in "$@"; do
  d="$OUT/m$id"; mkdir -p "$d"
  ( cd "$d"
    echo "1 $(sed -n "${id}p" "$DB/mutations.txt")" > input.txt
    PATH="$S/bin:$PATH" bash "$S/share/mcy/scripts/create_mutated.sh" -d "$DB/design.il" > create.log 2>&1 || { echo "$id ERROR create"; exit 0; }
    PATH="$S/bin:$PATH" verilator --cc --exe --build -O1 --top-module aegis_gate -Wno-fatal \
      "$ROOT/experiments/p5_12/mcy/tb/gate_tb_rst.cpp" --Mdir obj mutated.v > build.log 2>&1 || { echo "$id ERROR build"; exit 0; }
    python3 "$ROOT/tools/p5_12/gate_targeted.py" --sim obj/Vaegis_gate --out targeted.json ${TARGETED_ARGS:-} > targeted.txt 2>&1
    echo "$id rc=$? $(tail -1 targeted.txt)"
    rm -rf obj ) 
done
