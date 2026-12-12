# Static Analysis Sweep — Clang Static Analyzer & Cppcheck

Date: 2026-12-12. Scope: champion UART firmware, SPI firmware, and all host
fuzz/scenario harnesses, compiled in the host-model configuration.

| Analyzer | Version | Targets | Findings |
|---|---|---|---|
| Clang Static Analyzer (`clang --analyze -ffreestanding`) | clang 14.0.0 | UART fw, SPI fw, bio_host.c, fuzz_main.c | 0 warnings |
| cppcheck (`--enable=warning,performance,portability`) | 2.7 | both firmwares + fuzz/ni/sat/scen harnesses | 0 findings |

Negative controls (proving the analyzers actually fire on this toolchain): a
scratch file with an uninitialized read, a null-pointer dereference, and an
out-of-bounds array access produced 4 Clang warnings and 2 cppcheck errors.

Scope notes: analysis ran on the host-model compilation of the firmware; it
does not model BIO FIFO hardware semantics beyond the harness. Frama-C and
KLEE were NOT used — no binary packages exist for this environment and a
long source build was prohibited by the time budget; they are reported as
BLOCKED, not as used.

This is a bug-finding sweep, not a proof of absence of defects.
