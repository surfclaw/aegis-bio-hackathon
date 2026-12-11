# P5.13: the worker timer at the 30-bit counter wrap

Everything here is BIO simulator (bio-sim RTL in Verilator) or model-checker
output. Nothing ran on a board or on silicon.

## Counter semantics (read from the pinned source)

bio-sim `7e9c9615e1c900c7ddae1c4645a87078b217abc3`, `rtl/bio_bdma.sv`:

- `logic [29:0] core_clk_count [NUM_MACH];` one counter per core.
- It is `'0` while the core is disabled (`en_sync[j] == 0`) and adds
  `30'h1` on every `aclk` edge while enabled. It is not stopped by a
  stalled core.
- Firmware reads it through x31 and masks it with `0x3FFFFFFF`
  (`sw/include/bio.h`, `aclk_counter()`).

So the value wraps from 2^30 - 1 to 0 after 1,073,741,824 `aclk` edges
(about 15.3 s at 70 MHz; the 70 MHz figure is an assumption about the
real chip's clock, not a measurement).

## Defect and fix

| | Comparison in `wait_until` and the RX timeout |
|---|---|
| earlier firmware (`sw/aegis12_*`) | `(int32_t)(now() - deadline) < 0` |
| candidate (`sw/aegis12d_*`) | `(now() - deadline) & 0x20000000` (sign of the 30-bit difference) |

With the earlier comparison, a deadline computed as `t + n` with
`t + n >= 2^30` is never reached, because `now()` never exceeds 2^30 - 1.

Half-range assumption of the fix: every wait must be shorter than 2^29
counts. The longest wait the firmware accepts is the RX timeout, capped
at `AEGIS_MAX_TIMEOUT_QUANTA = 1,000,000` counts; bit and frame waits are
shorter. 1,000,000 < 536,870,912.

CBMC, bit-precise, all 32-bit inputs (`formal/p5_13/cbmc/timer_lemma.c`,
logs in `cbmc/lemma/`):

| Model | Result |
|---|---|
| candidate comparison | VERIFICATION SUCCESSFUL, 0 of 3 failed: (L1) the wait holds for every elapsed count below the wait length when the length is below 2^29, (L2) some elapsed count <= 2^29 ends it, (L3) it ends exactly at the deadline |
| earlier comparison (control) | VERIFICATION FAILED, L1, L2 and L3 all fail |

The first run of the candidate model failed L2 because the witness in the
harness excluded the boundary 2^29; the harness was corrected
(`cbmc/lemma/fixed_v1_wrong_witness.log` is kept).

## Native runs across the real boundary (no model change)

Unmodified simulator image, 2^30 cycles simulated, one 4-byte transfer
started 20,000 cycles before the wrap. `wrap/native/`. About 67 minutes
each.

| Firmware | Worker | Control at cycle 0 | Transfer at 2^30 - 20,000 |
|---|---|---|---|
| candidate | UART | completed, 4 B | completed, status 0, 4 B, 45,568 cycles |
| candidate | SPI | completed, 4 B | completed, status 0, 4 B, 21,504 cycles |
| earlier | UART | completed, 4 B | NOT COMPLETED within 2,000,000 cycles, result FIFO empty |
| earlier | SPI | completed, 4 B | NOT COMPLETED within 2,000,000 cycles, result FIFO empty |

P5.12 holds the same four cases at 3,000 cycles before the wrap
(`evidence/p5_12/clock_wrap/`). Native coverage is therefore two offsets,
one transfer length, one transfer per run.

## Seeded-counter test model (supplemental)

One RTL line changed (`tools/p5_13/bio-sim-seed/0002-seeded-clk-count.patch`):
the counter starts at 2^30 - 4,000,000 instead of 0 when a core is
enabled. Everything else is the pinned simulator. This is not a run of
2^30 cycles. "Margin" is measured against host cycle 4,000,000; the small
fixed offset between simulator start and core enable was not read back.

Cross-check of the model against the native runs: the earlier firmware
stops in both, the candidate completes in both.

### Operation matrix (`tools/p5_13/wrap_matrix.py`, `wrap/`)

Per session, 10 requests: 4 B and 16 B transfers, a PING and a rejected
(bad length) request on each worker, then one more 4 B transfer each. This matrix checks the result words only; the bytes on the pins are checked in T1-T8, not here.

| Firmware | Order | Margins | Result |
|---|---|---|---|
| candidate | UART first | 3,000,000; 200,000; 100,000; 60,000; 30,000; 22,000; 10,000; 5,600; 3,000; 2,000; 1,000; 560; 280; 140; 100; 50; 0; -1,000; -100,000 | all 19 sessions: 10 of 10 answered; accepted transfers report status 0 and the full byte count |
| candidate | SPI first | 3,000,000; 100,000; 30,000; 10,000; 5,600; 3,000; 1,000; 560; 280; 140; 50; 0; -1,000 | all 13 sessions: 10 of 10 answered |
| earlier | UART first | 100,000; 30,000; 3,000 | a UART transfer does not complete |
| earlier | SPI first | 30,000 (UART); 3,000 (SPI) | one transfer does not complete |
| earlier | both | 3,000,000; 560; 0; -1,000 (and -100,000, and 100,000 SPI first) | all completed: no wait happened to straddle the wrap |

The earlier firmware passing at some margins is expected: it fails only
when a deadline lands past the wrap.

### Existing scenarios swept across the wrap (`qual/wrapcases/`)

T3 (bad magic, core restart, recovery), T4 (RX timeout), T5 and T5b
(cancel), T6 (core restart during a transfer), T7 (result FIFO full, flow
control), each at 8 margins: 48 sessions, all PASS. `STRADDLE.md` lists
which sessions ran across the wrap point (32 of 48).

### Concurrent load

T8 on the seeded model (wrap about 4,000,000 cycles into a
22,556,672-cycle run, both workers busy): PASS, transcript identical to
the unseeded run.

### Recovery from the earlier firmware's stop (`wrap/recover_orig/`)

16 B transfer near the seeded wrap, earlier firmware: not completed, pins
left mid-transfer (UART TX low; SPI CS low). After core restart and FIFO
clear: pins idle, a 4 B transfer completes, the other worker completes.
Tested at margins 30,000 and 3,000, UART and SPI.

## Not covered

- Stopped or stuck `aclk` near the wrap: NOT_RUN in simulation.
- Which exact wait of a scenario was in progress at the wrap: not recorded.
- Waits of 2^29 counts or more: outside the fix's stated range; the
  firmware cannot request them.
- More than one wrap in a run (beyond 2^31 cycles): NOT_RUN.
- Real-chip clock frequency and counter behaviour: not measured.
- Full-worker CBMC with a wrapping clock is the P5.12 result (SPI
  SUCCESSFUL; UART SUCCESSFUL with the P5.12 clock model only).
