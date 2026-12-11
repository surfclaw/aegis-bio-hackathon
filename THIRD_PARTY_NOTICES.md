# Third-party notices

Copied into this repository:

| Component | Source | Pin | Licence | Where |
|---|---|---|---|---|
| Pavona primitive modules (synchronous FIFO, counter, reset synchroniser, flops, assertion include files), unmodified. The file headers name lowRISC contributors (OpenTitan project) as copyright holders | github.com/pavona/pavona | `db22a6758ef71fb8d131a5d34b22210c15d3ac6e` | Apache-2.0 | `rtl/p5_9/third_party/pavona/`, with `LICENSE`, `NOTICE` and file hashes |
| BIO firmware build files, unmodified: `sw/build.zig`, `sw/clang2rustasm.py`, `sw/map_regs.py`, `sw/bio_errata_check.py`, `sw/include/bio.h` | github.com/baochip/bio-sim | `7e9c9615e1c900c7ddae1c4645a87078b217abc3` | Apache-2.0 | `sw/`, licence text in `LICENSES/bio-sim-LICENSE` |
| Patch for bio-sim driven mode (own work against upstream) | github.com/baochip/bio-sim | `7e9c9615e1c900c7ddae1c4645a87078b217abc3` | upstream Apache-2.0 | `tools/bio-sim-patch/` |
| Test-model patch: one changed line of `rtl/bio_bdma.sv` (own change against upstream; context lines are upstream text) | github.com/baochip/bio-sim | `7e9c9615e1c900c7ddae1c4645a87078b217abc3` | upstream Apache-2.0 | `tools/p5_13/bio-sim-seed/` |

Used as tools, not redistributed: bio-sim and the BIO RTL (BaoChip), Zig,
Verilator, Icarus Verilog, Yosys, SymbiYosys, EQY, MCY, ABC, yosys-slang,
nextpnr, Project Trellis, OpenROAD-flow-scripts, IHP-Open-PDK, KLayout,
Lean 4, OCaml/Hardcaml/dune/opam, CBMC, Hypothesis, Z3, Yices, FFmpeg,
ImageMagick, Docker.
