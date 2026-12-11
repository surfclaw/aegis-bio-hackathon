#!/usr/bin/env python3
"""P5.12 bounded differential test: firmware C source vs hardware gate RTL.

Both sides receive the same request-word streams. Compared (the contract of
evidence/p5_12/C_RTL_COMMON_CONTRACT.md), per stream and per worker:

  C1 decision     per request, in order: transaction id and status for every
                  rejected request and ping; "accepted" for a granted transfer
  C2 pins/grant   the firmware moves a bus pin only inside an accepted
                  transfer; the RTL raises grant with a non-zero
                  length only for those requests
  C3 fail closed  after a bad-magic header neither side produces a further
                  result, grant or pin change, and the firmware pops no word
  C4 recovery     after restart (firmware: new process; RTL: recover_i) the
                  remaining requests are decided as on a fresh worker

Not compared: pin waveforms, timing, bytes_done, received data, cancel,
timeouts. The RTL has no transfer engine. This is testing, not refinement.
"""
import argparse, json, random, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_targeted as gt

XFER_STATUS = {0, gt.model.STATUS["ERR_RX_TIMEOUT"], gt.model.STATUS["ERR_FRAMING"], gt.model.ERR_CANCELLED}


def firmware(binary, words):
    """Run one firmware life. Returns (events, popped, latched)."""
    text = "".join(f"{w:x}\n" for w in words)
    out = subprocess.run([str(binary)], input=text, capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"firmware model rc={out.returncode}: {out.stdout[-300:]}{out.stderr[-600:]}")
    lines = out.stdout.split("\n")[:-1]
    last = lines[-1]
    popped = int(last.split()[1]) if last.startswith("E") else None
    return lines[:-1], popped, last == "L"


def walk(worker, words):
    """Request boundaries from the spec (model.policy / payload_words)."""
    reqs, i = [], 0
    while i + 3 <= len(words):
        w0, w1, w2 = words[i:i + 3]
        st = gt.model.policy(worker, w0, w1, w2)
        npay = 0 if st == gt.model.ERR_BAD_MAGIC else gt.model.payload_words(w0, w1)
        op = (w0 >> 20) & 15
        reqs.append({"txn": w1 >> 16, "spec": st, "npay": npay, "xfer": st == 0 and op == gt.BASE[worker][0], "end": i + 3 + npay})
        if st == gt.model.ERR_BAD_MAGIC:
            break
        i += 3 + npay
    return reqs


def fw_life(worker, binary, words):
    """Decisions of one firmware life as [(txn, status|'ACCEPT')], latched flag, violations."""
    events, popped, latched = firmware(binary, words)
    out, bad, pending_pins = [], [], False
    reqs = walk(worker, words)
    r = 0
    res_seen = 0
    for e in events:
        if e == "P":
            pending_pins = True
            continue
        v = int(e.split()[1], 16)
        if r >= len(reqs):
            bad.append("result beyond the last request"); break
        q = reqs[r]
        res_seen += 1
        if q["xfer"] and res_seen <= q["npay"]:
            continue  # received-data words of an accepted transfer
        txn, st = v >> 16, (v >> 8) & 0xFF
        if q["xfer"]:
            out.append((txn, "ACCEPT" if st in XFER_STATUS else st))
            if not pending_pins:
                bad.append(f"accepted transfer txn {txn} moved no pin")
        else:
            out.append((txn, st))
            if pending_pins:
                bad.append(f"C2 pin moved for non-transfer txn {txn}")
        pending_pins, res_seen, r = False, 0, r + 1
    if pending_pins:
        bad.append("C2/C3 pin moved after the last result")
    return out, latched, bad


