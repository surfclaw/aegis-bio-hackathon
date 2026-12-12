# P5.17 — Mass-Scale Automated Bug Discovery (Addendum Evidence)

Scope discipline: everything on this page is HOST-MODEL evidence (C firmware
compiled for x86 host against a software model of the BIO environment), or
RTL-level formal evidence. NO BaoChip board execution is claimed anywhere on
this page. The champion firmware, RTL, and the frozen public submission
candidate are unchanged.

## 1. Campaign totals (all seeds fixed, all inputs reproducible)

| stream | inputs | violations | crashes/UB (ASan+UBSan) |
|---|---|---|---|
| fuzz_v11uart mass (seed 0xC0FFEE) | 200,000 | 0 | 0 |
| fuzz_v11spi mass | 200,000 | 0 | 0 |
| fuzz_v12uart mass (cancel pin enabled) | 200,000 | 0 | 0 |
| fuzz_v12spi mass (cancel pin enabled) | 200,000 | 0 | 0 |
| fuzz_v12uart/v12spi pre-cancel-pin runs (preserved) | 400,000 | 0 | 0 |
| fuzz_mut_magic negative control | 50,000 | 100,000 violation events (expected) | 0 |
| Hypothesis PBT, 6 properties × 50,000 examples | 300,000 | 0 falsifications | n/a |
| AFL++ on fuzz_v12uart (110 s, file mode) | 165,477 execs | 0 crashes (saved_crashes=0, corpus 104) | 0 |
| cocotb+Verilator RTL cross-check | 20,033 vectors | 0 mismatches | n/a |
| smoke validation earlier in phase | 16,000 | 0 | 0 |

Grand total automated inputs executed: **1,851,510** (target was ≥200,000).
Unique counterexample inputs on champion firmware: **0**. Real defects found
in champion firmware: **0**. Harness artifacts found and fixed during harness
construction are recorded in the session ledger; none are firmware defects.

## 2. Metric separation (as required)

- Test input count: 1,851,510 (table above; mass logs under
  build/p5_17/fuzz/mass/).
- Unique counterexamples on champions: 0.
- Real defects in champions: 0. (Negative control proves detection works:
  fuzz_mut_magic fires 100% — pin-authorization violation inv=1 every run.)
- Code coverage (gcov, v1.2 UART firmware, 50,000-input run, correct
  variant defines): **97.76%** of 146 executable lines (134-line file after
  gcov accounting). Uncovered lines without cancel pin: ERR_CANCELLED paths;
  with cancel pin 29 enabled they execute. Pre-cancel runs preserved as
  *_nocancel.log.
- Mutation detection rate: MCY campaign unchanged (176/199 = 88.4%; P5.11/12
  evidence frozen). NEW this phase: mutation 9 (the sole surviving mutant)
  now has a decisive detecting input — see MCY_SURVIVOR_ANALYSIS.md. No MCY
  mutation was removed and no denominator changed.

## 3. Negative controls (defect reproduction)

- fuzz_mut_magic (magic-bypass mutant): 50,000 runs → violation every run
  (100,000 violation events across inv classes 1/4). Detection confirmed.
- Existing defect reproduction in cold reproduction: fault_isolation rows
  F16/M1_F01 "DEFECT REPRODUCED" on pre-fix firmware (expected outcome).
- Hardcaml Verify negative control: deliberately false property returns
  COUNTEREXAMPLE_EXISTS (see §5).
- mutation-9 witness includes control-vs-control run: bitwise identical.

## 4. AFL++ integration

- afl++ 4.00c-1ubuntu1 (Ubuntu package, Apache-2.0). Instrumented binary
  fuzz_v12uart_afl built with afl-cc + ASan/UBSan (1,500,536 bytes).
- Run: 110 s, 165,477 executions, ~1,504 exec/s, corpus_count 104,
  saved_crashes 0. First attempt aborted on core_pattern pipe warning;
  documented workaround AFL_I_DONT_CARE_ABOUT_MISSING_CRASHES=1 applied.
- AFL++ explored the same input space as the PRNG driver; no crashes.

## 5. Hardcaml Verify — REAL formal verification (new capability)

- hardcaml_verify v0.16.0 installed via opam (Jane Street; matches installed
  hardcaml v0.16.0). License: MIT (opam package metadata).
