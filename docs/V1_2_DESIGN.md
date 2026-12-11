# AEGIS-BIO v1.2 CANDIDATE — DESIGN (lead-authored, authoritative for P5)

Branch: `p5/v1.2-hardening`. Frozen baseline: tag `v1.1.0-baseline` = 59a2ef9 (never modified).
v1.1 spec/firmware/tests stay byte-identical and must keep passing (UART 7/7, SPI 8/8, MC 10/10).
All v1.2 artifacts are NEW files (spec/transaction_spec_v1_2.json, sw/aegis12_*, host/v12/*, configs/v12_*).

## 0. Hardware facts established from RTL + experiments (2026-12-04)
- F1 FIFO capacity = 9 words/bank (regfifo: 8-entry syncfifo + 1 output register; level = level0 + readable_1).
- F2 Core push to a full bank STALLS the core (bio.sv:457 stall on write-to-full) — no data loss.
  Experiment configs/p5_fifo_stall_resume.jsonc: sat_probe12 status word 0x10010008 was NOT lost; it was
  held by the stalled core and delivered right after the host drained (DONE rose at cyc 200001).
  => P3 report "12 in, level 9, 1 word lost" was WRONG: data loss = 0; it was backpressure.
- F3 Host APB write to a full bank is SILENTLY DROPPED (regfifo wrport_we = we & writable).
  Experiment configs/p5_fifo_host_overflow.jsonc (no core running): 12 writes -> level 9, words
  0x1000..0x1008 kept, 0x1009..0x100B dropped (tail drop). Host-side flow control is mandatory.
- F4 x30 read stalls iff event_mask!=0 && (event_mask & aggregated_events)==0 (bio_bdma.sv:2128).
  Polling with event_mask=0 never stalls. Cores can set/clear event bits [23:0] only; bits [31:24] are
  FIFO-level comparators configured by host (sfr_elevel nibble i, sfr_etype {gt,eq,lt} masks; i=2*bank+slot).
- F5 Event set/clear from host+4 cores go through priority_demux (host > core0 > core1 > core2 > core3);
  simultaneous set (or clear) strobes in one aclk cycle => only the highest-priority one applies; the
  others are silently lost (no stall). Same mux style for FIFO writes to the SAME bank => never share a
  bank between writers. Mitigation: set-and-verify loop (write, read x30, retry until bit observed).
- F6 GPIO inputs (x21 read) come from pad pi; in bio-sim gpio_in is only driven by injects, so a core
  CANNOT observe another core's output pins. Sentinel cannot verify pin silence; it can observe
  event bits, FIFO-level event bits and its own clock (x31).
- F7 Host can: core restart (sfr_ctrl restart bits), FIFO clear (sfr_fifo_clr 0x48, per-bank mask),
  set/clear events (sfr_event_set 0x38 / sfr_event_clr 0x3C), read sfr_event_status 0x40, sfr_flevel 0x0C.

## 1. Bank / core / pin map (v1.2)
| core | role | request bank | result bank | pins |
|---|---|---|---|---|
| 0 | UART worker | 0 | 2 | TX20 RX19 READY18 DONE17 |
| 1 | SPI worker | 1 | 3 | SCK21 MOSI22 MISO23 CS24 READY26 DONE27 |
| 2 | Runtime Sentinel | none | none | ALARM28 |
| 3 | unused (not used for its own sake) | | | |

## 2. Transaction format: unchanged from v1.1 (header w0/w1/w2, payload, result data+status).
Policy chain: unchanged (frozen v1.1 order/rules). New status code: ERR_CANCELLED = 10.

## 3. Back-to-back stream rules (workers loop forever; idle = blocked on header pop)
- Wire payload rule (host contract AND firmware discard rule, core-independent):
  payload_words(w0,w1) = ceil(len/4) if magic==0xA5 and opcode in {1,3} and 1<=len<=16, else 0.
- Accepted xfer: pop payload, transfer, then push ceil(len/4) data words + status (v1.1 format).
- Reject: status only, pins silent, discard exactly payload_words() words without interpreting them
  (keeps framing). Bad magic (P5.6): header untrusted, no boundary. The worker pushes one ERR_BAD_MAGIC
  status, raises DONE and stops reading its request bank (FAULT). It discards nothing and does not look
  for a next header. The host leaves FAULT only with Reset below (restart core + clear both banks);
  clearing the request bank alone is not a recovery. Contract and tests: docs/P5_6_FAIL_CLOSED.md.
- PING: status only.
- Results are pushed only AFTER the pin transfer completes (data held in registers/stack, max 4 words)
  so a result-bank stall can never corrupt a UART RX byte or stretch an SPI clock mid-transfer.
- DONE pin: low when a header is popped, high after the status word is pushed.
- Host flow control: before writing n words to a request bank, host reads sfr_flevel and writes only if
  level + n <= 8 (spec depth 8, conservative vs physical 9). Host drains result banks; n<=7 per txn.

## 4. Cancel / timeout / reset
- Cancel: host sets event bit 8 (UART) / 9 (SPI) via sfr_event_set. Worker clears its cancel bit
  (set-and-verify clear) right after popping a header; samples it at every byte boundary (and inside the
  UART RX start-bit wait). On cancel: stop at byte boundary, pins to idle (TX high / CS high, SCK low),
  pop+discard the not-yet-popped payload words of this txn, push ceil(len/4) data words (received so far,
  zero padded) + status ERR_CANCELLED with bytes_done. Cancel targets only the in-flight txn.
- RX timeout: ERR_RX_TIMEOUT as v1.1; worker returns to loop; next txn must succeed (recovery test).
- Reset: host restarts the core (sfr_ctrl restart) and clears its request+result banks (sfr_fifo_clr);
  worker re-inits pins to idle and waits for a header. Test: reset mid-transfer, then a new txn PASSes.

## 5. Runtime Sentinel (core 2) — monitoring + alarm only (NO forced GPIO blocking claimed)
Event bits (24 core-writable): 0 U_ACTIVE, 1 U_TX, 2 U_RX, 3 S_ACTIVE, 4 S_XFER, 8 CANCEL_U (host),
9 CANCEL_S (host), 16 SENTINEL_ALIVE, 17..19 alarm code, 20 ALARM_U, 21 ALARM_S, 23 ALARM_ANY.
Workers publish lifecycle with set-and-verify: ACTIVE set after accept (before first pin edge), phase
bits around pin phases, all cleared before pushing results. Rejected txns publish nothing.
Sentinel polls x30 with event_mask=0, timestamps edges with x31, checks:
- DEADLINE (code 1): U_TX phase > 100000 fclk, S_XFER phase > 100000 fclk (spec max 16B: UART TX
  16*5600=89600, SPI 16*8*560=71680). UART RX phase not deadline-checked (per-byte host timeout up to 1e6).
- ILLEGAL_TRANSITION (code 2): phase bit set while ACTIVE clear; U_RX before U_TX within a txn;
  ACTIVE cleared while a phase bit still set.
- RESULT_BACKPRESSURE (code 3): FIFO-level event bit for result bank 2 or 3 asserted (host configures
  fifo_event level 6 greater_than on bank2 slot0 -> bit 28, bank3 slot0 -> bit 30).
On alarm: set code + ALARM_U/S + ALARM_ANY (set-and-verify) and drive ALARM28 high (latched).
Host recovery is scripted by the test harness (restart worker core + clear banks), labelled as such.
Fault firmware for detection tests: SPI hang (ACTIVE+XFER then spin), UART illegal (U_RX without
U_ACTIVE/U_TX). Normal long run must produce ZERO alarms (false-positive check).

## 6. Host driver: bio-sim driven mode + patch layer
Upstream driven mode (sim_main.cpp handle_driven_line) lacks writes. Patch layer (tools/bio-sim-patch/,
applied at docker build into image tag bio-sim:aegis-p5, upstream checkout untouched, recorded in
PROVENANCE): add driven ops `fifo_write <bank> <w...>`, `peek <sfr_name>` -> `val <name> 0x........`,
`poke <sfr_name> <val>`. Host driver (Python, lock-step, deterministic) reacts to READY/CS, injects
UART RX / SPI MISO, enforces flow control via peek sfr_flevel, issues cancel/reset/fifo_clr, drains results.
Determinism: two runs -> identical transcripts.

## 7. Verification plan (independent): Python model (policy_model.py + wire rule + v1.2 stream model)
predicts per-bank result sequences; codecs decode TX/MOSI streams; long seeded random mixed run
(valid/invalid/PING/cancel/timeout), concurrent UART+SPI; v1.2 mutants (discard-skip, txn_id
corruption, cancel-ignore) must be detected.

## 8. REVISION R1 (2026-12-04) — software event bits [23:0] unusable in bio-sim
Evidence `evidence/p5/v12/event_path/`: E1 host `sfr_event_set` 0x100 -> `sfr_event_status` stays 0;
E2 core x28 set 0x10 -> x30 reads 0 (8 retries). Upstream examples only use FIFO-level events [31:24].
Root cause under investigation (RTL trace); until proven otherwise, v1.2 does NOT depend on bits [23:0]:
- Cancel = host-driven GPIO INPUT line (a real pad input): CANCEL_U = gpio_in 29, CANCEL_S = gpio_in 30, active high,
  level-sensitive. Worker samples it (x21 read) at byte boundaries / in the RX start-bit wait; it ignores the
  line while idle and requires it low before accepting the next header's transfer (host deasserts after reading
  the ERR_CANCELLED status). Replaces §4 event-bit cancel.
- Workers publish NO lifecycle event bits (§5 lifecycle bits and set-and-verify are dropped).
- Runtime Sentinel (core 2) uses only hardware FIFO-level comparators (bits [31:24], host-configured) + its own
  clock: REQUEST_STALL = a request bank stays non-empty longer than a deadline (worker hung/slow);
  RESULT_BACKPRESSURE = result bank level above threshold longer than a deadline. ALARM28 + result word in a
  sentinel report (design in a later handoff). It cannot see pins or other cores' state.
R1a: alarm code pins 13–15 (25–27 conflicted with SPI READY/DONE)
