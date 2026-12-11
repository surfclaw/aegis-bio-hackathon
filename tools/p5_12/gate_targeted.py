#!/usr/bin/env python3
"""P5.12 directed tests of the hardware gate (rtl/p5_9/aegis_gate.sv).

Written against the transaction contract, not against particular mutations:

  A  field walk    every single-bit change of w0, w1[15:0] and w2 around valid
                   UART/SPI requests, plus the timeout limit boundary
                   (999_999 / 1_000_000 / 1_000_001) and one-hot timeouts.
  B  result stall  1..8 requests pushed while the result bank is not read,
                   then drained: every result must arrive, in order.
  C  reset sweep   the asynchronous reset is asserted k cycles after a request
                   starts, for k = 0..23. While reset is low no grant, payload
                   or result may be shown (R1); after release the channel must
                   behave as freshly started.

Expected values come from the same word-list reference as
tools/p5_9/gate_differential.py (policy of host/v12/model.py). The checks are
timing-agnostic: ordered results, grants (txn, len, timeout), payload words
and the final fault flag per channel. Random gaps use a fixed seed.
Simulation only; directed testing, not a proof.
"""
import argparse, json, random, subprocess, sys, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host" / "v12"))
import model

WORKERS = ("UART", "SPI")


def seed_of(*key):
    return zlib.crc32(repr(key).encode())
MAGIC = 0xA5
BASE = {"UART": (1, 0, 0), "SPI": (3, 1, 1)}  # op, proto, endpoint


def expect(worker, ops):
    """ops: ('req', words, drop) | ('recover',). drop: result is never read."""
    fault, queue, debt, hdr, granted = False, [], 0, [], False
    results, grants, pays = [], [], []
    for op in ops:
        if op[0] == "recover":
            fault, queue, debt, hdr = False, [], 0, []
            continue
        if op[0] != "req":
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


def request(worker, txn, length=4, timeout=1000, x0=0, x1=0, x2=0, rng=None):
    op, proto, ep = BASE[worker]
    w0 = ((MAGIC << 24) | (op << 20) | (proto << 16) | (ep << 12)) ^ x0
    w1 = ((txn << 16) | length) ^ x1
    w2 = (timeout ^ x2) & 0xFFFFFFFF
    npay = min(model.payload_words(w0, w1), 6) if (w0 >> 24) == MAGIC else 0
    return [w0, w1, w2] + [(rng.getrandbits(32) if rng else 0xC0DE0000 + i) for i in range(npay)]


def ping(txn):
    return [(MAGIC << 24) | (2 << 20), txn << 16, 0]


# ---- stream builders: each returns (name, [ops for UART, ops for SPI], reset_at) ----
# driver ops: ('req', words, drop, rr) rr in rand|zero|one ; ('idle', n, rr) ; ('recover',)

def streams_field_walk():
    out = []
    for length, timeout in ((1, 0), (5, 1_000_000), (16, 1000)):
        variants = [("w0", 1 << b, 0, 0) for b in range(32)]
        variants += [("w1", 0, 1 << b, 0) for b in range(16)]
        variants += [("w2", 0, 0, 1 << b) for b in range(32)]
        for field, x0, x1, x2 in variants:
            chans = []
            for w in WORKERS:
                rng = random.Random(seed_of(w, field, x0, x1, x2, length))
                chans.append([("req", request(w, 0x100, length, timeout, x0, x1, x2, rng), False, "rand"),
                              ("idle", 24, "one"), ("recover",),
                              ("req", request(w, 0x101, 4, 1000, rng=rng), False, "rand"),
                              ("idle", 24, "one")])
            out.append((f"A/{field}^{x0 | x1 | x2:#x}/len{length}/tmo{timeout}", chans, None))
    tmos = [999_999, 1_000_000, 1_000_001] + [1 << b for b in range(32)] + [(1 << b) | 1_000_000 for b in range(20, 32)]
    for t in tmos:
        chans = []
        for w in WORKERS:
            rng = random.Random(t & 0xFFFF)
            chans.append([("req", request(w, 0x200, 8, t, rng=rng), False, "rand"), ("idle", 24, "one")])
        out.append((f"A/timeout={t:#x}", chans, None))
    return out


