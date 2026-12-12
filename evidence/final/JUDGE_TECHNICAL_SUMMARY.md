# AEGIS-BIO — 3-minute technical summary for judges

## The security problem

A host CPU that talks to peripherals through plain GPIO/UART/SPI bit-banging
cannot enforce policy at the pin level: once firmware is buggy or
compromised, nothing stops it from driving any pin with any data at any
time. AEGIS-BIO moves the trust boundary into the BaoChip BIO I/O engine:
small per-pin-domain programs execute the protocol, and every observable
pin transition is gated by an explicit, checkable transaction contract.

## Why the BaoChip BIO is the differentiator

The BIO gives you independent programmable I/O cores with FIFO-coupled host
communication — enough machinery to implement UART/SPI framing *and* policy
enforcement inside the I/O layer itself, instead of trusting the host. We
run the UART worker, the SPI worker, a multicore isolation arrangement, and
a sentinel monitor on separate cores, and we verify that a fault in one
core never leaks pin activity or state into another.

## What was built and verified (all in the bio-sim simulator)

- UART and SPI transaction firmware with a strict 3-word header contract
  (magic, opcode, protocol, endpoint, length, timeout) and fail-closed
  rejection: exactly one status word, zero unauthorized pin transitions.
- A real SPI leakage defect in pre-fix firmware is reproduced as a
  negative control and shown fixed (fault-isolation suite: fixed firmware
  PASS, pre-fix firmware DEFECT REPRODUCED).
- A real 30-bit free-running counter wrap defect: the naive timeout compare
  breaks across wrap; the fixed firmware uses wrap-safe signed subtraction,
  verified at boundary values (0, 1, 2^30-1, 2^30) with the seeded-counter
  model, and shown non-regressing in the full judge demo.
- Formal methods: the policy function is proven in Lean 4 (no axioms for
  the core bounds theorem), implemented as a Hardcaml reference FSM, and —
  new in the final sprint — 8 local contracts proven exhaustively with
  hardcaml_verify (CNF UNSAT over the entire 2^96 input space), with a
  deliberately false control property correctly rejected.
- Scale: 1.85 million automated inputs across coverage-guided fuzzing
  (AFL++ + ASan/UBSan), property-based testing (Hypothesis), directed
  boundary scenarios and RTL cross-checks — zero violations on the champion
  firmware, with the mutant negative control firing 100% of the time.
- Mutation testing (MCY): 176/199 = 88.4% test-detection on the gate RTL;
  the sole surviving mutant now has a concrete detecting input witness.
- Reproduction: a judge can clone the public repo, build the pinned
  bio-sim Docker image, and run the same judge demo in under five minutes.

## Honest limits (stated, not hidden)

- Simulator-only: never executed on a physical Dabao/BaoChip board.
- Equivalence checking (EQY) FAILS at partition level for identified
  structural reasons; the whole-design output miter passes but is
  output-bounded, not full equivalence. The ASIC-netlist miter did not
  conclude within its solver budget.
- Full C↔RTL refinement is NOT proven; fuzzing evidence is host-model, not
  board execution. 21 of 199 mutations remain not test-detected.
- ASIC tapeout is not ready; FPGA not attempted.
