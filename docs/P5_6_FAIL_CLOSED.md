# P5.6 fail-closed recovery contract (v1.2 workers)

Scope: `sw/aegis12_uart`, `sw/aegis12_spi`. Simulation and reference-model
evidence only; nothing here was run on hardware.

## Problem closed

A header with a wrong magic byte carries no trusted length, so the worker
cannot know where the request ends. Before P5.6 the worker reported
`ERR_BAD_MAGIC` and went back to reading the request bank; the words that
followed were read as the next header. A payload shaped like a valid
request was executed on the pins before the host could see the rejection
(P5.5 X1: CS 2, SCK 64, MOSI 16 edges).

## Contract

| State | Worker behaviour |
|---|---|
| NORMAL | v1.2 behaviour, unchanged. Rejections with a valid magic discard exactly `payload_words` words and the stream continues. |
| bad magic seen | No pin activity. Push one word `(txn_id << 16) \| (ERR_BAD_MAGIC << 8)`, raise DONE, enter FAULT. |
| FAULT | Never reads the request bank, pushes nothing, pins stay idle (UART TX high, READY low; SPI CS high, SCK low). No exit from inside the worker. |

The worker does not discard words, does not search for a magic byte and
does not guess a length. If the result bank is full when the status is
pushed, the worker blocks in the push and is not reading requests either.

### Host recovery

1. Stop writing requests to that worker.
2. Restart that worker's core and clear its request and result banks
   (`Client.restart_core_and_clear(core, request_bank, result_bank)`:
   `sfr_ctrl` restart bit, then `sfr_fifo_clr`).
3. Wait 4096 fclk; check both bank levels are 0 and the pins are idle.
4. Resume requests.

There is no acknowledge signal in BIO for this; step 3 is the readiness
definition. Read the rejection word before step 2 if it is needed: step 2
erases it. Clearing only the request bank leaves the worker in FAULT.
Restarting the core while leaving an unread result in the result bank
makes that word appear in front of the next request's result (negative
control M5), so both banks must be cleared.

The other worker, its banks and its pins are not touched by recovery.

## Firmware change

Seven lines in each of `sw/aegis12_spi/main.c` and `sw/aegis12_uart/main.c`:
after the status is computed, `ERR_BAD_MAGIC` pushes the status word,
raises DONE and enters `for (;;) wait_quantum();`. No other path changed.
The UART worker had the same defect (pre-fix binary: 20 TX edges from a
crafted payload) and gets the same rule.

Host: `host/v12/run_v12.py` T3 now recovers with restart + both banks
instead of a request-bank clear.

## Verification layers

Each row is a separate claim. A PASS in one row says nothing about another.

| Layer | Artefact | What it shows | What it does not show |
|---|---|---|---|
| Contract | `evidence/p5_6/fail_closed/EXPERIMENT_FROZEN.md` | States, recovery order, tests and gates, written before the change | — |
| Lean 4 | `formal/AEGIS_P56_body.lean`, `tools/lean_p56.sh` | 13 theorems on a list-based worker model: latch, no decision in FAULT, recovery, agreement with the P5 `parse` model on good-magic streams, two-worker independence as a model invariant | Timing, pins, FIFO capacity, the firmware binary |
| Hardcaml | `formal/hardcaml/aegis_recovery.ml`, `sim_recovery.ml` | Word-serial reference FSM; Cyclesim agrees with an independent list model on seeded random streams | Same as above |
| Emitted RTL | `rtl-ref/p5_6/`, `formal/p5_6/recovery_props.v`, `tools/p5_6/rtl_recovery_formal.sh` | Bounded model check, k-induction and cover on the emitted Verilog; four broken variants as negative controls | Not the BIO RTL; not the firmware |
| Firmware binary | `tools/p5_6/fail_closed.py` | The built `.bin` files on the unmodified BIO RTL in bio-sim, pin edges read from the simulator monitor | Silicon |
| Host / multicore | same runner, `make judge-demo` | Recovery sequence, concurrent UART/SPI, existing 25 checks | — |
| Independent decode | `tools/p5_6/pavona_recheck.py` | Pavona `uart_rx` receives exactly the expected bytes over whole fault/recovery runs | — |

The link between the models and the firmware is by test: the same input
classes are run on the firmware binary and its observed result words and
pin edges are compared with the contract. There is no proof that the C
code refines the Lean or Hardcaml model.

## Reproduce

```sh
make fw12
make fault-isolation        # about 3 minutes
python3 tools/p5_6/fail_closed.py --run-dir evidence/p5_6/fail_closed/<new-dir>   # full suite
tools/p5_6/rtl_recovery_formal.sh <out-dir>
```

Results of the recorded runs: `evidence/p5_6/P5_6_RESULT.md`.

## Limits

- Simulation only. No board, no silicon.
- A restart during an accepted transfer returns the pins to idle and
  produces no late result in the tested case (one timing point, length 16).
  The device on the bus sees a truncated transfer.
- FAULT is program control flow, not a hardware lock. A host that can
  restart the core can also load different firmware.
- Recovery timing was tested at the points listed in the frozen file, not
  swept.
- The 4096 fclk readiness wait is a tested value, not a derived bound.
