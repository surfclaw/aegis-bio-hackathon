# Concurrency, lifecycle and memory-efficiency evidence (P5.29–P5.32)

Abstraction-level evidence only: these models mirror the firmware's control
flow, NOT pin encodings, exact cycle counts, or the full BIO RTL. No claim of
whole-firmware or whole-RTL verification is made here.

## Verified results

| Item | Result | Scope |
|---|---|---|
| SPIN deterministic-scenario model | EXHAUSTIVE: 1,296 states, depth 66, 0 errors (fail-closed assertion + deadlock-free quiescence) | scripted host scenario: bad magic, oversize length, accept, cancel, reset, re-accept; worker/policy logic unchanged |
| SPIN nondeterministic model | NOT exhaustive on this host (>1.2e8 states memory-bound); bitstate supertrace COMPLETED: 30,628,045 states stored, 0 errors — PARTIAL coverage, not a proof | host + UART/SPI workers + sentinel, FIFO channels, cancel/reset |
| TLA+/TLC lifecycle model | COMPLETE: 6,481 generated / 1,080 distinct states, no error. Safety: TypeOK, FailClosed, FifoBound. Liveness: EventualService + TransferProgress + CancelTerminates + ServiceResumes | lifecycle abstraction; weak fairness WF(Validate/Complete/DrainResult) — permanent clock stop is outside the model |
| Fairness dependence (negative control) | WF(Complete) removed ⇒ TransferProgress VIOLATED with concrete counterexample | proves liveness genuinely depends on stated fairness |
| Leak negative controls | SPIN mutation fires at depth 9/53; TLC mutation violates FailClosed in 26 states; cobra rule fires at exact injected line | non-vacuous controls throughout |
| bitwuzla third-solver cross-check | policy accept equivalence UNSAT both directions; 30-bit modular exactness UNSAT; wrap-hazard control SAT | same QF_BV encodings as Z3/cvc5 |

## Memory-efficiency measurements (same model, same depth cap, median of 3 runs, 60 s each)

| strategy | states stored | pan memory | peak RSS | states/s |
|---|---|---|---|---|
| baseline exhaustive | 9.1e7 | 6,235.8 MB | 6.41 GB | 1.52M |
| COLLAPSE compression | 6.3e7 | 3,566.8 MB | 3.66 GB | 1.06M |
| bitstate (-w26) | 30.6M | 170 MB RSS | 0.17 GB | — |

Per-state memory −17.6% to −19.7% (measured twice under different time
budgets); peak RSS −41.7% to −42.9%; throughput −30%. These are HOST-VM
verification resource measurements — they say nothing about the chip's own
SRAM or PPA.

## Cobra / tgrep structural rules (pattern-level, NOT sound static analysis)

1. Reject-path data-pin exclusion (control-plane DON/RDY excepted): baseline 0
   violations; injected TX_MASK leak detected at exact line.
2. WIDTH: `(int32_t)` casts confined to timer comparisons: PASS both firmware
   programs; injected stray cast detected.
3. ORDER: `push_fifo{2,3}` precedes `pin_high(DON_MASK)` in completion paths:
   PASS; removal mutant detected.
A/B vs grep-only on the same task: identical verdicts on baseline and mutant;
grep-only ~21x faster for this narrow task; cobra adds lexical robustness
(comment/string exclusion). Token/cost savings: NOT_MEASURED.

## Modex extraction (C → Promela)

| C function | extracted | correspondence |
|---|---|---|
| `payload_words()` | yes (P5.30) | magic/op/len decision chain visible as generated `c_expr` mappings; matched by inspection |
| `uart_rx_byte()` timeout/cancel skeleton | yes (P5.31) | loop + cancel + modular timeout compare extracted; hardware deps (aclk_counter, gpio) abstracted as stubs |

Limits: modex's parser is C89 (C99 declaration-in-for unsupported);
declaration-initialized locals produce instrumentation warnings; hardware
register accesses are stubbed; extraction covers two local functions only —
NOT a C-to-RTL refinement proof.

## Reproduction

- `spin -a aegis_spin_det.pml && cc -O2 -o pan pan.c && ./pan -n` — exhaustive scenario check
- `./pan -DBITSTATE build` variant: bitstate partial coverage
- `java -jar tla2tools.jar -config AegisTxn.cfg AegisTxn.tla` — TLC lifecycle verification
- `bitwuzla bw_policy.smt2` etc. — SMT cross-checks
- `python3 cobra_rule.py sw/aegis12_uart/main.c sw/aegis12_spi/main.c` — structural rules

Tools: SPIN 6.5.2+dfsg-1 (Ubuntu jammy), TLC v1.8.0 (official tla2tools.jar),
bitwuzla 0.9.1 (oss-cad-suite), Cobra v5.4 (Caltech BSD-style license),
Modex v2.11 (spinroot open-source). All licenses verified at ingestion.
