# aegis12c_uart: candidate, not promoted

Copy of `sw/aegis12_uart` with one change: the transmit byte is masked with
`& 0xFFu` before the narrowing cast, so CBMC `--conversion-check` has
nothing to report. The built binary is byte-identical to `aegis12_uart`.
The demos and tests use `aegis12_uart`. Replacing it needs an owner decision.
