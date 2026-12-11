# DEFECT REPRODUCTION ONLY: do not use this firmware

This is the uart worker as it was before the timer fix. Its `wait_until()`
compares the 30-bit BIO cycle counter with 32-bit signed arithmetic, so a
wait that crosses the counter wrap (every 2^30 counts) never ends and the
worker stops answering. It is kept so that the hang can be reproduced
(`tools/p5_13/wrap_matrix.py`, `tools/p5_13/wrap_recover.py`,
`tools/p5_12/clock_wrap_sim.py`). The corrected worker is
`sw/aegis12_uart`.
