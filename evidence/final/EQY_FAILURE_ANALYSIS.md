# P5.17 — EQY failure analysis (523 partitions) and SG13G2 miter status

Frozen facts unchanged: the P5.11 EQY run FAILED with 523 failing
partitions; EQY overall equivalence is NOT_PROVEN. The P5.11 whole-design
generic-netlist miter PDR PASS (~73 min) stands as positive evidence but is
an output-bounded miter, NOT full equivalence — this distinction is
preserved everywhere.

## 1. Failure decomposition (from the P5.11 eqy database/state)

Total FAIL partitions: 523.
- 365: both-sides-unused-input partitions (netlist reconstruction artifacts)
- 133: gate-only-unused-input
-  22: gold-only-unused-input
-   3: partitions with NO unused-input excuse:
    * `g_chan.0.u_chan.g_uart.u_core._147`
    * `g_chan.1.u_chan.g_spi.u_core._147`
    * `u_rst.u_sync.u_sync_1.q_o` (first flop of prim_flop_2sync,
      ResetValue=0)

## 2. The 520 unused-input partitions — root cause

EQY's partitioned proof compares module-by-module. The aegis_recovery_uart/
spi workers expose debug/observability outputs (state, hdr_w0..w2) and the
netlist path (Yosys flattening + tech mapping) restructures internal logic
so that some partition inputs fan out only into logic that is dead in one
side. When a partition's difference depends on an input that never affects
any observed output, EQY reports FAIL for that partition even though the
top-level output behavior is identical. Evidence consistent with this: the
whole-design flattened miter (all outputs compared together) PASSES PDR
over the full input space reachable in the miter's horizon — the differences
EQY sees per-partition do not compose into any observable top-level output
difference.

Resolution status: these 520 are ROOT-CAUSE-CLASSIFIED as unused-input
artifacts. They are NOT individually re-proven equivalent; the honest
classification is "partition-level FAIL, mechanism identified, no observable
consequence at top level under the existing miter evidence."

## 3. The 3 partitions without unused-input excuse

- The two `_147` partitions (UART and SPI worker register slices): FAIL at
  basecase step 0 under yices. These are reset-state comparisons: EQY's
  per-partition basecase starts the partition in an arbitrary state unless
  reset values propagate through partition boundaries; the RTL flops have
  explicit reset values while the mapped netlist encodes them differently
  (set/reset restructuring). NOT_PROVEN as partition equivalence; mechanism
  is basecase-state initialization, consistent with the whole-design miter
  passing when reset sequencing is modeled (miter assumes 4-cycle reset).
- `u_rst.u_sync.u_sync_1.q_o`: first stage of the reset synchronizer. Same
  basecase-initialization mechanism; ResetValue=0 is asserted in the RTL
  but the partition proof lacks the reset sequence context.

Honest status: EQY remains FAIL/NOT_PROVEN. The 3 partitions are pinned to
a mechanism class (basecase initialization across partition boundaries)
rather than fully re-proven. No assumptions were weakened and nothing was
excluded arbitrarily: all 523 partitions are accounted for above.

## 4. Controls

- Positive control: whole-design miter PDR PASS (P5.11, generic netlist) —
  positive equivalence evidence exists and is reused, not rerun.
- Intentional-inequality control: MCY mutation-9 witness demonstrates the
  miter/test chain DOES detect a real one-bit difference when it is
  observable — the detection path is non-vacuous (mutation 9 witness,
  MCY_SURVIVOR_ANALYSIS.md).

## 5. SG13G2 (ASIC netlist) — new this phase

- Functional cell models hand-written for exactly the 36 instantiated
  SG13G2 cells, port names and boolean functions transcribed from the PDK
  (eqy_sg/q1/sg13g2_func.v). Caveat recorded in-file: functional models
  ignore timing/specify behavior.
- Miter: proven P5.11 config reused verbatim (formal/p5_9/miter_top.sv,
  abc pdr, mode prove, timeout 3600); the IHP netlist's flattened top ports
  match RTL port names exactly, so no wrapper needed.
- RUN RESULT: PDR had NOT reached a proof when the 150-minute phase cutoff
  arrived — engine progressed through frames 12→32+ with growing clause
  counts and no counterexample reported; the run exceeded its nominal
  3,600 s timeout in abc pdr "anytime pass" retries and was killed at
  packaging. Status: EQY_SG13G2 = NOT_CONCLUDED / NOT_PROVEN. The
  RTL↔SG13G2 question remains open; no weakening applied. Partial log
  preserved at evidence/p5_17/eqy_sg_run.log.
- RTL↔generic-netlist (non-ASIC): whole-design miter PASS reused from
  P5.11; EQY partition status per §1–3.

## 6. What this phase did NOT do

- No mutation/partition removed, no denominator changed, no timeout hidden.
- No claim of full equivalence. EQY FAIL stands; SG13G2 miter TIMEOUT stands.
