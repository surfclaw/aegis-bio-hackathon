# P5.13: qualification of the wrap-fixed worker firmware (`aegis12d`)

`CANDIDATE_STATUS = SUBMISSION_CANDIDATE_QUALIFIED (BIO simulator and model checks only); NOT PROMOTED`

The candidate is `sw/aegis12d_uart/main.c` and `sw/aegis12d_spi/main.c`.
In the private repository `sw/aegis12_uart` and `sw/aegis12_spi` are still
the earlier firmware; replacing them is the owner's decision. Nothing here
ran on a BaoChip board, an FPGA board or silicon.

## How the candidate was tested

`tools/p5_13/make_qual_tree.sh` makes a separate worktree of the P5.12
head, copies the candidate sources over `sw/aegis12_{uart,spi}/main.c`
(`tools/p5_13/apply_candidate.sh`) and builds everything. The existing
suites then run unchanged. The earlier sources stay in that tree as
`sw/aegis12_prewrap_{uart,spi}`.

| Binary | SHA-256 |
|---|---|
| candidate UART | `84260893f82634aab99cb6d6092a5e450e6dff1ba50a9d4cfc92767634b27728` |
| candidate SPI | `752a012c41846c210c93377d6d18fa3dcfebc149714b1b6f18128c6c91b94d2b` |
| earlier UART | `39f45b394a78cac51791805d0aa7f8be3da655ad9d391c7b9c0ad07f05051aec` |
| earlier SPI | `6194db00416774681d28260d20c613542b657e1f480918c86ef5d4f975bad6c8` |

The same four hashes were rebuilt from the export tree
(`demo/capture/firmware.sha256`).

## Results (all fresh runs on the candidate unless marked)

| Gate | Command | Result |
|---|---|---|
| Judge demo | `make judge-demo` | 25 rows PASS, of which 24 executed and 1 (`v1.2 T8`) `REUSED` from a stored run of older firmware. `qual/logs/judge2.log` |
| T1, T3, T4, T5, T5b, T7, T9 | inside the judge demo | PASS |
| T2, T6 | `run_v12.py --only T2 T6` | PASS. `qual/t2t6/` |
| T8, concurrent UART + SPI, 300 requests per worker | `run_v12.py --only T8` | PASS, 1,473 s. Both runs give transcript `0b85fa00…20c9`, 5,960,361 bytes. `qual/t8/t8/` |
| T8 on the seeded-counter test model (wrap about 4,000,000 cycles into a 22,556,672-cycle run) | `AEGIS_SIM_IMAGE=bio-sim:aegis-p513-seed-check AEGIS_PREIDLE=0 run_v12.py --only T8` | PASS, 1,455 s, the same transcript hash as the unseeded run. `qual/t8/t8_seeded_rec/` |
| Fail-closed suite F01-F15 | `tools/p5_6/fail_closed.py` | F01-F15 PASS, 0 unauthorised SPI chip selects. `qual/fsuite/` |
| F16, F17 | same | FAIL, as designed: they run the stored pre-fix binaries of the first defect and must reproduce it |
| Mutants M1-M5 | same | 8 of 9 mutant runs FAIL (detected); `M4_F01` PASS (not detected on F01, detected on F10); `M5_control` PASS. Every verdict and error count equals the P5.6 baseline `evidence/p5_6/fail_closed/20261209T121613Z/summary.json` |
| Sentinel S1-S5 | `run_sentinel.py` and judge demo | PASS. `qual/sentinel/` |
| Four cores against two cores | `run_four_core.py` | PASS. Compared sections: `timeout`, `traffic`. Signature `f7ec050c…a932`. `qual/four_core/` |
| First-defect demo | `tools/p5_6/fault_isolation_demo.sh` | exit 0: defect reproduced on the old binaries, fixed firmware PASS |
| Host unit tests | `python3 -m unittest discover -s host/v12` | 11 tests OK (9 in the qualification tree, plus 2 new signature tests) |
| Native build with ASan and UBSan + C/RTL common contract | `tools/p5_13/c_rtl_candidate.sh` | 2,000 streams, 16,264 requests, 0 mismatches, 0 firmware violations, no sanitizer report. `c_rtl/` |
| Timer comparison lemma | CBMC, `formal/p5_13/cbmc/timer_lemma.c` | fixed comparison: 0 of 3 failed. Earlier comparison: FAILED (control). `cbmc/lemma/` |
| Counter wrap | see `CLOCK_WRAP_QUALIFICATION.md` | PASS in the tested cases |

Earlier (P5.12) results on the same candidate sources, not repeated:
CBMC on the full worker with a wrapping clock (SPI SUCCESSFUL; UART
SUCCESSFUL only with the P5.12 clock model, FAILED with the P5.11 model).

## The T4 comparison fix

The four-core comparison removed every key containing "cycle" or "time",
which also removed the `timeout` section (T4). `host/v12/run_sentinel.py`
now removes only three named absolute-cycle fields, and
`host/v12/run_four_core.py` prints the compared sections.
`host/v12/test_signature.py` checks both directions.

- Candidate: PASS with `timeout` compared, signature `f7ec050c…a932`.
- The signature differs from the P5.12 value `24595f9b…37c5` because more
  fields are now compared. The old value cannot be compared with the new one.
- Earlier firmware with the corrected comparison (private checkout, away
  from the wrap): PASS with the same signature `f7ec050c…a932`
  (`qual/four_core_prewrap/`). The two firmwares give the same compared
  worker results in this run.

## What this qualification does not cover

- Board, FPGA board, silicon: NOT_RUN.
- Refinement proof between the C source and the RTL gate: NOT_PROVEN. The
  contract comparison is bounded random testing.
- The judge demo's T8 row is a reused result from older firmware; the
  fresh T8 runs above are separate.
- F16, F17 and the mutant rows are expected failures. The suite as a whole
  is therefore not "all PASS", and its exit code is 0 by design.
- Promotion: the private repository's `sw/aegis12_*` are unchanged.
