# P5.18 — Fault and boundary validation (host harness, firmware unchanged)

Host-model evidence only. BIO simulator evidence for overlapping concerns
exists in the frozen judge-demo rows and is referenced, not rerun.

## Result: 6/6 PASS (raw log: boundary_scenarios.log)

| scenario | expectation verified | result |
|---|---|---|
| R1 bad magic | exactly one ERR_BAD_MAGIC push, DON asserted, core halts reads (fail-closed), zero unauthorized pin activity | PASS |
| R1b bad opcode then ping | reject pushed once, loop continues, next valid ping accepted OK | PASS |
| R2 in-fifo exactly depth 8 | ping + xfer(len 8) both complete; echoed payload bytes exact (a4a3a2a1) | PASS |
| R4 cancel during transfer | ERR_CANCELLED(10), bytes_done partial (0), authorized pins only | PASS |
| R5 cancel pulse before start | ping accepted normally after pulse ends | PASS |
| S1 rx-timeout then restart | ERR_RX_TIMEOUT(7) inside transfer; fresh restart processes valid ping OK | PASS (host-level approximation) |

## P1 items mapping (9 requested)

1. Reset mid-transaction — PARTIAL: host-level restart approximation (S1).
   Real reset/recovery evidence: judge-demo sentinel S3/S4 + reset sweep
   class C in tools/p5_12/gate_targeted.py (bio-sim / RTL level).
2. FIFO saturation/backpressure — in-fifo depth-exact RUN (R2). Out-fifo
   256-entry saturation UNREACHABLE in one harness run (in-fifo depth 8 caps
   transactions per run) — NOT_RUN, honestly recorded. Backpressure codes:
   sentinel S3/S4 in bio-sim (existing).
3. Cancel — RUN (R4, R5) + fuzz coverage 97.76% includes ERR_CANCELLED
   lines. Design observation recorded: v1.2 ping is atomic and does not
   consult cancel; cancel covers transfers. Not a defect claim.
4. Stalled clock and resume — NOT_RUN here (host model has no clock-stall
   semantics); existing RTL-level evidence tools/p5_12/clock_wrap_sim.py.
5. Repeated malformed headers — RUN (R1, R1b) + fuzz mass campaigns.
6. Recovery then normal transaction — RUN (S1 approximation + R1b).
7. 30-bit multi-wrap seeded model — NOT rerun; existing evidence
   tools/p5_12/clock_wrap_sim.py; harness uses free-running 32-bit counter
   (documented RTL-level gap).
8. UART/SPI concurrent abnormal + isolation — NOT_RUN in host harness
   (single-firmware model); existing multicore evidence: judge-demo
   multicore row (10 checks) + sentinel non-interference hash.
9. Sentinel coverage + negative control — existing judge-demo sentinel rows
   PASS; negative control mutant alarm=0 rows PASS (frozen evidence).

## New defects found

NONE. All observed firmware behaviors match the spec: fail-closed on bad
magic, recover-and-continue on other rejects, exact payload echo, cancel
partial-progress accounting, RX timeout path.

## Harness artifacts corrected during construction (not firmware defects)

- status word is pushed AFTER payload echo words (initial expectations
  indexed it wrongly)
- per-byte RX deadline arithmetic corrected in scenario timing
- ERR_RX_TIMEOUT is status 7
All corrections are in the harness expectations only; firmware untouched.
