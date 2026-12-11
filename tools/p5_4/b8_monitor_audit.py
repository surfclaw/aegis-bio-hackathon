#!/usr/bin/env python3
"""Audit B8 simulator-monitor DONE counts against the driven transcript.

Reads existing B8 evidence only. For each scenario it (1) counts DONE rises
with the original bench regex, (2) rebuilds the stdout stream by deleting the
stderr progress-bar segments that bio-sim interleaves into the merged log and
re-counts, and (3) rebuilds 256-cycle gpio_out samples from transcript.log and
checks that every rejoined monitor rise falls inside the sample window where
the transcript first sees DONE high.
"""
import json
import re
import sys
from pathlib import Path

DONE = {"UART": 17, "SPI": 27}
PROGRESS = re.compile(
    rb"\r\[run\] \[[# ]*\] +\d+%  \d+/\d+ cyc  \d+ cyc/s  ETA \d+s   \n?"
)


def edges(text, pin, rise=True):
    a, b = (0, 1) if rise else (1, 0)
    pat = re.compile(
        rf"\[mon\] cyc=(\d+) \(\d+ ps\)\s+gpio_out\[{pin}\]: {a} -> {b}"
    )
    return [int(m.group(1)) for m in pat.finditer(text)]


def transcript_samples(path):
    cycle = 0
    samples = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"< ran (\d+)$", line)
        if m:
            cycle += int(m.group(1))
            continue
        m = re.match(r"< val gpio_out 0x([0-9a-f]+)$", line)
        if m:
            samples.append((cycle, int(m.group(1), 16)))
    return samples


def sampled_rises(samples, pin):
    out = []
    prev_cycle, prev_val = None, None
    for cycle, val in samples:
        bit = (val >> pin) & 1
        if prev_val is not None and bit and not prev_val:
            out.append((prev_cycle, cycle))
        prev_cycle, prev_val = cycle, bit
    return out


def audit(scen_dir):
    raw = (scen_dir / "simulator.log").read_bytes()
    stdout_stream = PROGRESS.sub(b"", raw).decode("utf-8", "replace")
    raw_text = raw.decode("utf-8", "replace")
    samples = transcript_samples(scen_dir / "transcript.log")
    result = {"scenario": scen_dir.as_posix(),
              "progress_segments_removed": len(PROGRESS.findall(raw))}
    for worker, pin in DONE.items():
        orig = edges(raw_text, pin)
        joined = edges(stdout_stream, pin)
        falls = edges(stdout_stream, pin, rise=False)
        windows = sampled_rises(samples, pin)
        recovered = sorted(set(joined) - set(orig))
        in_window = sum(
            1 for r, (lo, hi) in zip(joined, windows) if lo < r <= hi
        )
        result[worker] = {
            "bench_regex_rises": len(orig),
            "stdout_rejoined_rises": len(joined),
            "stdout_rejoined_falls": len(falls),
            "recovered_rise_cycles": recovered,
            "transcript_sampled_rises": len(windows),
            "rises_inside_matching_sample_window": in_window,
            "min_pulse_cycles": min(
                (f - r for r, f in zip(joined, falls)), default=None),
        }
    return result


def main(root):
    out = [audit(p) for p in sorted(Path(root).glob("B8/*/*"))
           if (p / "transcript.log").exists() and p.name != "baseline"]
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