def rtl_lives(sim, lives_by_worker, seed):
    """Drive both channels; each life is separated by recover. Returns per worker, per life observations."""
    proc = subprocess.Popen([str(sim)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def cycle(rst, cs):
        ins = [c.drive() for c in cs]
        proc.stdin.write(f"{rst} " + " ".join(str(x) for i in ins for x in i) + "\n"); proc.stdin.flush()
        o = list(map(int, proc.stdout.readline().split()))
        for i, c in enumerate(cs):
            c.sample(o[11 * i:11 * i + 11], not rst)

    idle = [gt.Chan([], 0), gt.Chan([], 0)]
    for _ in range(4):
        cycle(0, idle)
    obs = [[], []]
    for life in range(max(len(l) for l in lives_by_worker)):
        cs = []
        for i in range(2):
            words = lives_by_worker[i][life] if life < len(lives_by_worker[i]) else []
            ops = ([("recover",)] if life else []) + ([("req", words, False, "rand")] if words else []) + [("idle", 30, "one")]
            cs.append(gt.Chan(ops, seed * 16 + life * 2 + i))
        n = 0
        while not all(c.done() for c in cs) and n < 4000:
            cycle(1, cs); n += 1
        for i in range(2):
            obs[i].append(cs[i].obs | {"stuck": cs[i].stuck})
    proc.stdin.close(); proc.wait()
    return obs


def gen_stream(worker, rng):
    """Lives of request words; a life ends at the first bad-magic request (C3) or by choice."""
    lives, life = [], []
    for k in range(rng.randint(1, 7)):
        kind = rng.choice(["ok", "ok", "ping", "len", "ep", "proto", "op", "tmo", "magic", "rand"])
        txn = rng.getrandbits(16)
        if kind == "ping":
            words = gt.ping(txn)
            if rng.random() < 0.3:
                words[1] |= rng.randint(1, 20)
        elif kind == "rand":
            words = [(gt.MAGIC << 24) | rng.getrandbits(24), (txn << 16) | rng.choice([0, 1, 4, 16, 17, 0x8001]),
                     rng.choice([0, 1000, 1_000_000, 1_000_001, 1 << 31])]
            words += [rng.getrandbits(32) for _ in range(gt.model.payload_words(words[0], words[1]))]
        else:
            x0 = {"ep": 1 << rng.randint(12, 15), "proto": 1 << rng.randint(16, 19),
                  "op": 1 << rng.randint(20, 23), "magic": 1 << rng.randint(24, 31)}.get(kind, 0)
            length = rng.choice([0, 17, 32, 0x100, 0xFFFF]) if kind == "len" else rng.randint(1, 16)
            tmo = rng.choice([1_000_001, 1 << 24, 0xFFFFFFFF]) if kind == "tmo" else rng.choice([0, 1, 1000, 1_000_000])
            op, proto, ep = gt.BASE[worker]
            w0 = ((gt.MAGIC << 24) | (op << 20) | (proto << 16) | (ep << 12)) ^ x0
            words = [w0, (txn << 16) | length, tmo]
            words += [rng.getrandbits(32) for _ in range(gt.model.payload_words(w0, words[1]))]
        life += words
        if kind == "magic":
            life += [rng.getrandbits(32) for _ in range(rng.randint(0, 5))]  # must never be read
            lives.append(life); life = []
    if life:
        lives.append(life)
    return lives


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", required=True, type=Path)
    ap.add_argument("--fw-uart", required=True, type=Path)
    ap.add_argument("--fw-spi", required=True, type=Path)
    ap.add_argument("--streams", type=int, default=1000)
    ap.add_argument("--seed", type=lambda s: int(s, 0), default=0x512)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    fw = {"UART": a.fw_uart, "SPI": a.fw_spi}
    tot = {"streams": 0, "lives": 0, "requests": 0, "accepted": 0, "rejected": 0, "bad_magic_latches": 0,
           "recoveries": 0, "mismatches": 0, "firmware_violations": 0}
    examples = []
    for s in range(a.streams):
        rng = random.Random((a.seed << 20) + s)
        lives = [gen_stream(w, rng) for w in gt.WORKERS]
        rtl = rtl_lives(a.sim, lives, s)
        tot["streams"] += 1
        for i, w in enumerate(gt.WORKERS):
            for k, words in enumerate(lives[i]):
                dec, latched, bad = fw_life(w, fw[w], words)
                o = rtl[i][k]
                grants = list(o["grants"])
                rdec = []
                for v in o["results"]:
                    txn, st = v >> 16, (v >> 8) & 0xFF
                    if st == 0 and grants and grants[0][0] == txn:
                        # the RTL also raises grant for a ping, with length 0 (no transfer)
                        rdec.append((txn, "ACCEPT" if grants.pop(0)[1] else 0))
                    else:
                        rdec.append((txn, st))
                tot["lives"] += 1; tot["requests"] += len(dec)
                tot["accepted"] += sum(1 for d in dec if d[1] == "ACCEPT")
                tot["rejected"] += sum(1 for d in dec if d[1] not in ("ACCEPT", 0))
                tot["bad_magic_latches"] += int(latched); tot["recoveries"] += int(k > 0)
                tot["firmware_violations"] += len(bad)
                if dec != rdec or grants or latched != o["fault"] or o["stuck"] or o["integ"] or bad:
                    tot["mismatches"] += 1
                    if len(examples) < 5:
                        examples.append({"stream": s, "worker": w, "life": k, "words": [f"{x:08x}" for x in words],
                                         "firmware": dec, "rtl": rdec, "fw_latched": latched, "rtl_fault": o["fault"],
                                         "unmatched_grants": grants, "firmware_violations": bad})
    tot["verdict"] = "PASS" if tot["mismatches"] == 0 and tot["firmware_violations"] == 0 else "FAIL"
    res = {"seed": a.seed, **tot, "examples": examples}
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True); a.out.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(tot))
    return 0 if tot["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
