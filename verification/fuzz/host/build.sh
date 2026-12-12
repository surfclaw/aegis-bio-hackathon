#!/usr/bin/env bash
# Build host-harness fuzz binaries for the champion firmwares (+ mutants as
# negative controls). gcc only; ASan+UBSan enabled. Host model, not BaoChip.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=../..
OUT=../../build/p5_17/fuzz
mkdir -p "$OUT"
CFLAGS="-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -std=c11 -Wall"

build() {
  local name=$1 srcdir=$2; shift 2
  local defs=("$@")
  gcc $CFLAGS -I. -I"$srcdir" -I../../sw/include "${defs[@]}" -Dmain=fw_entry -c "$srcdir/main.c" -o "$OUT/$name.fw.o" 2>&1
  gcc $CFLAGS -I. -I"$srcdir" -I../../sw/include "${defs[@]}" -c fuzz_main.c -o "$OUT/$name.drv.o" 2>&1
  gcc $CFLAGS -I. -I"$srcdir" -I../../sw/include "${defs[@]}" -c bio_host.c -o "$OUT/$name.sim.o" 2>&1
  gcc $CFLAGS "$OUT/$name.fw.o" "$OUT/$name.drv.o" "$OUT/$name.sim.o" -o "$OUT/$name" 2>&1
}

# v1.1 UART: pins TX20 RX19 RDY18 DON17, result bank 0, xfer op 1
build fuzz_v11uart ../../sw/aegis_uart -DVAR_RESULT_BANK=0 -DVAR_RX_PIN=19 -DVAR_TX_PIN=20 -DVAR_RDY_PIN=18 '-DVAR_AUTH_MASK=((1u<<20)|(1u<<18)|(1u<<17))' -DVAR_OP_XFER=1
# v1.1 SPI: SCK21 MOSI22 MISO23 CS24 RDY18 DON17, result bank 0, xfer op 3
build fuzz_v11spi ../../sw/aegis_spi -DVAR_RESULT_BANK=0 -DVAR_RX_PIN=23 -DVAR_TX_PIN=21 -DVAR_RDY_PIN=18 '-DVAR_AUTH_MASK=((1u<<21)|(1u<<22)|(1u<<24)|(1u<<18)|(1u<<17))' -DVAR_OP_SPI=1
# v1.2 UART: result bank 2, cancel pin 16, xfer op 1
build fuzz_v12uart ../../sw/aegis12_uart -DVAR_RESULT_BANK=2 -DVAR_CANCEL_PIN=29 -DVAR_RX_PIN=19 -DVAR_TX_PIN=20 -DVAR_RDY_PIN=18 '-DVAR_AUTH_MASK=((1u<<20)|(1u<<18)|(1u<<17))' -DVAR_OP_XFER=1 -DVAR_CANCEL_PIN=29
# v1.2 SPI: result bank 2
build fuzz_v12spi ../../sw/aegis12_spi -DVAR_RESULT_BANK=3 -DVAR_CANCEL_PIN=30 -DVAR_REQ_BANK=1 -DVAR_RX_PIN=23 -DVAR_TX_PIN=21 -DVAR_RDY_PIN=26 '-DVAR_AUTH_MASK=((1u<<21)|(1u<<22)|(1u<<24)|(1u<<26)|(1u<<27))' -DVAR_OP_SPI=1 -DVAR_CANCEL_PIN=30
# negative controls: existing mutation firmwares
if [ -f ../../sw/aegis12_mut_magic_bypass/main.c ]; then
  build fuzz_mut_magic ../../sw/aegis12_mut_magic_bypass -DVAR_RESULT_BANK=2 -DVAR_RX_PIN=19 -DVAR_TX_PIN=20 -DVAR_RDY_PIN=18 '-DVAR_AUTH_MASK=((1u<<20)|(1u<<18)|(1u<<17))' -DVAR_OP_XFER=1 -DVAR_CANCEL_PIN=29
fi
echo BUILT; ls -la "$OUT" | awk '{print $9, $5}'
