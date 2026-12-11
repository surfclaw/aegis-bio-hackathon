#!/usr/bin/env bash
# P5.13: native ASan/UBSan build of the worker sources of TREE and the P5.12
# C/RTL common-contract comparison (bounded testing, not refinement).
# Needs the P5.12 gate simulator build/p5_12/c_rtl/obj/Vaegis_gate.
# usage: c_rtl_candidate.sh TREE OUTDIR [STREAMS]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; T="$(cd "$1" && pwd)"; B="$2"; N="${3:-2000}"; mkdir -p "$B"
CF="-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -I $ROOT/formal/p5_12/c_rtl/include"
gcc $CF -I "$T/sw/aegis12_uart" "$T/sw/aegis12_uart/main.c" -o "$B/uart" 2> "$B/build.log"
gcc $CF -DCHAN_SPI -I "$T/sw/aegis12_spi" "$T/sw/aegis12_spi/main.c" -o "$B/spi" 2>> "$B/build.log"
sha256sum "$T/sw/aegis12_uart/main.c" "$T/sw/aegis12_spi/main.c" > "$B/sources.sha256"
python3 "$ROOT/tools/p5_12/c_rtl_differential.py" --sim "$ROOT/build/p5_12/c_rtl/obj/Vaegis_gate" \
  --fw-uart "$B/uart" --fw-spi "$B/spi" --streams "$N" --out "$B/result.json"
