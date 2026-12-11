#!/usr/bin/env bash
# Builds formal/AEGIS_P5.lean = frozen v1.1 definitions (extracted verbatim from
# formal/AEGIS_Policy.lean) + P5 theorems (formal/AEGIS_P5_body.lean), then checks it.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.elan/bin:$PATH"
out=build/lean_p5; mkdir -p "$out"
sed -n '/^namespace AegisBio/,/^\/-! ### Rejection/p' formal/AEGIS_Policy.lean | sed '$d' > "$out/defs.lean"
cat "$out/defs.lean" formal/AEGIS_P5_body.lean > "$out/AEGIS_P5.lean"
if grep -nE '\b(sorry|admit)\b' formal/AEGIS_P5_body.lean; then echo "FAIL: sorry/admit present"; exit 1; fi
lean "$out/AEGIS_P5.lean"
