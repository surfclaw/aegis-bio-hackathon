# OSS Ecosystem Registry — actually-used vs investigated-only

Tools ACTUALLY USED to produce evidence in this repository:

| Tool | Version | License | Use | Output artifacts |
|---|---|---|---|---|
| bio-sim (baochip/bio-sim) | pinned clone (see repo PROVENANCE) | Apache-2.0 | BIO RTL simulation in Verilator; firmware build flow | demo/judge rows, multicore sentinel evidence |
| ziglang (zig cc toolchain via pip) | 0.15.2 | MIT | firmware cross-compile | firmware images |
| Verilator | oss-cad-suite 0.71 bundle | LGPL-3.0 | RTL simulation, differential sim | diffsim.log, xcheck logs |
| Yosys | 0.71+164 | ISC | synthesis, SAT proofs, miter | formal logs |
| SymbiYosys (sby) | 0.71 bundle | ISC | bounded model checks | BMC logs |
| EQY | oss-cad-suite | ISC | combinational equivalence proof | eqy_pass.log |
| MCY | oss-cad-suite | ISC | mutation coverage | mutation database, survivor analysis |
| CBMC | (version in repo provenance) | BSD-4-Clause | C-level bounded checks | cbmc logs |
| Lean 4 | v4.15.0 | Apache-2.0 | specification theorems | formal/*.lean |
| Hardcaml | v0.16.0 | MIT | reference policy model | formal/hardcaml/ |
| hardcaml_verify | v0.16.0 | MIT | exhaustive contract proofs | prove_policy.ml output |
| AFL++ | 4.00c | Apache-2.0 | firmware harness fuzzing | fuzzer_stats |
| Hypothesis | 6.173.2 | MPL-2.0 | property-based tests | PBT logs |
| cocotb | 2.1.0 | BSD-3-Clause | RTL/Python cross-check | xcheck.log |
| GCC ASan/UBSan | 11.4.0 | GPLv3+ (tool; runtime exception) | sanitizers in harness | clean-run logs |
| OpenROAD / IHP Open PDK (SG13G2) | pinned | Apache-2.0 / various open | ASIC-block experiments (DRC/LVS) | block reports |

INVESTIGATED ONLY (no evidence produced): Pono, cvc5, ABC, slang, verible,
OSS-Fuzz infrastructure (methodology referenced; local AFL++/libFuzzer used
instead).

All licenses verified during ingestion; see repository `SBOM.spdx.json` and
`THIRD_PARTY_NOTICES.md`.