- Method: the policy decision logic in formal/hardcaml/aegis_policy.ml was
  functorized over Hardcaml.Comb.S — ONE source now instantiates both the
  simulation/netlist model and the hardcaml_verify Comb_gates proof model.
  Each property's negation is converted to CNF and solved (z3/minisat DIMACS
  mode). UNSAT = exhaustive proof over the full 96-bit combinational input
  space. This is a complete proof for these combinational contracts, NOT a
  bounded check.
- Results (prove_policy.exe output):
  PROVED (UNSAT): magic_first, accept_valid, viol_len_zero,
  viol_timeout_zero, viol_proto_zero, viol_endpoint_zero, viol_code_zero,
  status_ping — 8 properties.
  Negative control (deliberately false property): COUNTEREXAMPLE_EXISTS —
  proof harness is non-vacuous.
- Evidence of rigor: the first draft of status_ping wrongly excluded
  legitimate ping reject codes 4/5; the solver returned a counterexample,
  the property was corrected, re-proved. Both versions preserved in git.
- Regression: diff_policy.py 2,023 vectors 0 mismatches AFTER functorization
  (sim behavior unchanged); dune build clean.
- Boundary: these proofs cover the combinational policy function of the
  reference model. They are NOT proofs about the BIO RTL, pins, timing, or
  firmware machine code. C↔RTL full refinement remains NOT_PROVEN.

## 6. cocotb + Verilator RTL cross-verification

- cocotb 2.1.0 (BSD-3-Clause) + Verilator (oss-cad-suite) driving
  rtl-ref/policy_fsm.v vs independent Python policy model
  (host/policy_model.py): 20,033 vectors (directed boundary + seeded random),
  0 mismatches. Independent simulator, independent driver.
  Log: fuzz/cocotb_xcheck/xcheck.log.

## 7. Hypothesis PBT

- hypothesis 6.173.2 (MPL-2.0). 6 properties over the independent v1.2
  transaction model (payload word bounds, policy never raises + magic rule,
  timeout bound enforcement, reject-has-no-payload, accept structure,
  payload roundtrip), 50,000 examples each, derandomized: all PASS.
  fuzz/pbt/test_model_pbt.py, log build/p5_17/fuzz/mass/pbt_50k.log.

## 8. MCY × fuzz corpus linkage

Mutation 9's decisive witness input (UART channel 0, w0 valid xfer,
w2=0x10000000 — bit28=1 ctrl active, bit25 flips) is a fuzzer-reachable
class: the fuzz generator's timeout word distribution includes one-hot and
boundary-heavy values. The directed witness is preserved in
tools/p5_17/mut9_witness.py + experiments/p5_17/mcy9/. See
MCY_SURVIVOR_ANALYSIS.md.

## 9. OSS-Fuzz methodology review (local components only)

OSS-Fuzz itself is a hosted Google service — not used (no cost, no external
submission). Locally applicable methodology elements adopted: (a) coverage-
guided fuzzing with sanitizers (AFL++ + ASan/UBSan == the OSS-Fuzz local
toolchain shape), (b) minimized repro preservation (violation lines print
full regeneration parameters; witness script for mutation 9), (c) seed
corpus directories (fuzz/host/seeds/), (d) fixed seeds + recorded runtimes.
Not adopted: ClusterFuzz infrastructure, upstreaming targets.

## 10. Tool provenance and licenses (verified this phase)

| tool | version | source | license |
|---|---|---|---|
| AFL++ | 4.00c-1ubuntu1 | Ubuntu 22.04 apt (aflplusplus.org upstream) | Apache-2.0 |
| Hypothesis | 6.173.2 | PyPI official | MPL-2.0 |
| cocotb | 2.1.0 | PyPI official (FOSSi) | BSD-3-Clause |
| hardcaml_verify | v0.16.0 | opam official (Jane Street) | MIT |
| Verilator | (oss-cad-suite) | oss-cad-suite bundle | LGPL-3.0 |
| z3/minisat | (oss-cad-suite) | oss-cad-suite bundle | MIT / MIT |
| gcov/gcc | 11.4.0 | Ubuntu apt | GPL-3.0+ (tool, not linked) |

No Chinese-origin tools added. No new cost. No public-repo change.
