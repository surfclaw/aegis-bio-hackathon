#!/usr/bin/env python3
"""Seeded random stream test: list-based recovery model vs Hardcaml Cyclesim.

The Python model works on whole word lists (the shape of the Lean `Worker`
model) and knows nothing about the FSM states. The Hardcaml reference is
driven cycle by cycle with random valid/ready stalls. Compared per stream:
the ordered status words, the ordered `start` decisions, the number of words
popped, and the final latch. Random testing, not a proof. Hypothesis is not
installed on this host; the generator uses `random.Random(seed)` only.
"""
import argparse
import json
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
import policy_model

SIM = ROOT / "formal/hardcaml/_build/default/sim_recovery.exe"
MAGIC = 0xA5


def model_run(ops):
    """ops: ('push', words) | ('recover',). The worker runs to quiescence after
    each op; payload still owed by an accepted header is carried as `debt`."""
    fault, queue, debt, hdr = False, [], 0, []
    statuses, starts, popped = [], [], 0
    for op in ops:
        if op[0] == "recover":
            fault, queue, debt, hdr = False, [], 0, []
            continue
        queue = queue + list(op[1])
        while not fault and queue:
            # The worker pops words as they arrive: owed payload first, then
            # header words; it decides when the third header word is in.
            if debt:
                queue, popped, debt = queue[1:], popped + 1, debt - 1
                continue
            hdr.append(queue[0])
            queue, popped = queue[1:], popped + 1
            if len(hdr) < 3:
                continue
            (w0, w1, w2), hdr = hdr, []
            if (w0 >> 24) != MAGIC:
                statuses.append(((w1 >> 16) << 16) | (1 << 8))
                starts.append(0)
                fault = True
                break
            status = policy_model.policy(w0, w1, w2)[0]
            opc, length = (w0 >> 20) & 0xF, w1 & 0xFFFF
            debt = (length + 3) // 4 if opc in (1, 3) and 1 <= length <= 16 else 0
            statuses.append(((w1 >> 16) << 16) | (status << 8))
            starts.append(int(status == 0))
    return statuses, starts, popped, fault


def gen_request(rng, txn):
    kind = rng.choice(["uart", "spi", "ping", "bad_magic", "bad_magic_crafted",
                       "reject", "reject", "uart", "spi", "truncated"])
    op, proto, ep = {"uart": (1, 0, 0), "spi": (3, 1, 1), "ping": (2, rng.randrange(16), 0)}.get(
        kind, rng.choice([(1, 0, 0), (3, 1, 1)]))
    length = 0 if kind == "ping" else rng.randint(1, 16)
    timeout = rng.choice([0, 1, 1000, 1_000_000])
    magic = MAGIC
    if kind == "reject":
        which = rng.randrange(6)
        if which == 0: op = rng.choice([0, 4, 6, 15])
        elif which == 1: proto ^= 1
        elif which == 2: ep = rng.choice([2, 3, 7])
        elif which == 3: length = 0
        elif which == 4: length = rng.choice([17, 18, 255, 0xFFFF])
        else: timeout = rng.choice([1_000_001, 0xFFFFFFFF])
    if kind.startswith("bad_magic"):
        magic = rng.choice([0x00, 0x44, 0xA4, 0x5A, 0xFF])
    w0 = (magic << 24) | (op << 20) | (proto << 16) | (ep << 12)
    w1 = (txn << 16) | length
    words = [w0, w1, timeout]
    opc_ok = magic == MAGIC and op in (1, 3) and 1 <= length <= 16
    npay = (length + 3) // 4 if opc_ok else 0
    words += [rng.choice([rng.getrandbits(32), 0xA5311000, 0xA5100000, 0xA5200000, 0xA5A5A5A5])
              for _ in range(npay)]
    if kind == "bad_magic_crafted":
        words += [0xA5311000, 0x00770004, 1_000_000, rng.getrandbits(32)]
    if kind == "truncated":
        words = words[:rng.randint(1, len(words))]
    return words


def gen_ops(rng):
    ops, txn = [], 1
    for _ in range(rng.randint(1, 12)):
        if rng.random() < 0.2:
            ops.append(("recover",))
        else:
            ops.append(("push", gen_request(rng, txn)))
            txn = (txn + 1) & 0xFFFF
    return ops


def drive(ops, rng, variant):
    """Translate ops to per-cycle stimulus; return observed behaviour."""
    proc = subprocess.Popen([str(SIM), variant], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, bufsize=1)
    statuses, starts, popped, fault = [], [], 0, 0

    def cycle(recover, valid, word, res_ready):
        nonlocal popped, fault
        proc.stdin.write(f"{recover} {valid} {word} {res_ready}\n")
        proc.stdin.flush()
        ready, sv, sw, st, fl = map(int, proc.stdout.readline().split())
        if sv:
            statuses.append(sw); starts.append(st)
        if valid and ready and not recover:
            popped += 1
        fault = fl
        return ready

    def settle():
        for _ in range(4):
            cycle(0, 0, 0, 1)

    for op in ops:
        if op[0] == "recover":
            cycle(1, 0, 0, rng.randrange(2))
            continue
        for word in op[1]:
            taken, tries = False, 0
            while not taken and tries < 12:
                valid = int(rng.random() < 0.7)
                ready = cycle(0, valid, word, int(rng.random() < 0.6))
                taken = bool(valid and ready)
                tries += 1
            if not taken:
                break   # worker is not reading (FAULT): rest stays in the bank
        settle()
    settle()
    cycle(0, 0, 0, 1)
    proc.stdin.close(); proc.wait()
    return statuses, starts, popped, bool(fault)



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--streams", type=int, default=3000)
    ap.add_argument("--seed", type=lambda s: int(s, 0), default=0x5600)
    ap.add_argument("--variant", default="good")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    mismatches, faults, recovers, words = [], 0, 0, 0
    for index in range(args.streams):
        rng = random.Random(args.seed + index)
        ops = gen_ops(rng)
        expected = model_run(ops)
        observed = drive(ops, random.Random((args.seed << 16) + index), args.variant)
        faults += expected[3]
        recovers += sum(o[0] == "recover" for o in ops)
        words += sum(len(o[1]) for o in ops if o[0] == "push")
        if tuple(expected) != tuple(observed):
            mismatches.append({"index": index, "seed": args.seed + index,
                               "expected": expected, "observed": observed})
    summary = {"variant": args.variant, "streams": args.streams,
               "base_seed": hex(args.seed), "request_words": words,
               "recover_ops": recovers, "streams_ending_in_fault": faults,
               "mismatches": len(mismatches), "first_mismatches": mismatches[:3],
               "verdict": "PASS" if not mismatches else "FAIL"}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: summary[k] for k in
                      ("variant", "streams", "mismatches", "streams_ending_in_fault", "verdict")}))
    return 0 if not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(main())
