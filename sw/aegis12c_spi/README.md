# aegis12c_spi: candidate, not promoted

Copy of `sw/aegis12_spi` with one change: the transmit byte is masked with
`& 0xFFu` before the narrowing cast, so CBMC `--conversion-check` has
nothing to report. The built binary is byte-identical to `aegis12_spi`.
The demos and tests use `aegis12_spi`. Replacing it needs an owner decision.
