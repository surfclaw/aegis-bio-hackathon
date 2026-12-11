#!/usr/bin/env python3
"""Differential test: Hardcaml reference FSM (Cyclesim) vs independent Python
policy model (host/policy_model.py) over directed + seeded random headers.

Firmware-level agreement is covered separately by the scenario suites
(make demo / make demo-spi). This script closes the reference-model loop:
identical (status, pin_en) for every vector or a preserved mismatch list.
"""
import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from policy_model import policy  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXE = os.path.join(ROOT, "formal", "hardcaml", "_build", "default", "sim_policy.exe")
OUT_DIR = os.path.join(ROOT, "evidence", "p2", "differential")
SEED = 20261204
N_RANDOM = 2000


def pack(magic, opcode, proto, endpoint, txn_id, length, timeout):
    w0 = ((magic & 0xFF) << 24) | ((opcode & 0xF) << 20) | ((proto & 0xF) << 16) | ((endpoint & 0xF) << 12)
    w1 = ((txn_id & 0xFFFF) << 16) | (length & 0xFFFF)
    w2 = timeout & 0xFFFFFFFF
    return w0, w1, w2


def directed_vectors():
    v = []
    # valid accepts
    v.append(pack(0xA5, 1, 0, 0, 0x1101, 8, 1000000))    # UART_XFER
    v.append(pack(0xA5, 3, 1, 1, 0x1101, 16, 1000000))   # SPI_XFER boundary
    v.append(pack(0xA5, 2, 0, 0, 0x0000, 0, 0))         # PING
    v.append(pack(0xA5, 2, 7, 0, 0xFFFF, 0, 42))        # PING any-proto
    # rejects, one deviation each
    v.append(pack(0xA4, 1, 0, 0, 1, 8, 1000))            # magic
    v.append(pack(0xA5, 0, 0, 0, 1, 8, 1000))            # opcode 0
    v.append(pack(0xA5, 15, 0, 0, 1, 8, 1000))           # opcode 15
    v.append(pack(0xA5, 1, 1, 0, 1, 8, 1000))            # uart wrong proto
    v.append(pack(0xA5, 3, 0, 1, 1, 8, 1000))            # spi wrong proto
    v.append(pack(0xA5, 1, 0, 1, 1, 8, 1000))            # uart wrong endpoint
    v.append(pack(0xA5, 3, 1, 0, 1, 8, 1000))            # spi wrong endpoint
    v.append(pack(0xA5, 2, 0, 1, 1, 0, 1000))            # ping wrong endpoint
    v.append(pack(0xA5, 1, 0, 0, 1, 0, 1000))            # len 0
    v.append(pack(0xA5, 3, 1, 1, 1, 17, 1000))           # len 17
    v.append(pack(0xA5, 2, 0, 0, 1, 1, 1000))            # ping len 1
    v.append(pack(0xA5, 1, 0, 0, 1, 8, 1000001))         # timeout +1
    v.append(pack(0xA5, 3, 1, 1, 1, 8, 0xFFFFFFFF))      # timeout max32
    # multi-deviation: priority order must match spec chain
    v.append(pack(0xA4, 15, 9, 9, 1, 99, 9999999))        # magic wins
    v.append(pack(0xA5, 15, 9, 9, 1, 99, 9999999))        # opcode wins
    v.append(pack(0xA5, 1, 9, 9, 1, 99, 9999999))         # proto wins
    v.append(pack(0xA5, 1, 0, 9, 1, 99, 9999999))         # endpoint wins
    v.append(pack(0xA5, 1, 0, 0, 1, 99, 9999999))         # length wins
    v.append(pack(0xA5, 1, 0, 0, 1, 8, 9999999))          # timeout last
    return v


def random_vectors(rng):
    out = []
    magics = [0xA5, 0xA4, 0x00, 0xFF]
    lengths = [0, 1, 15, 16, 17, 255, 65535]
    timeouts = [0, 1, 999999, 1000000, 1000001, 0x7FFFFFFF, 0xFFFFFFFF]
    for _ in range(N_RANDOM):
        magic = rng.choice(magics) if rng.random() < 0.5 else rng.randrange(256)
        opcode = rng.randrange(16) if rng.random() < 0.7 else rng.choice([1, 2, 3])
        proto = rng.randrange(16) if rng.random() < 0.5 else rng.randrange(2)
        endpoint = rng.randrange(16) if rng.random() < 0.5 else rng.randrange(2)
        length = rng.choice(lengths) if rng.random() < 0.6 else rng.randrange(65536)
        timeout = rng.choice(timeouts) if rng.random() < 0.6 else rng.randrange(2**32)
        txn = rng.randrange(65536)
        out.append(pack(magic, opcode, proto, endpoint, txn, length, timeout))
    return out


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    vectors = directed_vectors() + random_vectors(random.Random(SEED))
    inp = "".join(f"0x{w0:08X} 0x{w1:08X} 0x{w2:08X}\n" for w0, w1, w2 in vectors)
    res = subprocess.run([EXE], input=inp, capture_output=True, text=True)
    if res.returncode != 0:
        print("SIMULATOR FAILED", res.stderr[:500])
        return 2
    lines = [ln for ln in res.stdout.strip().split("\n") if ln]
    assert len(lines) == len(vectors), f"line count {len(lines)} != {len(vectors)}"

    mismatches = []
    counts = {}
    for i, ((w0, w1, w2), ln) in enumerate(zip(vectors, lines)):
        st, pin = map(int, ln.split())
        exp_st, exp_pin = policy(w0, w1, w2)
        counts[(exp_st, exp_pin)] = counts.get((exp_st, exp_pin), 0) + 1
        if (st, pin) != (exp_st, exp_pin):
            mismatches.append({"idx": i, "w0": w0, "w1": w1, "w2": w2,
                               "hardcaml": [st, pin], "python": [exp_st, exp_pin]})

    verdict = {
        "vectors_total": len(vectors),
        "directed": len(directed_vectors()),
        "random": N_RANDOM,
        "seed": SEED,
        "mismatches": len(mismatches),
        "verdict": "PASS" if not mismatches else "FAIL",
        "status_pin_distribution": {f"{k[0]}/{k[1]}": v for k, v in sorted(counts.items())},
    }
    with open(os.path.join(OUT_DIR, "mismatches.json"), "w") as f:
        import json
        json.dump(mismatches, f, indent=1)
    with open(os.path.join(OUT_DIR, "verdict.json"), "w") as f:
        import json
        json.dump(verdict, f, indent=1)
    with open(os.path.join(OUT_DIR, "vectors.txt"), "w") as f:
        f.write(inp)
    print(json.dumps(verdict, indent=1))
    return 0 if not mismatches else 1


if __name__ == "__main__":
    sys.exit(main())
