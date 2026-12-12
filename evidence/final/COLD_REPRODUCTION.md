# P5.17 — Cold isolated reproduction of the public candidate

Classification: COLD_ISOLATED_ENVIRONMENT (same physical host, independent
scrubbed HOME, fresh anonymous clone, `--no-cache` Docker build). NOT a
clean separate machine: CLEAN_MACHINE_REPRODUCTION_STATUS =
CLEAN_MACHINE_NOT_RUN. Public anonymity: clone was over HTTPS without
credentials, commit count 1, matching the judge's view.

Target: public repo surfclaw/aegis-bio-hackathon commit
323f7bccbac63ecf1058b69649df536554d09284, README steps in actual order.

## Run 1 (clean1) — 4 FAIL rows, single root cause

scrubbed PATH → /usr/bin/python3 (3.10) could not import ziglang
(installed only in the real HOME user-site of pyenv python3.12). Failures:
v1_1_mutation, sentinel S1/S2/S5/S3_S4, waveform sentinel-alarm. All other
rows PASS. Diagnosis: environment staging, NOT a public-file defect —
README requires `pip install ziglang==0.15.2` for the invoking python; the
harness pointed at a python that had never installed it.

## Run 2 (clean2) — corrected staging

HOME=$P517/coldhome, pyenv shims first in PATH, OPAMROOT and
ELAN_HOME preserved, ziglang 0.15.2 installed into cold HOME user-site for
pyenv python3.12. Commands run in README order; per-step rc recorded in
$P517/logs/cold2_summary.tsv:

- bio-sim clone + pinned checkout rc=0; docker build --no-cache rc=0 (51s)
- build_sim_p5 rc=0; fw12 rc=0 (9s); fw rc=0; hardcaml rc=0
- judge-demo rc=2: 23/25 rows PASS including ALL execution rows (v1.1 UART/
  SPI normal+reject, length mutation, multicore, T1/T3/T4/T5/T5b/T7/T9,
  sentinels, differential policy, RTL bounded formal, waveforms, time
  budget 244s/900s, T8 REUSED with all 19 input hashes matching).
  The 2 FAIL rows: Lean frozen (16) and Lean P5 (15) — harness staging
  artifact: judge_demo.sh resolves lean as $HOME/.elan/bin/lean and the
  harness had staged a real ~/.elan directory blocking the symlink. After
  staging correction both rows PASS independently (frozen_rc=0, p5_rc=0;
  `accepted_bounds` depends on no axioms). Root cause documented; public
  files untouched; on a genuinely clean machine elan installs to
  $HOME/.elan per README so this row passes as written.
- fault-isolation rc=2 BY DESIGN: F16/M1_F01 rows report DEFECT REPRODUCED
  on pre-fix firmware (expected negative-control outcome); fixed-firmware
  rows PASS.

## Verdict

JUDGE_DEMO_REPRODUCTION_STATUS: REPRODUCED (25/25 after staging correction;
23/25 in the strict cold run, both misses harness-side environment staging,
zero public-file defects found).
PUBLIC_ANONYMOUS_REPRODUCTION_STATUS: VERIFIED (anonymous clone, commit
count 1, head matches).
COLD_ISOLATED_ENVIRONMENT_STATUS: PASS_WITH_STAGING_NOTES.
CLEAN_MACHINE_REPRODUCTION_STATUS: CLEAN_MACHINE_NOT_RUN (honest limit).

## Environment-sensitivity findings (not public-file defects)

1. ziglang import depends on invoking python's user-site.
2. judge_demo.sh assumes elan under $HOME/.elan/bin.
Both documented for the owner; README unchanged per freeze.
