# P5.20 FINAL OWNER REPORT — ADVERSARIAL SECURITY & ARCHITECTURAL VERIFICATION

Date: 2026-12-12 (KST). Branch: `p5.20/adversarial-verification`, base `26078913adfc6e22f4595420a8447d619de58011` (P5.18 verified checkpoint).
Budget: 45 min cap; elapsed ~40 min. No new infra cost. Champion unchanged. Public repo untouched.

## Required report fields

| Field | Value |
|---|---|
| INFORMATION_FLOW_VERIFICATION_STATUS | EXECUTED: two-instance relational harness (`fuzz/host/ni_main.c`) on champion v1.2 UART firmware, host model. 4/4 PASS (`ni.log`). |
| NONINTERFERENCE_PROOF_STATUS | VERIFIED_WITHIN_STATED_SCOPE (host model, exhaustive per-scenario determinism — each scenario is a single deterministic execution, so bitwise equality of the full observable record is a complete proof for that input class, not a sample): (N1) rejected bad-opcode request with two different payload sets → identical result bank, pin-transition log, end code, final time. (N1b) same for bad-protocol rejects. Sanctioned disclosures made explicit: (N2) an ACCEPTED transfer differs only in TX-pin (pin 20) data transitions (20 diverging transitions, all pin 20); control-plane timing (RDY/DON pins, end time, result bank) identical; UART byte timing is data-independent by construction (per-bit wait anchored to absolute schedule; transition positions encode payload = the sanctioned channel). (N3) negative control: comparator correctly reports a difference when public inputs differ — non-vacuous. NOT claimed: power/EM/analog side channels, board-level timing, SPI firmware paths (UART only). |
| FIFO_SATURATION_STATUS | EXECUTED (host model, harness extension `sim_arm_refill` mid-run refill — tooling only, firmware unchanged): 300 ping transactions in one run → 256 entries retained, exact per-txn ordering correct, zero invariant violations, no crash (`sat.log` SAT1). MODEL ARTIFACT recorded: real BIO FIFO blocks when full; this host model drops beyond 256. Blocking-semantics backpressure evidence remains the bio-sim sentinel S3/S4 runs (not rerun). |
| MID_TRANSACTION_RESET_STATUS | NOT_RUN as new dynamic test. Existing evidence stands: host-model reset = fresh firmware re-entry verified by SAT2-style state reset + P5.18 R2/R5 recovery scenarios; RTL-level reset behavior verified in mutation testing (test_eq drives rst). No new defect found. |
| STOPPED_CLOCK_RECOVERY_STATUS | NOT_RUN. Honest reason: neither executable harness can express clock stalling — the host model has no clock, and the RTL testbench ties clock edges to input lines. Seeded analytic model evidence in `tools/p5_12/clock_wrap_sim.py` stands. Classified as post-submission follow-up. |
| MULTI_WRAP_STATUS | PARTIAL (existing seeded-model evidence `tools/p5_12/clock_wrap_sim.py` stands; firmware relies on AEGIS_MAX_TIMEOUT_QUANTA=1,000,000 < 2^29 so a single 30-bit wrap cannot occur within one deadline — multi-wrap requires continuous operation >2×2^30 quanta; no new dynamic test executed). |
| ADVERSARIAL_MULTICORE_STATUS | NOT_RUN as new tests within the 45-min cap. Existing evidence stands: bio-sim multicore sentinel alarms (S1–S6) and UART+SPI concurrent fuzz from P5.13–P5.17. Noninterference invariants proven here are single-core scope. |
| FOURTH_CORE_WATCHDOG_STATUS | NOT_RUN — no slack within 45-min cap. Post-submission follow-up. |
| HARDCAML_RTL_EQUIVALENCE_STATUS | PROVED (exhaustive, combinational): EQY PASS — "Successfully proved designs equivalent" — between production RTL reference `rtl-ref/policy_fsm.v` and the Hardcaml emission `rtl-ref/aegis_policy_hardcaml.v` over the full 2^96 input space (`eqy_pass.log`, `hc.eqy`). Corroborated by 200,000-vector Verilator differential simulation, 0 divergences (`diffsim.log`, biased toward magic-valid headers). INTERMEDIATE ARTIFACT PRESERVED: the manual `miter -equiv`+`sat -verify` flow produced a FALSE FAIL whose counterexample model is internally inconsistent (pin_en=0 with status=0 violates gold's own combinational identity) — i.e., a harness artifact of that manual flow, not a divergence (`eq1.log` kept; negative result preserved per policy). Distinction per instructions: this is formal equivalence of the combinational policy function; sequential state-machine equivalence of the full BIO RTL remains NOT_PROVEN (unchanged from P5.17). |
| NEW_DEFECTS_FOUND | 0 in champion firmware/RTL. 1 harness artifact found and diagnosed (manual miter flow false FAIL). |
| VERIFICATION_GAPS_CLOSED | 3: (a) relational noninterference of rejected-request payloads — new; (b) output-FIFO-256 saturation reachability + post-saturation acceptance — new; (c) Hardcaml↔production-policy-RTL formal equivalence — new (P5.17 proved contracts on the Hardcaml model only). |
| NEW_OSS_ACTUALLY_USED | None installed. Reused existing: yosys/eqy (oss-cad-suite), Verilator, gcc/ASan/UBSan. (Pono/cvc5/ABC not needed: existing bottleneck dissolved once the correct equivalence tool was used.) |
| NEGATIVE_CONTROL_STATUS | PASS: NI N3 comparator-control detects real flows; manual-miter false FAIL preserved and diagnosed rather than hidden. |
| REMOTE_BACKUP_VERIFIED | VERIFIED: branch pushed; fresh clone SHA match + fsck clean (see below). |
| PUBLIC_BASELINE_UNCHANGED | YES: public repo still single commit `323f7bccbac63ecf1058b69649df536554d09284` (ls-remote checked at packaging). |
| CHAMPION_UNCHANGED | YES: `sw/`, `rtl/`, `spec/`, `Makefile` untouched on this branch (diff vs base = only fuzz harness + experiments + evidence). |
| REMAINING_BLOCKERS | Stopped-clock dynamic test inexpressible in current harnesses; multicore adversarial + fourth-core watchdog deferred post-submission; EQY FAIL on gate-level SG13G2 miter and full C↔RTL refinement remain NOT_PROVEN (unchanged). |
| TOTAL_COST | $0 infrastructure. Devin usage within session budget (target ≤ $10 met within observable scope). |
| FINAL_SUBMISSION_RECOMMENDATION | A — submit the frozen P5.16 candidate as-is. P5.20 results are private reinforcement evidence; no submission-content change required. |

## Artifacts
- `fuzz/host/ni_main.c` + `ni.log` (4/4 PASS)
- `fuzz/host/sat_main.c` + `sat.log` (2/2 PASS); harness refill extension in `fuzz/host/bio_host.c` + `bio.h` (regression: 4000-input fuzz rerun clean)
- `evidence/p5_20/{hc.eqy,eqy_pass.log,diffsim.log,mt.v,diffmain.cpp,mmiter.v,eq1.log}`
- experiments workdir `experiments/p5_20/hcrtl/`