def streams_stall():
    out = []
    for n in range(1, 9):
        for kind in ("ping", "valid", "reject", "mix"):
            for seed in range(3):
                chans = []
                for w in WORKERS:
                    rng = random.Random(seed_of(n, kind, seed, w))
                    ops = []
                    for i in range(n):
                        k = kind if kind != "mix" else rng.choice(["ping", "valid", "reject"])
                        words = ping(i + 1) if k == "ping" else request(
                            w, i + 1, rng.randint(1, 16), 1000,
                            x1=0 if k == "valid" else 0x20, rng=rng)
                        ops.append(("req", words, False, "zero"))
                    ops += [("idle", 12, "zero"), ("idle", 60, "one"),
                            ("req", request(w, 0x300, 4, 1000, rng=rng), False, "rand"), ("idle", 24, "one")]
                    chans.append(ops)
                out.append((f"B/{kind}/n{n}/s{seed}", chans, None))
    return out


def streams_reset():
    out = []
    for kind in ("ping", "valid"):
        for rr in ("one", "zero"):
            for k in range(24):
                chans = []
                for w in WORKERS:
                    rng = random.Random(k)
                    words = ping(7) if kind == "ping" else request(w, 7, 4, 1000, rng=rng)
                    chans.append([("req", words, False, rr), ("idle", 30, rr)])
                after = [[("req", request(w, 9, 4, 1000, rng=random.Random(1)), False, "one"), ("idle", 24, "one")]
                         for w in WORKERS]
                out.append((f"C/{kind}/rr{rr}/reset@{k}", chans, (k, after)))
    return out


class Chan:
    def __init__(self, ops, seed):
        self.todo, self.rng = list(ops), random.Random(seed)
        self.cur, self.wait, self.stuck = None, 0, False
        self.obs = {"results": [], "grants": [], "pays": [], "fault": False, "integ": False}

    def _next(self):
        while self.cur is None and self.todo:
            op = self.todo.pop(0)
            if op[0] == "req":
                self.cur = ["req", list(op[1]), op[3]]
            elif op[0] == "idle":
                self.cur = ["idle", op[1], op[2]]
            else:
                self.cur = ["recover"]

    def _rr(self, mode):
        return {"one": 1, "zero": 0}.get(mode, int(self.rng.random() < 0.6))

    def drive(self):
        self._next()
        c = self.cur
        if c is None:
            self.ins = (0, 0, 0, 1)
        elif c[0] == "recover":
            self.ins = (1, 0, 0, 0)
        elif c[0] == "idle":
            self.ins = (0, 0, 0, self._rr(c[2]))
        else:
            valid = 1 if c[2] != "rand" else int(self.rng.random() < 0.7)
            rr = self._rr(c[2]) if self.wait < 64 else 1  # never deadlock the test itself
            self.ins = (0, valid, c[1][0], rr)
        return self.ins

    def sample(self, o, in_reset):
        ready, rv, rd, grant, txn, ln, tmo, pv, pd, fault, integ = o
        rec, valid, _, rr = self.ins
        if in_reset:
            return
        if rv and rr and not rec:
            self.obs["results"].append(rd)
        if grant:
            self.obs["grants"].append((txn, ln, tmo))
        if pv:
            self.obs["pays"].append(pd)
        self.obs["fault"] = bool(fault)
        self.obs["integ"] = self.obs["integ"] or bool(integ)
        c = self.cur
        if c is None:
            return
        if c[0] == "recover":
            self.cur = None
        elif c[0] == "idle":
            c[1] -= 1
            if c[1] <= 0:
                self.cur = None
        else:
            if valid and ready:
                c[1].pop(0); self.wait = 0
                if not c[1]:
                    self.cur = None
            else:
                self.wait += 1
                if self.wait > 400:
                    self.stuck, self.cur, self.todo = True, None, []

    def done(self):
        return self.cur is None and not self.todo


