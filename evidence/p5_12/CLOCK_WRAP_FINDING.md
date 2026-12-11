# P5.12 finding: worker firmware hangs when a wait crosses the 30-bit counter wrap

`CLOCK_WRAP_STATUS = DEFECT_CONFIRMED_IN_BIO_SIMULATOR (aegis12_uart, aegis12_spi); CANDIDATE_FIX_TESTED_NOT_PROMOTED (aegis12d_*)`

Simulation and model checking only. Not run on a board or on silicon.

## Defect

`aclk_counter()` returns the low 30 bits of register x31
(`.upstream/bio-sim/sw/include/bio.h`). Both workers wait with

```c
while ((int32_t)(now() - deadline) < 0) { }
```

When `deadline = t + n` exceeds `0x3FFFFFFF`, no 30-bit counter value makes
the 32-bit signed difference non-negative, so the loop never ends. The
worker stops in the middle of a transfer and never pushes a result.

- At 70 MHz the counter wraps every 2^30 cycles, about 15.3 s.
- A transfer is exposed if one of its waits straddles the wrap. A 4-byte
  transfer takes about 21,000 cycles (SPI) or 46,000 cycles (UART), so
  roughly 2 to 4 in 100,000 start times are affected for that length.
- No earlier test reached the wrap. The longest run, T8, ends at cycle
  22,448,896.
- The Sentinel (`sw/aegis12_sentinel`) already masks its elapsed time to 30
  bits and is not affected. The heartbeat does not read the counter.
- Recovery after the hang was not tested. The existing restart path
  (`restart_core_and_clear`) is the expected way out, but that is an
  inference.

## Evidence

| Step | Firmware | Result | Location |
|---|---|---|---|
| CBMC, wrapping clock | `aegis12c_spi`, `aegis12c_uart` (same binaries as `aegis12_*`) | FAILED: wait-loop unwinding assertion and signed conversion | `CBMC_CANDIDATE_RESULTS.md` |
| Native build (GCC, ASan/UBSan), counter started at `0x00001000` | `aegis12_spi`, `aegis12_uart` | transfer completes | `clock_wrap/native_original.txt` |
| Native build, counter started at `0x3FFFF000` and `0x3FFFFF00` | `aegis12_spi`, `aegis12_uart` | HANG (no exit after 2^26 clock reads) | same file |
| **bio-sim**, 4-byte transfer at cycle 0 | `aegis12_spi`, `aegis12_uart` | completes, status 0 | `clock_wrap/sim_SPI`, `sim_UART` |
| **bio-sim**, same transfer submitted at cycle 1,073,738,824 (3,000 before 2^30) | `aegis12_spi`, `aegis12_uart` | **does not finish**: no result after 2,000,000 cycles, and none 2,000,000 cycles later | same directories |

In the SPI run `gpio_out` stays at `0x04500000` after the hang, different
from the idle value `0x09100000`: the bus pins are left in a mid-transfer
state.

The native build uses the host model `formal/p5_12/c_rtl/include/bio.h`
with `-DWRAP30_T0=<start>`; it is not the BIO hardware.

## Candidate fix (not promoted)

`sw/aegis12d_uart`, `sw/aegis12d_spi`: copies of `aegis12c_*` with

```c
static inline uint32_t before(uint32_t deadline) {
    return (now() - deadline) & 0x20000000u;
}
```

used by `wait_until` and by the UART receive timeout. Valid for waits
shorter than 2^29 counts; the largest request timeout the policy accepts
is 1,000,000.

| Check | Result | Location |
|---|---|---|
| Native, counter started at 6 values from `0x00001000` to `0x3FFFFFC0` | completes in all 12 runs, same output as at `0x00001000` | `clock_wrap/native_candidate_d.txt` |
| bio-sim, transfer at cycle 0 and at cycle 1,073,738,824 | both complete, status 0, 4 bytes; SPI latency 21,504 cycles both times | `clock_wrap/sim_d_SPI`, `sim_d_UART` |
| bio-sim T1 (16 UART), T2 (16 SPI) with rejects, T4 timeout | worker results equal to `aegis12` (signature `24595f9b…37c5`); T4 compared separately, equal, RX timeout latency 111,872 cycles in both | `clock_wrap/regress/` |
| C/RTL common-contract differential, 2,000 streams | 0 mismatches | `c_rtl/candidate_d.json` |
| CBMC ideal clock | SUCCESSFUL (SPI 42, UART 45 properties) | `cbmc/d_spi`, `cbmc/d_uart` |
| CBMC P5.12 wrapping clock | SUCCESSFUL (SPI, UART) | `cbmc/w2_d_spi`, `cbmc/w2_d_uart` |
| CBMC P5.11 wrapping clock | SPI SUCCESSFUL; UART FAILED (model steps exceed the valid range, see CBMC report) | `cbmc/d_spi_wrap`, `cbmc/d_uart_wrap` |

Not done for the candidate: judge demo (25 rows), F01 to F16, T8, the
Sentinel and four-core runs, a wrap during a UART receive timeout in
bio-sim, and any wrap position other than "3,000 cycles before 2^30".

Side observation: `run_sentinel.signature()` drops every key containing
"time", which also drops the T4 `timeout` entry. The four-core comparison
reported since P5.11 therefore compares T1 and T2 only. Not changed here.

## Effect on the submission candidate

The demo firmware (`aegis12_uart`, `aegis12_spi`) has this defect. All
recorded demo runs are shorter than one counter period, so their results
stand. Under continuous traffic lasting longer than one counter period the
same stall is expected on hardware; that is an inference, not a measurement. The limitation is now stated in
the submission draft and the export README. Promoting `aegis12d_*` into
the demo is an owner decision; it requires rerunning the judge demo and
T8 (about 30 minutes) and regenerating the video.

Reproduce (about 70 minutes per run):

```
python3 tools/p5_12/clock_wrap_sim.py SPI build/p5_12/clock_wrap/sim_SPI
FW_UART=aegis12d_uart FW_SPI=aegis12d_spi python3 tools/p5_12/clock_wrap_sim.py SPI build/p5_12/clock_wrap/sim_d_SPI
```
