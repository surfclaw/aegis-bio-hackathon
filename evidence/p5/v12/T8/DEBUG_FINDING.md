# T8 cancelled-UART input carryover

The preserved third failed T8 iteration stopped at UART transaction 70. Its expected RX payload was `6e1f153880cdb2` (words `0x38151f6e`, `0x00b2cd80`); the observed words were `0x3c151d6e`, `0x00b2cddc`, followed by status `0x00460007`. The same UART/SPI transaction pair passed in isolation in `iteration3_failures/T8/debug_pair70/`.

The preceding UART transaction 68 was cancelled after four bytes. The host had already queued the complete RX byte sequence through `drive_uart_rx`, while the worker returned at a byte boundary on cancel. Thus future UART input edges were still scheduled when the next transaction began. `host/v12/driver.py` now limits the queued RX sequence for a cancelled plan to `cancel_after_bytes + 1`, leaving no later transaction's payload queued behind cancellation.

After that change, T5's UART cancellation followed by same-worker recovery passed, and T8 completed twice with 300 transactions per worker per run, matching transcripts, and no model or wire-decode mismatches. The final evidence is `T8/verdict.json`, `T8/run1/transcript.log`, and `T8/run2/transcript.log`. The prior failure and isolated control remain under `iteration3_failures/T8/`.
