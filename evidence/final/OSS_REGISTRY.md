# OSS Ecosystem Registry — final (actually-used vs investigated/blocked)

## ACTUALLY USED — produced evidence in this repository

| Tool | Version | License | Use | Key output |
|---|---|---|---|---|
| bio-sim (baochip/bio-sim) | pinned clone (PROVENANCE) | Apache-2.0 | BIO RTL simulation in Verilator; firmware build flow | 25-row judge demo, multicore sentinel evidence |
| ziglang toolchain (pip) | 0.15.2 | MIT | firmware cross-compile | firmware images |
| Verilator | oss-cad-suite bundle | LGPL-3.0 | RTL simulation; differential simulation | diffsim.log, xcheck logs |
| Yosys | 0.71+164 | ISC | synthesis, SAT proofs | formal logs |
| SymbiYosys | oss-cad-suite bundle | ISC | bounded model checks | BMC logs |
| EQY | oss-cad-suite bundle | ISC | combinational equivalence proof | eqy_pass.log |
| MCY | oss-cad-suite bundle | ISC | mutation coverage | survivor analysis |
| CBMC | per repo provenance | BSD-4-Clause | C-level bounded checks | cbmc logs |
| Lean 4 | v4.15.0 | Apache-2.0 | 18 specification theorems | formal/*.lean |
| Hardcaml | v0.16.0 | MIT | reference policy model | formal/hardcaml/ |
| hardcaml_verify | v0.16.0 | MIT | 8 exhaustive contract proofs (UNSAT, 2^96 input space) | prove_policy.ml output |
| AFL++ | 4.00c | Apache-2.0 | firmware harness fuzzing (165,477 execs) | fuzzer_stats |
| Hypothesis | 6.173.2 | MPL-2.0 | 300k property-based examples | PBT logs |
| cocotb | 2.1.0 | BSD-3-Clause | RTL/Python cross-check (20,033 vectors) | xcheck.log |
| GCC ASan/UBSan | 11.4.0 | GPLv3+ runtime exception | sanitizers in all host harnesses | clean-run logs |
| OpenROAD + IHP SG13G2 PDK | pinned | Apache-2.0 / open PDK | ASIC-block DRC/LVS experiments | block reports |
| Clang Static Analyzer | clang 14.0.0 | Apache-2.0 w/ LLVM exception | champion firmware + harness static analysis | STATIC_ANALYSIS.md (0 warnings) |
| cppcheck | 2.7 | GPL-3.0 | independent static analysis sweep | STATIC_ANALYSIS.md (0 findings) |
| KLEE (official Docker image) | latest release train | BSD-2-Clause (UIUC) | symbolic execution of policy-validation model: 18/18 paths complete, 99.66% instruction coverage — MODEL scope only; mutant counterexample replayed in real champion harness | klee_run.log, klee_replay.log |
| cvc5 | 1.2.1 (static binary) | BSD-3-Clause | independent SMT cross-check of the same invariant: UNSAT | policy.smt2 |
| Verible (verible-verilog-lint) | v0.0-4318-g18044dc8 | Apache-2.0 | RTL lint; production gate RTL 0 findings | lint output |
| FuseSoC (+Edalize) | 2.4.7 | BSD-2-Clause | CAPI2 core packaging + end-to-end lint target | aegis-policy.core |
| SiliconCompiler | 0.39.1 | Apache-2.0 | lintflow execution (slang backend, 0/0) | flow manifest |
| slang | bundled in SC | MIT | actual lint frontend inside LintFlow | lint.log |
| PeakRDL (peakrdl-systemrdl) | 1.0.1 | MIT | SystemRDL interface metadata model, elaborated | peakrdl_model.rdl |

## INVESTIGATED ONLY / BLOCKED — no usage claimed

Frama-C (Eva/WP/RTE/E-ACSL): BLOCKED — no Ubuntu package; long opam source build prohibited by budget rule.
Pono: BLOCKED — no official binaries.
UHDM, CIRCT: BLOCKED — heavy source builds prohibited.
Kactus2: BLOCKED — Qt GUI dependency chain.
OSS-Fuzz infrastructure: methodology referenced; local AFL++/libFuzzer-equivalent harness used instead.
slang/UHDM frontends, verible parser beyond lint: not exercised beyond the lint runs above.

All licenses verified at ingestion; see SBOM.spdx.json and THIRD_PARTY_NOTICES.md.
