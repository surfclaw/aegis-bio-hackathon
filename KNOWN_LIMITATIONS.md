# Known limitations

Status words: `NOT_RUN` (never executed), `NOT_PROVEN`, `FAIL`, `TIMEOUT`,
`ERROR`, `NOT_READY` are results, not omissions.

## Hardware

- BaoChip / Dabao board: `NOT_RUN`. FPGA board: `NOT_RUN`. Silicon: `NOT_RUN`.
- All firmware results come from bio-sim (the BIO RTL in Verilator) with
  `fclk_mhz` set to 70 in our configs. bio-sim's default is 700 MHz. UART
  bit timing in the firmware is calibrated for the 70 MHz setting; no other
  clock setting was tested.
- SPI MISO is injected by the host script, not by a device model. One SPI
  mode (0), one UART format, transfers of at most 16 bytes.
- The fourth BIO core only toggles a heartbeat pin.

## Timer

- The corrected comparison is valid for waits shorter than 2^29 counter
  counts. The longest wait the policy accepts is 1,000,000 counts.
- Runs across the real 2^30 wrap exist for one 4-byte transfer per worker
  at two offsets. All other wrap tests use a test model in which one RTL
  line is changed so the counter starts near the wrap; that is not a
  2^30-cycle run.
- Stopped clock: `NOT_RUN`. More than one wrap in a run: `NOT_RUN`.

## Verification of the firmware

- C source to RTL refinement: `NOT_PROVEN`. Firmware, Python model, Lean
  model, Hardcaml FSM and RTL gate are tied together by tests only.
- CBMC is bounded to 2 requests with a hand-written environment and clock
  model. On the earlier (pre-fix) worker source CBMC reports `FAILED` on one
  conversion check (an intended byte truncation). The UART worker with the
  first clock model also reports `FAILED`; it passes with a second clock
  model that was written after seeing that failure.
- Lean theorems are about the specification model, not about the C code.

## RTL gate (supporting material, not the entry)

- Front-end only: request FIFO, policy check, fail-closed latch, recovery,
  result FIFO. No UART/SPI engine, pins, timeouts or bus interface.
- Mutation testing (MCY): 176 of 199 mutations detected by the tests
  (88.4 %); 23 are not detected.
- For 22 of those 23 a PDR run shows the outputs are unchanged while their
  valid/grant qualifier is high (22 `PASS` including mutation 9). That is
  weaker than full equivalence and none is classified `EQUIVALENT`.
  Mutation 114 (an inverted clock pin): `ERROR`, the flow cannot handle it.
- EQY equivalence, RTL against synthesized netlist: `FAIL` (partition
  failures, cause not resolved). The netlist evidence is a sequential miter
  PDR under a reset assumption plus differential simulation.
- Top-level BMC to depth 40: `TIMEOUT` at depth 30, no counterexample.
- k-induction: `UNKNOWN`.

## FPGA and ASIC material

- ECP5 place and route and the IHP SG13G2 block flow are tool runs on the
  RTL gate. No bitstream was loaded on a board. Pins are not assigned to a
  board.
- ASIC tape-out qualification: `NOT_READY`. Block level only: no pads, ESD,
  seal ring, DFT or chip integration; fill is not reflected in extraction;
  one max-fanout violation on the clock root remains.
- GDS, bitstreams and other large build outputs are not in this tree.

## Reproduction

- The README was executed from a copy of this tree without git history on
  the development machine. It was not executed on a second, clean machine
  (`CLEAN_MACHINE_NOT_RUN`); Docker layer caches and installed tools were
  shared with the development environment.
- Only the commands in README section 6 were executed in this tree. The
  scripts for the formal, mutation, FPGA and ASIC work (`tools/p5_9` to
  `tools/p5_13`, `formal/`, `fpga/`, `asic/`) are included as they were
  used; they need further tools (OSS CAD Suite, CBMC, OpenROAD-flow-scripts,
  KLayout) and some expect result directories that are not in this tree.
- Novelty was checked with one web search only.
