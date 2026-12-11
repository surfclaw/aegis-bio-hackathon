#!/usr/bin/env bash
# P5.12: structural sequential equivalence of an MCY mutation against the
# unmutated design (Yosys equiv_make / equiv_simple / equiv_induct).
# A mutation counts as proven equivalent only when 0 $equiv cells are unproven;
# with any unproven cell the remaining "proven" cells mean nothing.
# Usage: tools/p5_12/mcy_equiv.sh OUTDIR ID [ID...]   (ID 1 = unmutated control)
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
S=${CAD_SUITE:-$HOME/tools/p5_9/oss-cad-suite}; export PATH="$S/bin:$PATH"
DB="$ROOT/experiments/p5_11/mcy/gate/database"
OUT=$1; shift; mkdir -p "$OUT"
for id in "$@"; do
  d="$OUT/m$id"; mkdir -p "$d"
  ( cd "$d"
    echo "1 $(sed -n "${id}p" "$DB/mutations.txt")" > input.txt
    bash "$S/share/mcy/scripts/create_mutated.sh" -o mutated.il -d "$DB/design.il" > create.log 2>&1 || { echo "$id ERROR create"; exit 0; }
    printf 'read_rtlil %s\nrename aegis_gate gold\nread_rtlil mutated.il\nrename aegis_gate gate\nasync2sync\nequiv_make gold gate eq\nhierarchy -top eq\nflatten\nequiv_simple -seq 1\nequiv_induct -seq 1\nequiv_status\n' "$DB/design.il" > eq.ys
    timeout ${EQ_TIMEOUT:-600} yosys -q -l eq.log eq.ys > /dev/null 2>&1; rc=$?
    line=$(grep -E 'Of those cells' eq.log | tail -1)
    if [ $rc -eq 124 ]; then echo "$id TIMEOUT"
    elif [ -z "$line" ]; then echo "$id ERROR rc=$rc $(grep -iE '^ERROR' eq.log | head -1)"
    elif echo "$line" | grep -q ' 0 are unproven'; then echo "$id PROVEN_EQUIVALENT $line"
    else echo "$id NOT_PROVEN $line"; fi )
done