COUNT = {'results': 0, 'grants': 0, 'pays': 0, 'resets': 0}


def run(sim, name, chans, reset, seed):
    proc = subprocess.Popen([str(sim)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    r1 = []  # R1 violations: activity shown while reset is low

    def cycle(rst, cs):
        ins = [c.drive() for c in cs]  # the host keeps driving under reset
        proc.stdin.write(f"{rst} " + " ".join(str(x) for i in ins for x in i) + "\n")
        proc.stdin.flush()
        out = list(map(int, proc.stdout.readline().split()))
        for i, c in enumerate(cs):
            o = out[11 * i:11 * i + 11]
            if not rst and (o[1] or o[3] or o[7]):
                r1.append({"channel": i, "res_valid": o[1], "grant": o[3], "pay_valid": o[7]})
            c.sample(o, not rst)

    after = reset[1] if reset is not None else None
    idle = [Chan([], 0), Chan([], 0)]
    for _ in range(4):
        cycle(0, idle)
    cs = [Chan(chans[i], (seed << 4) + i) for i in range(2)]
    phases = [cs]
    n = 0
    while not all(c.done() for c in cs) and n < 6000:
        if reset is not None and n == reset[0]:
            for _ in range(3):
                cycle(0, cs)
            cs = [Chan(reset[1][i], (seed << 4) + 8 + i) for i in range(2)]
            phases.append(cs)
            reset = None
            continue
        cycle(1, cs); n += 1
    for _ in range(8):
        cycle(1, cs)
    proc.stdin.close(); proc.wait()
    fails = []
    for i, w in enumerate(WORKERS):
        final = phases[-1][i]
        exp = expect(w, [("req", o[1], o[2]) if o[0] == "req" else o for o in (after[i] if after is not None else chans[i])])
        got = (final.obs["results"], final.obs["grants"], final.obs["pays"], final.obs["fault"])
        if tuple(exp) != got or final.obs["integ"] or final.stuck:
            fails.append({"channel": i, "expected": exp, "observed": got, "integ": final.obs["integ"], "stuck": final.stuck})
        if len(phases) == 2:  # before the reset: only an ordered prefix can be required
            first = phases[0][i]
            e = expect(w, [("req", o[1], o[2]) if o[0] == "req" else o for o in chans[i]])
            for key, idx in (("results", 0), ("grants", 1), ("pays", 2)):
                if first.obs[key] != e[idx][:len(first.obs[key])]:
                    fails.append({"channel": i, "before_reset": key, "expected_prefix_of": e[idx], "observed": first.obs[key]})
    for i in range(2):
        for ph in phases:
            for k in ('results', 'grants', 'pays'):
                COUNT[k] += len(ph[i].obs[k])
    COUNT['resets'] += len(phases) - 1
    if r1:
        fails.append({"R1_activity_under_reset": r1[:4]})
    return fails



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--classes", default="ABC")
    ap.add_argument("--stop-first", action="store_true", help="stop each class at its first failing stream")
    args = ap.parse_args()
    builders = {"A": streams_field_walk, "B": streams_stall, "C": streams_reset}
    summary = {"sim": str(args.sim), "classes": {}}
    total_fail = 0
    for cls in args.classes:
        streams = builders[cls]()
        failed = []
        for idx, (name, chans, reset) in enumerate(streams):
            f = run(args.sim, name, chans, reset, idx)
            if f:
                failed.append({"stream": name, "fails": f[:2]})
                if args.stop_first:
                    break
        summary["classes"][cls] = {"streams": len(streams), "failed_streams": len(failed),
                                   "first_failures": failed[:3]}
        total_fail += len(failed)
    summary["observed_totals"] = COUNT
    summary["verdict"] = "PASS" if total_fail == 0 else "FAIL"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({"verdict": summary["verdict"],
                      **{c: f'{v["failed_streams"]}/{v["streams"]} failed' for c, v in summary["classes"].items()}}))
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
