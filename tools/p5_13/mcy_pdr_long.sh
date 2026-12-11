#!/usr/bin/env bash
# P5.13: second bounded pass of the qualified-output PDR, 2400 s per
# mutation, 6 in parallel. ID 1 is the no-change control (mutate -mode none).
cd "$(dirname "$0")/../.."
O=build/p5_13/mcy/pdr_long
printf '%s\n' 1 21 26 31 73 81 84 88 91 92 95 109 113 114 118 134 151 154 163 167 174 182 192 | \
  xargs -P 6 -I{} bash tools/p5_13/mcy_pdr_queue.sh $O/q{} 2400 {}
echo ALL_DONE > $O/done.txt
