# Third-party files (unmodified copies)

Source: https://github.com/pavona/pavona at commit
`db22a6758ef71fb8d131a5d34b22210c15d3ac6e`. License: Apache-2.0 (`LICENSE`,
`NOTICE` in this directory). Each file was compared byte-for-byte with the
upstream file at that commit on 2026-12-10; `SHA256SUMS.txt` lists the
hash and the upstream path.

| File | Role in `aegis_gate` |
|---|---|
| `prim_fifo_sync.sv`, `prim_fifo_sync_cnt.sv`, `prim_count.sv`, `prim_count_pkg.sv`, `prim_util_pkg.sv` | request and result banks (`Secure=1`, duplicated pointers) |
| `prim_rst_sync.sv`, `prim_flop_2sync.sv`, `prim_flop.sv`, `prim_buf.sv`, `prim_mubi_pkg.sv` | reset synchroniser (generic technology primitives) |
| `prim_assert*.sv[h]`, `prim_fifo_assert.svh`, `prim_flop_macros.sv` | include files; with `-DSYNTHESIS` the assertion macros expand to nothing, so the upstream FIFO assertions are **not** evaluated in any P5.9 run |

Used in: RTL simulation, SymbiYosys, ECP5 synthesis, SG13G2 synthesis.
