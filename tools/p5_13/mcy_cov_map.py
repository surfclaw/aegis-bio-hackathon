#!/usr/bin/env python3
"""P5.13: for each listed MCY mutation, the Verilator line-coverage count of
the source lines it names (annotated output of tools/p5_13/gate_coverage.sh).
usage: mcy_cov_map.py ANNOTATED_DIR ID [ID...]   -> markdown rows on stdout
"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
muts = (ROOT / "experiments/p5_11/mcy/gate/database/mutations.txt").read_text().splitlines()
ann = Path(sys.argv[1])
for mid in map(int, sys.argv[2:]):
    line = muts[mid - 1]
    srcs = sorted(set(re.findall(r"(rtl/p5_9/[\w/.]+?\.s?v):(\d+)", line)))
    cells = []
    for f, n in srcs:
        p = ann / Path(f).name
        text = p.read_text().splitlines()[int(n) - 1] if p.exists() else ""
        m = re.match(r"\s*([%~+-]?)(\d{6})\s", text)
        cells.append(f"{Path(f).name}:{n} " + (f"count {int(m.group(2))}" if m else "no line point"))
    wire = re.search(r"-wire (\S+)", line)
    print(f"| {mid} | {'; '.join(cells) or 'no source attribute'} | {wire.group(1) if wire else ''} |")
