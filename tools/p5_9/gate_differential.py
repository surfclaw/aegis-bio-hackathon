#!/usr/bin/env python3
"""Seeded random stream test of the hardware gate (rtl/p5_9/aegis_gate.sv).

Reference: a word-list model in the shape of tools/p5_6/stream_differential.py
with the per-worker policy of host/v12/model.py. Both channels are driven in
the same simulation with independent streams. Compared per channel and stream:
ordered result words read from the result bank, ordered grants (txn, length,
timeout), ordered payload words, final fault flag. integ_fault must stay 0.
Random testing, not a proof. Simulation only.

An op flagged `hold` keeps the result bank unread and is followed by a
recovery: its result word must never be read.
"""
import argparse
import json
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host" / "v12"))
sys.path.insert(0, str(ROOT / "tools" / "p5_6"))
import model
import stream_differential as p56

WORKERS = ("UART", "SPI")


def model_run(worker, ops):
    fault, queue, debt, hdr, granted = False, [], 0, [], False
    results, grants, pays = [], [], []
    for op in ops:
        if op[0] == "recover":
            fault, queue, debt, hdr = False, [], 0, []
            continue
        queue = queue + list(op[1])
        while not fault and queue:
            word, queue = queue[0], queue[1:]
            if debt:
                debt -= 1
                if granted:
                    pays.append(word)
                continue
            hdr.append(word)
            if len(hdr) < 3:
                continue
            (w0, w1, w2), hdr = hdr, []
            status = model.policy(worker, w0, w1, w2)
            if not op[2]:
                results.append(((w1 >> 16) << 16) | (status << 8))
            if status == model.ERR_BAD_MAGIC:
                fault = True
                break
            debt, granted = model.payload_words(w0, w1), status == 0
            if granted:
                grants.append((w1 >> 16, w1 & 0x1F, w2))
    return results, grants, pays, fault


def gen_ops(rng):
    ops, txn = [], 1
    for _ in range(rng.randint(1, 12)):
        r = rng.random()
        if r < 0.15:
            ops.append(("recover",))
            continue
        hold = r > 0.9
        ops.append(("push", p56.gen_request(rng, txn), hold))
        txn = (txn + 1) & 0xFFFF
        if hold:
            ops.append(("recover",))
    return ops


def driver(ops, rng, obs):
    """Coroutine: yields (recover, valid, word, res_ready), receives outputs."""
    def step(recover, valid, word, res_ready):
        out = yield (recover, valid, word, res_ready)
        ready, rv, rd, grant, txn, ln, tmo, pv, pd, fault, integ = out
        if rv and res_ready and not recover:
            obs["results"].append(rd)
        if grant:
            obs["grants"].append((txn, ln, tmo))
        if pv:
            obs["pays"].append(pd)
        obs["fault"], obs["integ"] = bool(fault), obs["integ"] or bool(integ)
        return ready

    for op in ops:
        if op[0] == "recover":
            yield from step(1, 0, 0, rng.randrange(2))
            continue
        hold = op[2]
        for word in op[1]:
            taken, tries = False, 0
            while not taken and tries < 24:
                valid = int(rng.random() < 0.7)
                rr = 0 if hold else int(rng.random() < 0.6)
                ready = yield from step(0, valid, word, rr)
                taken = bool(valid and ready)
                tries += 1
            if not taken:
                break
        for _ in range(16):
            yield from step(0, 0, 0, 0 if hold else 1)
    while True:
        yield from step(0, 0, 0, 1)


def run_stream(sim, ops2, seed):
    proc = subprocess.Popen([str(sim)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, bufsize=1)
    obs = [{"results": [], "grants": [], "pays": [], "fault": False, "integ": False}
           for _ in range(2)]
    gens = [driver(ops2[c], random.Random((seed << 8) + c), obs[c]) for c in range(2)]
    ins = [next(g) for g in gens]
    cycles = 16 + sum(40 * sum(len(o[1]) if o[0] == "push" else 1 for o in ops) + 40
                      for ops in ops2)
    for _ in range(cycles):
        proc.stdin.write(" ".join(str(x) for i in ins for x in i) + "\n")
        proc.stdin.flush()
        out = list(map(int, proc.stdout.readline().split()))
        ins = [gens[c].send(out[11 * c:11 * c + 11]) for c in range(2)]
    proc.stdin.close()
    proc.wait()
    return obs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", required=True, type=Path)
    ap.add_argument("--streams", type=int, default=3000)
    ap.add_argument("--seed", type=lambda s: int(s, 0), default=0x5900)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    mism, words, recovers, grants, results, pays, faults, integ = [], 0, 0, 0, 0, 0, 0, 0
    for index in range(args.streams):
        ops2 = [gen_ops(random.Random(args.seed + 2 * index + c)) for c in range(2)]
        obs = run_stream(args.sim, ops2, args.seed + index)
        for c in range(2):
            exp = model_run(WORKERS[c], ops2[c])
            got = (obs[c]["results"], obs[c]["grants"], obs[c]["pays"], obs[c]["fault"])
            words += sum(len(o[1]) for o in ops2[c] if o[0] == "push")
            recovers += sum(o[0] == "recover" for o in ops2[c])
            grants += len(exp[1]); results += len(exp[0]); pays += len(exp[2])
            faults += exp[3]; integ += obs[c]["integ"]
            if tuple(exp) != got or obs[c]["integ"]:
                mism.append({"index": index, "channel": c, "expected": exp, "observed": got,
                             "integ": obs[c]["integ"]})
    summary = {"sim": str(args.sim), "streams": args.streams, "base_seed": hex(args.seed),
               "channel_streams": 2 * args.streams, "request_words": words,
               "recover_ops": recovers, "expected_results": results,
               "expected_grants": grants, "expected_payload_words": pays,
               "channel_streams_ending_in_fault": faults, "integ_fault_seen": integ,
               "mismatches": len(mism), "first_mismatches": mism[:3],
               "verdict": "PASS" if not mism else "FAIL"}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "first_mismatches"}))
    return 0 if not mism else 1


if __name__ == "__main__":
    raise SystemExit(main())
