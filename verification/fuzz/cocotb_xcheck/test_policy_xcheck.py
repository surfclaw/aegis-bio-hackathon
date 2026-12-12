# P5.17 cocotb + Verilator cross-verification: rtl-ref/policy_fsm.v
# (combinational RTL reference) vs the independent Python policy model
# (host/policy_model.py). Independent RTL simulator (Verilator, not the BIO
# simulator), independent driver. Directed + seeded random vectors.
# Simulation-only evidence; not a proof.
import os, random, sys
from pathlib import Path

import cocotb
from cocotb.triggers import Timer
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from host import policy_model as pm

MAGIC = 0xA5


def ref(w0, w1, w2):
    status = pm.policy(w0, w1, w2)[0]
    return status


@cocotb.test()
async def xcheck(dut):
    rng = random.Random(0xC0FFEE)
    vecs = []
    # directed: valid headers then single-field corruptions
    for op, proto, ep in ((1, 0, 0), (3, 1, 1), (2, 0, 0)):
        base0 = (MAGIC << 24) | (op << 20) | (proto << 16) | (ep << 12)
        base1 = (7 << 16) | (4 if op != 2 else 0)
        for tmo in (0, 1, 5600, 999999, 1000000):
            vecs.append((base0, base1, tmo))
        vecs.append((base0, base1, 1000001))
        vecs.append((base0, base1, 0xFFFFFFFF))
        vecs.append((base0 ^ (0xFF << 24), base1, 1000))          # bad magic
        vecs.append((base0 ^ (0xF << 20), base1, 1000))           # bad opcode
        vecs.append((base0, (7 << 16) | 17, 1000))                # bad length
        vecs.append((base0, (7 << 16) | 0, 1000))                 # zero length
    for _ in range(20000):
        vecs.append((rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))
    mismatches = 0
    n = 0
    for w0, w1, w2 in vecs:
        dut.w0.value = w0
        dut.w1.value = w1
        dut.w2.value = w2
        await Timer(1, units="ns")
        got = int(dut.status.value)
        exp = ref(w0, w1, w2)
        n += 1
        if got != exp:
            mismatches += 1
            if mismatches <= 3:
                print(f"MISMATCH w0={w0:08X} w1={w1:08X} w2={w2:08X} rtl={got} model={exp}")
    print(f"COCOTB_XCHECK vectors={n} mismatches={mismatches} verdict={'PASS' if mismatches == 0 else 'FAIL'}")
    assert mismatches == 0


def test_runner():
    os.environ["PATH"] = os.path.expanduser("~/tools/p5_9/oss-cad-suite/bin") + ":" + os.environ["PATH"]
    runner = get_runner("verilator")
    runner.build(sources=[ROOT / "rtl-ref" / "policy_fsm.v"], hdl_toplevel="policy_fsm",
                 build_args=["-O1"], always=True)
    runner.test(hdl_toplevel="policy_fsm", test_module="test_policy_xcheck")


if __name__ == "__main__":
    test_runner()
