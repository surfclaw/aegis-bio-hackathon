#!/usr/bin/env bash
# One metal-fill attempt on the P5.9 routed database.
# Usage: tools/p5_10/fill_attempt.sh <attempt-id> <fill.json>
# Copies the P5.9 ORFS work directory, removes stage-6 outputs, reruns
# fill + final report + DRC with the given fill config. Refuses to reuse an
# existing attempt directory.
set -u
cd "$(dirname "$0")/../.."
A=build/p5_11/asic_$1; F=$2
[ -e "$A" ] && { echo "attempt dir exists: $A"; exit 3; }
mkdir -p "$A" && cp -a build/p5_9/asic/. "$A"/
rm -f "$A"/results/*/*/base/6_* "$A"/logs/*/*/base/6_* "$A"/reports/*/*/base/6_*
cp "$F" "$A/fill_used.json"
shift 2
tools/p5_9/asic.sh "$A" FILL_CONFIG=/work/fill_used.json ${*:-finish drc} > "$A.out" 2>&1
echo "RC=$?" >> "$A.out"
echo "attempt=$(basename $A) drc_count=$(cat "$A"/reports/*/*/base/6_drc_count.rpt 2>/dev/null) $(tail -1 "$A.out")"
