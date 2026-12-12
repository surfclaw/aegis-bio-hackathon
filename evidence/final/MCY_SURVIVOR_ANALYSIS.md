# P5.17 — MCY survivor analysis (mutation 9 witness, mutation 114 cause, linkage)

Frozen baselines unchanged: P5.11 campaign 199 mutations, P5.12 closure
176/199 = 88.4% detected. No mutation removed, no denominator changed, no
frozen document modified. All work here is additive analysis.

## 1. Mutation 9 — decisive witness found (was the sole SURVIVING mutant)

Mutation 9 (from experiments/p5_11/mcy/gate/database/db.sqlite3):
`mutate -mode cnot1 -module aegis_gate -cell $driver$g_chan[0].u_chan.g_uart.u_core._127
-port D -portbit 25 -ctrlbit 28 -src aegis_recovery_uart.v:234.5`

- `_127` is the hdr_w2 capture register of the UART worker; hdr_w2 drives
  `grant_timeout_o` UNCONDITIONALLY (rtl/p5_9/aegis_gate_chan.sv:113
  `assign grant_timeout_o = hdr_w2;` — not gated by grant).
- The cnot1 mutation inverts hdr_w2 bit 25 whenever bit 28 of the captured
  word is 1. Any timeout value ≥ 2^28 is rejected (BAD_TIMEOUT, since the
  limit is 1,000,000), so grant never asserts — which is exactly why P5.12's
  directed suite missed it: the suite compares grant tuples only when a
  grant occurs (tools/p5_12/gate_targeted.py line 68 appends only when
  granted). The difference rides on grant_timeout_o while grant is low.
- P5.11 PDR (test_eq FAIL) already proved SOME output difference exists;
  what was missing was a concrete input stream.

Witness (tools/p5_17/mut9_witness.py, artifacts experiments/p5_17/mcy9/):
- Input stream: UART channel 0, w0 = 0xA5100000 (valid UART xfer),
  w1 = 0x00070004 (txn 7, len 4), w2 = 0x10000000 (bit28=1, bit25=0).
- Verilator A/B of unmutated design vs mutant 9 (same harness as P5.12):
  ctrl grant_timeout_o = 0x10000000, mutant = 0x12000000 at cycle 11 —
  xor exactly 0x02000000 (bit 25); 3 timeout-column rows differ; ZERO
  non-timeout differences across all 46 cycles; both reject identically
  (no grant, same status rows).
- Negative control: unmutated vs unmutated bitwise identical.
- WITNESS_DECISIVE=True.

Consequence for classification: mutation 9 is DETECTED at test level by
this witness (not by the frozen P5.12 suite). Detection-rate bookkeeping:
the frozen P5.12 rate stays 176/199 = 88.4%; the P5.17-augmented rate with
the witness test added is 177/199 = 88.9% (reported separately, never
merged into the frozen figure).

## 2. Mutation 114 — ERROR cause confirmed

db.sqlite3: `mutate -mode inv ... gen_normal_fifo.under_rst -port CLK
-portbit 0 -src prim_fifo_sync.sv:149.5` — inversion of the CLOCK pin of the
under_rst flop. test_eq = ERROR. Cause: clock-pin inversion produces a
negedge-triggered flop inside a posedge-clocked formal netlist; the
async2sync/PDR flow errors out on it. This is a TOOL/flow limitation, not a
design defect. Confirmed from the database record this phase.

Documentation discrepancy (reported, frozen doc NOT modified):
evidence/p5_12/MCY_SURVIVOR_CLOSURE.md attributes the clock inversion to
"mutation 134". The database shows 134 = `mutate -mode const1 ...
$procmux$126 -port B -portbit 0 -src aegis_gate_chan.sv:106` with test_eq
TIMEOUT; the clock inversion is 114. The frozen P5.12 document contains a
mis-attribution; correction recorded here only.

## 3. Remaining 23 undetected mutations — classification snapshot

- 1 surviving (id 9): now witness-detected (§1).
- 11 weakly-inductive-proven unclassified: 21, 26, 73, 81, 84, 88, 92, 113,
  114, 134, 151 — equiv_induct proves them invariant-different-free at the
  inductive step but they were never test-detected; 114 is the ERROR case
  above. These remain NOT test-detected; the proof classification stands as
  P5.12 recorded it.
- 11 NOT_PROVEN: 31, 91, 95, 109, 118, 154, 163, 167, 174, 182, 192 —
  equiv_induct neither proved them nor are they test-detected. These remain
  genuinely UNRESOLVED. Note (important, preserved from P5.12): equiv_induct
  never proved a known-different mutant across all 177 checked, so its
  proofs carry evidential weight, but proof ≠ detection.
- Individual per-mutation deep-dives for all 23 were NOT completed this
  phase (timebox); mutation 9 and 114 are the two closed cases.

## 4. Fuzz corpus linkage

The witness input class (timeout words with high bits set, especially
bit28+/bit25 patterns) is inside the fuzz generator's boundary-weighted
distribution (timeout values include 0x1FFFFFFF, 0x20000000, 0xFFFFFFFF).
The concrete minimal witness is preserved: the 3-word header above plus the
stream driver in tools/p5_17/mut9_witness.py regenerate it deterministically.

## 5. Status vocabulary

DETECTED (new witness): 9. CONFIRMED-TOOL-ERROR: 114.
STILL NOT TEST-DETECTED: 21, 26, 31, 73, 81, 84, 88, 91, 92, 95, 109, 113,
118, 134, 151, 154, 163, 167, 174, 182, 192 (21 mutations; of these the 11
NOT_PROVEN carry no proof evidence either).
