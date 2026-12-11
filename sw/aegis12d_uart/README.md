# aegis12d_uart: candidate, not promoted

Copy of `sw/aegis12c_uart` with one change: deadline comparisons are done
modulo 2^30, because `aclk_counter()` is a 30-bit counter. The original
32-bit signed comparison never becomes true when a deadline crosses the
counter wrap (see `evidence/p5_12/CLOCK_WRAP_FINDING.md`).
The demos and tests use `aegis12_uart`. Replacing it needs an owner decision.
