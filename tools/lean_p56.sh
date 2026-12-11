#!/usr/bin/env bash
# Builds build/lean_p56/AEGIS_P56.lean = frozen v1.1 definitions + unchanged P5
# theorem body + P5.6 fail-closed worker model, then checks it with Lean.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.elan/bin:$PATH"
out=build/lean_p56; mkdir -p "$out"
sed -n '/^namespace AegisBio/,/^\/-! ### Rejection/p' formal/AEGIS_Policy.lean | sed '$d' > "$out/defs.lean"
sed -n '/^\/-! ### Rejection/,/^end AegisBio/p' formal/AEGIS_Policy.lean | grep -n 'rejects_bad_magic' >/dev/null
sed -n '/^theorem rejects_bad_magic/,/^$/p' formal/AEGIS_Policy.lean > "$out/bad_magic.lean"
cat "$out/defs.lean" "$out/bad_magic.lean" formal/AEGIS_P5_body.lean formal/AEGIS_P56_body.lean > "$out/AEGIS_P56.lean"
if grep -nE '\b(sorry|admit|axiom)\b' formal/AEGIS_P56_body.lean | grep -v '#print axioms'; then
  echo "FAIL: sorry/admit/axiom present"; exit 1
fi
lean "$out/AEGIS_P56.lean"
