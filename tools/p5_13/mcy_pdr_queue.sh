#!/usr/bin/env bash
# P5.13: bounded qualified-output PDR (tools/p5_12/mcy_eq_qualified.sh) for
# survivor 9 and the 22 unclassified mutations. One line per ID in OUT/results.txt.
# Usage: mcy_pdr_queue.sh OUT TIMEOUT_S ID [ID...]
OUT=$1; T=$2; shift 2; mkdir -p "$OUT"
for id in "$@"; do
  s=$(date +%s)
  r=$(EQ_TIMEOUT=$T bash "$(dirname "$0")/../p5_12/mcy_eq_qualified.sh" "$OUT" "$id")
  echo "$r timeout=${T}s wall=$(( $(date +%s) - s ))s" >> "$OUT/results.txt"
done
