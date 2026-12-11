# P5.9 formal checks of the hardware gate

Written after the runs (the frozen criteria file names this README; the
task list itself is `gate.sby`, which existed before the runs).

Design: one `aegis_gate_chan` (UART or SPI), request bank depth 4, result
bank depth 2 (the simulated and implemented top uses the module defaults),
bound to `gate_props.sv`. The reset synchroniser and the second channel are
not in this model. The policy oracle is `rtl-ref/policy_fsm.v`.

| Task | Engine | Kind |
|---|---|---|
| `bmc_*` | yosys-smtbmc + Yices | bounded, 40 steps from reset |
| `cover_*` | yosys-smtbmc + Yices | reachability of 9 cover statements, 40 steps |
| `prove_*` | yosys-smtbmc + Yices | k-induction, k = 12 |
| `pdr_*` | ABC `pdr` | unbounded (IC3) on this model |

Properties G1–G8 are described in comments in `gate_props.sv`.
Negative controls: variants M1–M5 from `tools/p5_9/gate_mutants.sh` must
fail `bmc_*`. Run: `tools/p5_9/gate_formal.sh <out_dir>`.

`miter.sby` / `miter_top.sv` (`tools/p5_9/miter.sh`): RTL against a
gate-level netlist of the whole `aegis_gate`, all outputs compared every
cycle after a 4-cycle reset and 3 settling cycles. `lec.eqy` is an EQY
attempt at the same question (see the result file for its outcome).
