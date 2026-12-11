# AEGIS-BIO: fail-closed, policy-checked UART/SPI transactions on the BaoChip BIO cores

**Simulator only.** Every result here comes from the BIO simulator
([bio-sim](https://github.com/baochip/bio-sim), the BIO RTL in Verilator) or
from open EDA tools. Nothing ran on a Dabao board, on an FPGA board or on
silicon. Full list of what is not covered: [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md).

Demo video (2 min 54 s, captioned, silent): `demo/demo.mp4` if it is present
in this repository, otherwise the link given with the submission.

## 1. The problem

A BIO core bit-bangs UART or SPI from a small program that reads words from
a FIFO. Whatever the host writes into that FIFO becomes pin activity unless
the BIO program refuses it. A corrupted or hostile word stream therefore
reaches a peripheral directly.

## 2. What AEGIS-BIO does differently

The check sits inside the BIO program, in front of the pins, and it fails
closed:

- Every request has a header (magic, opcode, protocol, endpoint, length,
  timeout, transaction id). The worker checks all of it before the first
  pin edge and answers every request with exactly one status word.
- The payload of a rejected request is discarded, never transmitted.
- After a header with a wrong magic value there is no trustworthy request
  boundary any more. The worker reports once, reads nothing further and
  moves no pin until the host restarts the core and drains both FIFOs.
- The repository keeps two defects we found in our own firmware, with the
  old binaries or sources, so each failure can be reproduced next to its
  fix (sections 5 and 6).

We did one web search for comparable BIO projects and found none with a
transaction policy layer; that is not a survey.

## 3. UART/SPI policy enforcement

```
 host --words--> FIFO0 -> core0 UART worker -> TX pin      -> FIFO2 -> status
      --words--> FIFO1 -> core1 SPI worker  -> CS/SCK/MOSI -> FIFO3 -> status
```

- Format and policy: `spec/transaction_spec_v1_2.json`, design notes in
  `docs/V1_2_DESIGN.md` and `docs/P5_6_FAIL_CLOSED.md`.
- Firmware: `sw/aegis12_uart/main.c`, `sw/aegis12_spi/main.c` (C, built with
  Zig for the BIO cores). Operations: transfer, ping, cancel, RX timeout.
- Host side: drivers, a Python model written independently of the firmware,
  and UART/SPI wire decoders that check the simulator's pin captures
  (`host/`).

## 4. Multicore layout

| BIO core | Program | Role |
|---|---|---|
| 0 | `sw/aegis12_uart` | UART worker |
| 1 | `sw/aegis12_spi` | SPI worker |
| 2 | `sw/aegis12_sentinel` | watches FIFO levels, raises an alarm pin when a worker stalls |
| 3 | heartbeat | toggles one pin; no policy role |

The workers share no state; each has its own request and result FIFO. The
four-core run checks that the worker results equal those of the two-core
run.

## 5. The timer-wrap defect: found, reproduced, fixed

- The BIO cycle counter is 30 bits wide (`rtl/bio_bdma.sv` in bio-sim). Our
  worker timers compared it with 32-bit signed arithmetic. A wait that
  crossed the wrap (every 2^30 counts: about 15 s at the 70 MHz our configs
  use, about 1.5 s at bio-sim's default 700 MHz) never ended.
- It showed up when the firmware was run natively on the host with the
  counter near the wrap, and a CBMC run with a wrapping clock fails in the
  same loop. It was then confirmed in bio-sim: the worker stops answering
  and the SPI pins stay mid-transfer. No earlier test ran long enough to
  reach the wrap.
- Fix: compare modulo 2^30 (bit 29 of the difference is the sign). Valid for
  waits shorter than 2^29 counts; the policy accepts at most 1,000,000.
- `sw/aegis12_uart` and `sw/aegis12_spi` carry the fix. The earlier sources
  are kept as `sw/aegis12_prewrap_*` and are **for reproducing the defect
  only**.
- Details: `evidence/p5_12/CLOCK_WRAP_FINDING.md`,
  `evidence/p5_13/CLOCK_WRAP_QUALIFICATION.md`.

The first defect (4 unauthorised SPI bytes after a bad-magic header) is
described in `docs/P5_6_FAIL_CLOSED.md`; its binaries are in
`evidence/p5_6/prefix_firmware/`, also for reproduction only.

## 6. Quick demo

Requirements: Linux, Docker, git (to fetch bio-sim), Python 3.12,
`pip install ziglang==0.15.2`, GNU make, `riscv64-linux-gnu-objdump`
(binutils). For the model checks inside the judge demo: Lean 4 (elan),
OCaml with Hardcaml (opam switch `aegis`), Yosys.

Run the steps in this order from the top of the tree. A git checkout of
this repository is not required.

```sh
# 1. BIO simulator, pinned
git clone https://github.com/baochip/bio-sim .upstream/bio-sim
git -C .upstream/bio-sim checkout 7e9c9615e1c900c7ddae1c4645a87078b217abc3
(cd .upstream/bio-sim && docker build -t bio-sim:latest .)
make sim-p5            # patched copy with driven-mode FIFO access -> image bio-sim:aegis-p5

# 2. firmware and reference model
make fw fw-spi fw-spi-b1 fw12
(cd sw && python3 -m ziglang build -Dmodule=aegis12_prewrap_uart && python3 -m ziglang build -Dmodule=aegis12_prewrap_spi)
(cd formal/hardcaml && opam exec --switch=aegis -- dune build)

# 3. demos
make judge-demo        # about 5 min: 25 rows, all PASS expected
make fault-isolation   # about 2 min: first defect reproduced on the old binaries, fixed firmware PASS
python3 host/v12/run_four_core.py --out build/four_core   # about 2 min, "verdict": "PASS"
python3 host/v12/run_v12.py --only T8 --output-root build/t8   # about 25 min, concurrent UART+SPI, 300 requests per worker, twice
```

One judge-demo row (T8) is marked `REUSED`: it cites the stored result of
the 25-minute run (`evidence/p5_14/t8_candidate/record.json`) and passes
only if the firmware binaries, host scripts, config and simulator patch in
your tree have the SHA-256 values recorded there. The last command above
runs T8 itself.

Timer wrap:

```sh
# test model: one changed RTL line starts the counter 4,000,000 counts
# before the wrap (image bio-sim:aegis-p513-seed). Not a 2^30-cycle run.
tools/p5_13/build_seed_sim.sh
python3 tools/p5_13/wrap_matrix.py build/wrap_fixed aegis12_uart aegis12_spi 30000 3000 560 0                  # every request answered
python3 tools/p5_13/wrap_matrix.py build/wrap_prefix aegis12_prewrap_uart aegis12_prewrap_spi 30000 3000    # earlier firmware stops
python3 tools/p5_13/wrap_recover.py build/wrap_recover aegis12_prewrap_uart aegis12_prewrap_spi 30000       # stop, restart, recovery

# native: idles the simulator to just before count 2^30, about 70 min per run
FW_UART=aegis12_prewrap_uart FW_SPI=aegis12_prewrap_spi \
  python3 tools/p5_12/clock_wrap_sim.py SPI build/wrap_prefix_spi 20000   # "completed": false
python3 tools/p5_12/clock_wrap_sim.py SPI build/wrap_fixed_spi 20000      # "completed": true
```

## 7. Verification results and their limits

| Layer | Result | Scope |
|---|---|---|
| Firmware in bio-sim | judge demo 25 rows PASS; fail-closed scenarios F01-F15 PASS; F16/F17 reproduce the first defect on the old binaries; four cores together PASS; concurrent run T8 PASS, two runs with identical transcripts | simulation |
| Timer across the wrap | corrected firmware answers every request in the seeded-counter sweeps (transfer, ping, reject, cancel, reset, timeout, concurrent); earlier firmware stops; native 2^30 runs: corrected completes, earlier does not | mostly a test model; native runs cover one 4-byte transfer per worker |
| Timer comparison | CBMC lemma holds; the same lemma fails for the earlier comparison | bounded lemma on the comparison only |
| C worker source | CBMC, 2 requests, hand-written environment | bounded; see limitations |
| C source against RTL gate | 2,000 request streams under ASan/UBSan, 0 mismatches | testing, not a refinement proof |
| Specification | Lean 4 theorems | model only |
| Reference FSM | Hardcaml model against the Python model | simulation |
| RTL gate | PDR proofs under a reset assumption; mutation testing detects 176 of 199 mutations (88.4 %) | supporting material |

Not achieved: board or silicon run; C-to-RTL refinement proof (`NOT_PROVEN`);
EQY equivalence (`FAIL`); top-level BMC (`TIMEOUT`); stopped-clock and
multiple-wrap tests (`NOT_RUN`); ASIC tape-out qualification (`NOT_READY`).
See [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md).

## 8. Open-source projects used

Copied into this tree (unmodified, Apache-2.0): build files from
[bio-sim](https://github.com/baochip/bio-sim) and leaf modules from
[Pavona](https://github.com/pavona/pavona).
Exact files, pins and licences: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

Used as tools, not redistributed:

| Tool | Used for | Link |
|---|---|---|
| bio-sim, BIO RTL | the simulator every firmware result comes from | https://github.com/baochip/bio-sim |
| Zig | C firmware build for the BIO cores | https://ziglang.org |
| Verilator | simulator engine, RTL gate simulation and coverage | https://www.veripool.org/verilator/ |
| Yosys, SymbiYosys, MCY, EQY | synthesis, BMC/PDR, mutation testing, equivalence attempts | https://github.com/YosysHQ |
| CBMC | bounded model checking of the C sources | https://www.cprover.org/cbmc/ |
| Lean 4 | theorems about the policy model | https://lean-lang.org |
| Hardcaml (OCaml, dune, opam) | reference FSM | https://github.com/janestreet/hardcaml |
| Hypothesis | property-based tests | https://hypothesis.readthedocs.io |
| Icarus Verilog | netlist simulation | https://github.com/steveicarus/iverilog |
| nextpnr, Project Trellis | ECP5 place and route | https://github.com/YosysHQ/nextpnr |
| OpenROAD-flow-scripts, IHP Open PDK, KLayout | ASIC block flow, DRC, LVS | https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts , https://github.com/IHP-GmbH/IHP-Open-PDK , https://www.klayout.de |
| Z3, Yices | SMT back ends | https://github.com/Z3Prover/z3 , https://yices.csl.sri.com |
| Docker, FFmpeg, ImageMagick | simulator container, demo video | https://www.docker.com , https://ffmpeg.org , https://imagemagick.org |

## 9. Roadmap to a real BaoChip board

Nothing below has been done.

1. Load the two workers with the BaoChip BIO loader on a Dabao board and
   repeat the judge-demo scenarios with a logic analyser on the pins.
2. Re-derive the UART bit timing for the board's real BIO clock and measure
   how often the counter wraps there.
3. Replace the host script with a Xous-side driver that performs the
   restart-and-drain recovery.
4. Connect a real SPI device instead of injected MISO data.
5. Give the fourth core a policy role (for example a second sentinel).
6. Repeat the fail-closed and wrap scenarios on hardware, including a
   stopped clock.

## Licence and attribution

Apache License 2.0: [`LICENSE`](LICENSE), [`NOTICE`](NOTICE). Scope and
third-party files: [`LICENSE_STATUS.md`](LICENSE_STATUS.md),
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). `SBOM.spdx.json` lists
every file with its hash, licence and class.
