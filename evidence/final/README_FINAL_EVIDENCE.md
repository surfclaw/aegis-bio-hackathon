# AEGIS-BIO — Final Integrated Verification Evidence (README for Judges)

This directory contains the reproduction-grade evidence for the post-release
verification sprint. Everything here is simulator/tool output; no physical
board, FPGA, or silicon validation is claimed.

## What this project is

A security policy engine for the BaoChip-1x BIO block: UART/SPI transaction
validation and fail-closed rejection across BIO cores, with multicore FIFO
isolation, implemented as firmware plus a formally checked policy reference.
Two real firmware defects were found and fixed during development: an
unauthorized SPI data-leak path and a 30-bit timer wrap defect. (See the
main repository README for the core project; this tree adds only the
extended verification evidence.)

## Headline verification results

| Claim | Evidence | Scope limit |
|---|---|---|
| 1,851,510 automated test inputs executed, 0 champion violations | `VERIFICATION_ECOSYSTEM.md`, fuzz logs under `verification/` | host-model fuzzing, not board execution; counts include repeated randomized inputs |
| Firmware line coverage 97.76% (gcov, v1.2 UART) | `VERIFICATION_ECOSYSTEM.md` | host model; cancel-path coverage required a harness fix (fixed and recorded) |
| 8 local policy contracts PROVED UNSAT over full 2^96 input space | `verification/formal/hardcaml/prove_policy.ml`, `VERIFICATION_ECOSYSTEM.md` | local contracts on the Hardcaml reference model only; NOT a whole-system security proof |
| Combinational equivalence of the Hardcaml-generated RTL emission and the Verilog policy reference model (`rtl-ref/policy_fsm.v`): EQY PROVED over the full 2^96 input space | `eqy_pass.log`, `hc.eqy` | combinational policy decision function only — NOT the whole production BIO RTL, NOT the ASIC netlist, NOT the C firmware; sequential and gate-level equivalence NOT proven |
| 200,000 differential vectors, 0 divergences (RTL reference vs Hardcaml emission) | `diffsim.log`, `mt.v`, `diffmain.cpp` | simulation cross-check, distinct from the formal proof |
| Relational noninterference: rejected-request payloads produce bitwise-identical observables (4/4) | `ni.log`, `verification/fuzz/host/ni_main.c` | per-scenario deterministic executions; sanctioned disclosures (status class, accepted-transfer payload on TX) are explicit; NOT a formal proof over all payloads; UART host-model scope only |
| Output FIFO 256 saturation + post-saturation acceptance (2/2) | `sat.log`, `verification/fuzz/host/sat_main.c` | host model drops beyond 256; real BIO FIFO blocks — semantics difference recorded |
| 6/6 boundary scenarios PASS (reject recovery, cancel, RX timeout, FIFO depth-8 fill) | `BOUNDARY_SCENARIOS.md`, `boundary_scenarios.log` | host model |
| Mutation testing: 176/199 (88.4%) frozen rate; sole surviving mutant (mutation 9) test-detected with deterministic witness | `MCY_SURVIVOR_ANALYSIS.md` | 21 mutations remain not test-detected; recorded, not hidden |
| 18 Lean 4 specification theorems | main repository `formal/` | specification-level, not implementation refinement |

## Honest negative results (preserved, not hidden)

- Gate-level equivalence (EQY) of the BIO RTL against its synthesized netlist:
  FAIL stands — 523 partitions classified (520 unused-input artifacts,
  3 basecase-initialization); see `EQY_FAILURE_ANALYSIS.md`.
- SG13G2 ASIC-cell miter: NOT_CONCLUDED (exceeded solver time budget; no proof,
  no counterexample).
- Full C-firmware ↔ RTL refinement: NOT_PROVEN.
- Cold reproduction was performed in an isolated environment on the SAME host —
  not an independent machine (`CLEAN_MACHINE_NOT_RUN`).
- Real board / FPGA / silicon validation: NOT_RUN.

## Post-release additions: symbolic execution, independent SMT, lint, packaging

- KLEE symbolic execution of the policy-validation MODEL (extracted mirror of
  the firmware decision chain): 18/18 paths complete, 99.66% instruction
  coverage — model scope only, not the firmware binary. The negative control
  (a mutant with the length upper bound removed) produced a concrete
  counterexample (magic-valid UART request, length 17), which was replayed
  against the REAL compiled champion firmware through the standard harness:
  the champion rejected it with status 5. See `klee_run.log`,
  `klee_replay.log`, `policy_klee.c`.
- cvc5 (independent SMT solver, QF_BV encoding of the same invariant):
  UNSAT — corroborates the Hardcaml Verify proofs with a different solver
  stack; weakened negative control is SAT as expected. See `policy.smt2`,
  `policy_neg.smt2`.
- Static analysis sweeps (Clang analyzer + cppcheck) reported zero findings
  on the champion firmware and harnesses: `STATIC_ANALYSIS.md`.
- Verible lint of the production gate RTL: zero findings; reference models
  style-only. FuseSoC CAPI2 core (`aegis-policy.core`) executed end-to-end
  with a Verilator lint target; SiliconCompiler lintflow 0/0; PeakRDL
  interface metadata model elaborated (`peakrdl_model.rdl`).
- A manual yosys miter flow produced a false FAIL whose counterexample model
  was internally inconsistent; it is preserved and diagnosed in the private
  evidence archive rather than deleted.
- The mutation-kill statistics have three values in historical documents
  (176/199 frozen, 177/199 augmented with the mutation-9 witness);
  `MCY_SURVIVOR_ANALYSIS.md` reconciles them against the raw database.

## Reproduction

All commands use free/open tools only. Tool inventory with versions and
licenses: `VERIFICATION_ECOSYSTEM.md` and the repository SBOM.

- Fuzz harness (host model, ASan/UBSan): `verification/fuzz/host/build.sh`
  then run the built binaries with `--n <count> --seed <seed>`.
- Noninterference + saturation scenarios: build `ni_main.c` / `sat_main.c`
  with the same flags as the fuzz harness (documented in `ni.log`/`sat.log`
  headers and `VERIFICATION_ECOSYSTEM.md`).
- Hardcaml Verify proofs: `verification/formal/hardcaml/` — `dune exec ./prove_policy.exe`
  in an opam switch with hardcaml v0.16.0 + hardcaml_verify v0.16.0 (MIT).
- Equivalence: `eqy -f hc.eqy` with the repository paths substituted for
  `<REPO>`; yosys/eqy from oss-cad-suite.
- Differential simulation: verilate `mt.v` with `diffmain.cpp`.

## Judging-criteria mapping (Dabao hackathon)

- **Works**: reproducible simulator evidence, fuzzing at scale, formal proofs.
- **New**: policy-engine use of BIO cores with fail-closed enforcement,
  multicore isolation, and a formally verified reference chain.
- **Open**: Apache-2.0; full sources, scripts, and raw evidence included.
- **Uses the silicon**: exercises the BIO block's UART/SPI/GPIO semantics
  through the official bio-sim model; no physical-board claims are made.
