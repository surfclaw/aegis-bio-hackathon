#!/usr/bin/env bash
# P5.13: UART negative controls on the aegis12d base, ideal clock, --stop-on-fail.
cd "$(dirname "$0")/../../.."
for pair in "u_p1_pin_on_reject u_p2_no_latch" "u_p3_extra_pop u_p4_no_discard"; do
  for p in $pair; do
    ( ONLY=uart NAME=$p UART_SRC=formal/p5_13/cbmc/controls/$p/main.c TIMEOUT=5400 EXTRA=--stop-on-fail \
      bash formal/p5_11/cbmc/run.sh build/p5_13/cbmc/ctl_$p ) &
  done; wait
done; echo QUEUE_DONE
