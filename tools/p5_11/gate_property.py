#!/usr/bin/env python3
"""P5.11 property-based test of the AEGIS gate RTL (Hypothesis).

Property: for any request/recover sequence on both channels, the Verilator
simulation of the RTL produces the same results, grants, forwarded payload
words and fault state as the P5.9 reference model. Unlike the seeded
differential, every header field is drawn from its full range (with the spec
boundary values mixed in), payloads may be cut short, and a failing case is
shrunk by Hypothesis.
"""
import argparse
import json
import random
import sys
from pathlib import Path

from hypothesis import HealthCheck, Phase, given, seed, settings, strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "p5_9"))
import gate_differential as gd
import model

u32 = st.integers(0, 0xFFFFFFFF)
nib = st.integers(0, 15)


def biased(good, rest):
    """Mostly the listed values, sometimes anything in range."""
    return st.one_of(*[st.sampled_from(good)] * 5, rest)


@st.composite
def request(draw):
    magic = draw(biased([0xA5] * 8 + [0xA4, 0x00], st.integers(0, 255)))
    op, proto, ep = draw(biased([(1, 0, 0), (3, 1, 1), (2, 0, 0), (1, 0, 0), (3, 1, 1)],
                                st.tuples(nib, nib, nib)))
    if draw(st.integers(0, 9)) == 0:
        proto, ep = draw(nib), draw(nib)
    w0 = (magic << 24) | (op << 20) | (proto << 16) | (ep << 12) | draw(st.sampled_from([0, 0, 0xFFF]))
    length = draw(biased([0, 1, 4, 5, 15, 16, 16, 17], st.integers(0, 0xFFFF)))
    w1 = (draw(st.integers(0, 0xFFFF)) << 16) | length
    w2 = draw(biased([0, 1, 1000, 1_000_000, 1_000_001], u32))
    full = model.payload_words(w0, w1)
    count = full if draw(st.integers(0, 7)) else draw(st.integers(0, full))
    return [w0, w1, w2] + [draw(u32) for _ in range(count)]


@st.composite
def channel_ops(draw):
    ops = []
    for _ in range(draw(st.integers(1, 8))):
        kind = draw(st.sampled_from(["push", "push", "push", "push", "recover", "hold"]))
        if kind == "recover":
            ops.append(("recover",))
        else:
            ops.append(("push", draw(request()), kind == "hold"))
            if kind == "hold":
                ops.append(("recover",))
    return ops


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", required=True, type=Path)
    ap.add_argument("--examples", type=int, default=400)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    stats = {"examples": 0, "request_words": 0, "grants": 0, "payload_words": 0, "faults": 0, "rejected_no_fault": 0}

    @seed(0x5B11)
    @settings(max_examples=args.examples, deadline=None, database=None,
              suppress_health_check=list(HealthCheck),
              phases=[Phase.generate, Phase.shrink])
    @given(st.tuples(channel_ops(), channel_ops()), st.integers(0, 2**32 - 1))
    def prop(ops2, drive_seed):
        obs = gd.run_stream(args.sim, list(ops2), drive_seed)
        stats["examples"] += 1
        for c in range(2):
            exp = gd.model_run(gd.WORKERS[c], ops2[c])
            stats["request_words"] += sum(len(o[1]) for o in ops2[c] if o[0] == "push")
            stats["grants"] += len(exp[1]); stats["payload_words"] += len(exp[2]); stats["faults"] += exp[3]
            stats["rejected_no_fault"] += sum(((r >> 8) & 0xFF) > 1 for r in exp[0])
            got = (obs[c]["results"], obs[c]["grants"], obs[c]["pays"], obs[c]["fault"])
            assert tuple(exp) == got and not obs[c]["integ"], (c, exp, got)

    verdict, detail = "PASS", None
    try:
        prop()
    except AssertionError as err:
        verdict, detail = "FAIL", str(err)[:600]
    summary = {"sim": str(args.sim), "max_examples": args.examples, "hypothesis_seed": "0x5b11",
               **stats, "verdict": verdict, "shrunk_counterexample": detail}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary)[:900])
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
