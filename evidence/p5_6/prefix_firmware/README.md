# DEFECT REPRODUCTION ONLY: do not use these binaries

`aegis12_uart.bin` and `aegis12_spi.bin` are the worker binaries from before
the fail-closed fix. After a header with a wrong magic value they treat the
following payload words as a new request; the SPI binary then puts 4
unauthorised bytes on the pins. Scenarios F16 and F17 of
`tools/p5_6/fail_closed.py` load them on purpose and are expected to report
`FAIL` (that is the reproduction). They also contain the timer-wrap defect.
