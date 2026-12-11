#!/usr/bin/env python3
"""Run a command and record every output line with its wall-clock offset.

Usage: timed.py OUT.jsonl -- command [args...]
OUT.jsonl: first record {"cmd", "start_utc"}, then {"t", "line"} per output
line, last record {"rc", "seconds"}. Used as the raw source of the demo video.
"""
import json, subprocess, sys, time, datetime

out, cmd = sys.argv[1], sys.argv[3:]
t0 = time.time()
with open(out, "w") as f:
    f.write(json.dumps({"cmd": cmd, "start_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}) + "\n")
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in p.stdout:
        sys.stdout.write(line); sys.stdout.flush()
        f.write(json.dumps({"t": round(time.time() - t0, 3), "line": line.rstrip("\n")}) + "\n"); f.flush()
    rc = p.wait()
    f.write(json.dumps({"rc": rc, "seconds": round(time.time() - t0, 3)}) + "\n")
sys.exit(rc)
