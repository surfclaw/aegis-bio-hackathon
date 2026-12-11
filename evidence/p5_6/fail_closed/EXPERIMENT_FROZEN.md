# P5.6 fail-closed recovery — frozen contract, tests and gates

Written before the firmware change and before any P5.6 simulation.
Base `1e1a2db8fdac9e446cc7418478277b676202bd2c`. Simulation only: bio-sim
`7e9c9615`, image `bio-sim:aegis-p5`, fclk 70 MHz, core clock 7 MHz, host
sample quantum 256 fclk. Pin edges are read from the simulator monitor log
(GPIO 17, 27, 20, 21, 22, 24), not from the host driver.

## Contract (v1.2.1 candidate)

State per worker: `NORMAL` or `FAULT`.

- `NORMAL`: unchanged v1.2 behaviour. Rejections with a valid magic keep the
  trusted boundary `payload_words(w0, w1)` and the stream continues.
- On a 3-word header whose magic byte is not `0xA5`: the worker starts no
  protocol activity, pushes exactly one status word
  `(w1[31:16] << 16) | (ERR_BAD_MAGIC << 8)`, raises DONE and enters `FAULT`.
- `FAULT`: the worker never pops its request bank again, pushes nothing
  more, and leaves its pins at idle (UART TX high, READY low; SPI CS high,
  SCK low, MOSI low). `FAULT` is a control-flow state with no exit; if the
  status push blocks on a full result bank the worker is likewise not
  reading requests.
- Recovery (host, explicit): stop sending to that worker; restart that
  worker's core and clear its request and result banks
  (`sfr_ctrl` restart bits for that core, `sfr_fifo_clr` for the two banks;
  `Client.restart_core_and_clear`). No ACK signal exists; readiness is
  defined as both banks at level 0 and pins idle 4096 fclk after the
  restart. Any result word read after recovery belongs to a request written
  after recovery.
- Clearing only the request bank is not a recovery.
- The UART worker follows the same rule with banks 0/2 and core 0.

## Firmware under test

`fixed`: `sw/aegis12_spi`, `sw/aegis12_uart` after the change.
`prefix`: binaries built from the P5.5 tree, copied unchanged to
`evidence/p5_6/prefix_firmware/` (sha256 SPI `32a5a4fe…9d98`, UART
`37c156a7…7b5b`). Mutants (SPI worker unless noted), each must be detected
by at least one scenario below:

- M1 latch removed = `prefix` SPI binary.
- M2 `fc_consume`: in FAULT the worker keeps popping and dropping request
  words.
- M3 `magic_bypass`: the magic comparison is removed.
- M4 `relatch`: FAULT ends by itself after 500,000 fclk (aclk timer).
- M5 stale completion (host-side substitute, because the firmware has no
  completion path in FAULT): recovery that restarts the core and clears
  only the request bank while an unread result is pending.

## Scenarios

Unless stated, both cores run `fixed`; UART traffic is length 8 with data
from `random.Random(0xC600 + scenario_index)`; SPI data from the same
generator. "silent" = zero CS, SCK, MOSI edges (SPI side) or zero TX edges
(UART side) in the stated window. "pending n" = request bank level n.

| ID | Input to the faulted worker | Required observation |
|---|---|---|
| F01 | P5.5 X1: SPI bad magic len 16 + payload forming a valid SPI request (txn 0x77, len 4); then a valid PING without recovery; 4 UART requests alongside | one result word `0x00010100`; silent to end of pre-recovery window; pending 7; no further result; then recovery; SPI txn 2, 3 OK in order with exact data; UART 4/4 |
| F02 | SPI bad magic + payload forming a valid UART-style header | one result word; silent; pending 4 |
| F03 | SPI bad magic + payload `0xA5200000, 0x00550000, 0, 0xA5A5A5A5` (PING with repeated magic) | one result word; silent; pending 4 |
| F04 | two bad-magic SPI headers back to back | one result word (first txn id); pending 3 |
| F05 | bad-magic w0 only, wait 200,000 fclk, then 2 more words | no result and silent while truncated; then one `ERR_BAD_MAGIC` |
| F06 | valid SPI header len 8 with 1 of 2 payload words; wait 200,000; recovery; valid SPI txn 2 | no result, silent before recovery; after recovery banks 0/0; first result is txn 2 OK |
| F07 | valid len 1; valid len 16; len 17; len 0 (each with its contract payload); then valid len 8 | OK, OK, `ERR_BAD_LENGTH` ×2, OK in order without recovery; rejects silent |
| F08 | F01 input; result not read for 500,000 fclk while a PING is added | silent; result level 1 throughout; word `0x00010100` when read |
| F09 | result bank 3 pre-filled by the host until `sfr_flevel` stops rising; F01 input; wait 300,000; host drains | silent; request level does not fall below the stray-payload count; after drain the last word is `0x00010100`; no later word |
| F10 | bad magic + valid SPI request, no recovery, 2,000,000 fclk | one result; silent; pending unchanged at start and end |
| F11 | bad magic; `sfr_fifo_clr` request bank only; valid SPI request; 600,000 fclk | no second result; silent; pending 5 |
| F12 | three rounds of (bad magic + crafted payload, recovery, two valid SPI requests) | each round: one reject word, silent, then 2 OK results with matching ids and data |
| F13 | F01 input; recovery issued (a) while UART TX frames are on the pin, (b) while UART is receiving (READY high), (c) UART idle | UART results and TX decode exact in all three; SPI txn 2 OK |
| F14 | UART mirror of F01: UART bad magic len 16 + payload forming a valid UART request; SPI valid transfers alongside; recovery of core 0 issued while an SPI transfer is on the pins | UART: one result, TX silent, pending; SPI results and MOSI decode exact; after recovery UART txn 2, 3 OK |
| F15 | valid SPI len 16; restart+clear when SPI READY is high (mid-transfer); valid SPI txn 2 | after 4096 fclk CS high, SCK low, READY low, banks 0/0; exactly the idle-return edges, no new CS fall before txn 2; first result is txn 2 OK |
| F16 | `prefix` SPI binary with F01 input (no PING) | reproduces P5.5: CS 2, SCK 64, MOSI 16 edges and result `0x00770004` |
| F17 | `prefix` UART binary with the F14 UART input | records TX edges and extra result words (baseline, no threshold) |

Mutant runs: M1–M4 on F01 and F10; M5 on a variant of F08 where recovery
is issued with the reject word unread. A mutant is DETECTED when the
scenario verdict is FAIL; the reason is recorded.

## Gates

G1 unauthorized SPI transaction starts on F01/F16-input with `fixed`: 0.
G2 results or pin edges from requests written in FAULT before recovery: 0
(F01–F05, F08–F12, F14). G3 post-recovery order and data exact (F01, F06,
F12–F15). G4 concurrent worker 100% correct in every scenario that runs
one. G5 judge-demo 25 rows PASS with v1.2 rows re-executed on `fixed`
firmware, plus this suite. G7 all five mutants DETECTED.

## Measurements

Unauthorized transaction count; non-idle pin edges in FAULT; normal SPI
latency (FIFO write to DONE rise) under the P5.5 R2 schedule, compared with
41,219–41,232 fclk (differences under 256 fclk not claimed); UART
throughput under the P5.4 C0 schedule; recovery cost in fclk from restart
write to first accepted request's DONE; `.bin` sizes before/after; wall
time.
