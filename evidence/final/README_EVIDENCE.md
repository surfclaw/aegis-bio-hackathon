# P5.18 — Verification evidence index (third-party reproducible)

Every row links a claim to the exact source, command, tool version and raw
artifact. All artifacts live in this private repository on branch
`p5.18/final-evidence-amplification` (or the noted earlier branches). All
results are host-model, simulator, or solver outputs. NO BaoChip board,
FPGA, or silicon execution is claimed.

## Mass-scale automated testing (1,851,510 inputs)

| claim | source | reproduce command | tool+version | raw evidence |
|---|---|---|---|---|
| 4 champions × 200k inputs, 0 violations, ASan+UBSan clean | fuzz/host/fuzz_main.c, bio_host.c | `cd fuzz/host && bash build.sh && cd ../../build/p5_17/fuzz && ./fuzz_v12uart --n 200000 --seed 0xC0FFEE` (same for v11uart/v11spi/v12spi) | gcc 11.4.0, -fsanitize=address,undefined | build/p5_17/fuzz/mass/fuzz_*_200k*.log + copies in evidence/p5_17/fuzz_logs/ |
| cancel-pin harness fix, before/after | fuzz/host/build.sh commit dfa3fff | compare `*_nocancel.log` vs `*_cancel.log` | — | evidence/p5_17/fuzz_logs/ |
| mut_magic negative control fires 100% | sw/aegis12_mut_magic_bypass | `./fuzz_mut_magic --n 50000 --seed 0xC0FFEE` | same | evidence/p5_17/fuzz_logs/fuzz_mut_magic_50k.log |
| Hypothesis PBT 6 properties × 50k PASS | fuzz/pbt/test_model_pbt.py | `PBT_EXAMPLES=50000 python3 fuzz/pbt/test_model_pbt.py` | hypothesis 6.173.2 (MPL-2.0) | evidence/p5_17/fuzz_logs/pbt_50k.log |
| AFL++ 165,477 execs, 0 crashes, corpus 104 | fuzz/host/seeds/ + afl binary | `AFL_NO_UI=1 AFL_I_DONT_CARE_ABOUT_MISSING_CRASHES=1 afl-fuzz -i afl_in -o afl_out -V 110 -- ./fuzz_v12uart_afl --file @@` | afl++ 4.00c (Apache-2.0) | build/p5_17/fuzz/afl_out/default/fuzzer_stats |
| gcov line coverage 97.76% v1.2 UART fw | sw/aegis12_uart/main.c | commands recorded in session ledger; `--coverage` build, 50k-run, `gcov fw.gcno` | gcc/gcov 11.4.0 | build/p5_17/cov/main.c.gcov |

Input accounting: 800,000 champion mass + 400,000 preserved pre-cancel runs
+ 50,000 negative control + 300,000 Hypothesis examples + 165,477 AFL++
executions + 20,033 cocotb vectors + 16,000 smoke = 1,851,510. Unique
counterexamples on champions: 0. Real champion defects found: 0.

## Hardcaml Verify formal proofs (2^96 exhaustive, combinational)

| claim | source | reproduce | raw evidence |
|---|---|---|---|
| 8 local contracts PROVED (UNSAT), negative control falsified | formal/hardcaml/prove_policy.ml + aegis_policy.ml (functorized, single source) | `opam install hardcaml_verify` (v0.16.0); `cd formal/hardcaml && dune build && PATH=<oss-cad-suite>/bin:$PATH ./_build/default/prove_policy.exe` | proof output in session log; source in tree |
| proof applies to SAME logic as simulation | aegis_policy.ml functor `Logic (S : Comb.S)` | `python3 host/diff_policy.py` → 2,023 vectors, 0 mismatches after functorization | hardcaml v0.16.0 regression output |

Proof scope: purely combinational policy function over the 96-bit header
input space; complete (CNF UNSAT), not bounded. Does NOT cover BIO RTL,
pins, timing, firmware machine code, or sequential behavior. Assumptions:
functional correctness of the hand-written… no — of the hardcaml_verify CNF
encoding and the z3/minisat solver; stated in-file.

## MCY mutation 9 witness (minimal repro)

| claim | source | reproduce |
|---|---|---|
| mutant differs only in grant_timeout_o bit25 | tools/p5_17/mut9_witness.py | `python3 tools/p5_17/mut9_witness.py` (builds ctrl+mutant verilator models from frozen P5.11 db) |
| input stream | w0=0xA5100000 w1=0x00070004 w2=0x10000000 on UART ch0 | witness output log evidence/p5_17/mut9_witness_output.log |
| mutation 114 ERROR cause | db record quoted in evidence/p5_17/MCY_SURVIVOR_ANALYSIS.md | sqlite3 query documented there |

## EQY / SG13G2 status

evidence/p5_17/EQY_FAILURE_ANALYSIS.md — 520/523 unused-input artifacts,
3 basecase-initialization partitions, SG13G2 miter NOT_CONCLUDED
(eqy_sg/q1/config.sby + sg13g2_func.v + eqy_sg_run.log preserved).

## Cold reproduction

evidence/p5_17/COLD_REPRODUCTION.md — both runs, staging corrections,
environment-sensitivity findings, honest CLEAN_MACHINE_NOT_RUN limit.

## P5.18 boundary scenarios

fuzz/host/scen_main.c; build commands in evidence/p5_18/BOUNDARY_SCENARIOS.md;
raw log evidence/p5_18/boundary_scenarios.log — 6/6 PASS.
