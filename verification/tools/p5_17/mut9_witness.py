#!/usr/bin/env python3
"""P5.17 decisive witness for MCY mutation 9 (surviving in P5.11/P5.12).

Mutation 9: cnot1 on hdr_w2 capture register bit 25, ctrl bit 28
(aegis_recovery_uart.v:234). Because aegis_gate_chan.sv assigns
grant_timeout_o = hdr_w2 unconditionally, the flipped bit is observable on
grant_timeout_o even when the request is rejected (grant never asserted).
P5.11 PDR FAIL already proved a difference exists; this test produces the
concrete input stream that shows it, which P5.12's directed suite lacked
(it only compares grant tuples when a grant occurs).

Drives one UART request: w0 valid UART xfer, w1 txn=7 len=4,
w2 = 0x10000000 (bit28=1 -> ctrl active, bit25 flips in mutant). Compares the
raw per-cycle outputs of the unmutated design and mutant 9 column by column.
Negative control: unmutated vs unmutated must be identical.
Simulation only (verilator); RTL-level evidence, not firmware-level.
"""
import subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "experiments" / "p5_17" / "mcy9"
S = Path.home() / "tools" / "p5_9" / "oss-cad-suite"
DB = ROOT / "experiments" / "p5_11" / "mcy" / "gate" / "database"
TB = ROOT / "experiments" / "p5_12" / "mcy" / "tb" / "gate_tb_rst.cpp"

MAGIC = 0xA5
W0 = (MAGIC << 24) | (1 << 20) | (0 << 16) | 0  # UART xfer, proto 0, endpoint 0
W1 = (7 << 16) | 4                              # txn 7, len 4
W2 = 0x10000000                                 # bit28 set, bit25 clear


def build(mut_id, dest):
    dest.mkdir(parents=True, exist_ok=True)
    mut_line = (DB / "mutations.txt").read_text().splitlines()[mut_id - 1]
    (dest / "input.txt").write_text(f"1 {mut_line}\n")
    env = {"PATH": f"{S}/bin:{__import__('os').environ['PATH']}",
           "__shell_plus_copy__": "1"}
    import os
    env = dict(os.environ)
    env["PATH"] = f"{S}/bin:{env['PATH']}"
    subprocess.run(["bash", f"{S}/share/mcy/scripts/create_mutated.sh", "-d", str(DB / "design.il")],
                   cwd=dest, env=env, capture_output=True, check=True)
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-O1",
                    "--top-module", "aegis_gate", "-Wno-fatal", str(TB),
                    "--Mdir", "obj", "mutated.v"],
                   cwd=dest, env=env, capture_output=True, check=True)
    return dest / "obj" / "Vaegis_gate"


def run(sim):
    """Interactive drive; returns per-cycle output rows for channel 0."""
    p = subprocess.Popen([str(sim)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True, bufsize=1)
    rows = []

    def step(rst, rd):
        p.stdin.write(f"{rst} 0 1 {rd} 1 0 0 0 0\n")
        p.stdin.flush()
        line = p.stdout.readline().split()
        # first 11 numbers = channel 0
        rows.append(tuple(int(x) for x in line[:11]))
        return rows[-1]

    for _ in range(4):
        step(0, 0)
    words = [W0, W1, W2]
    wi = 0
    for cyc in range(200):
        rd = words[wi] if wi < len(words) else 0
        r = step(1, rd)
        if wi < len(words) and r[0] == 1:  # req_ready: word consumed
            wi += 1
        if wi == len(words) and cyc > 40:
            break
    p.stdin.close()
    p.wait()
    return rows


def col(rows, i):
    return [r[i] for r in rows]


def main():
    ctrl = build(1, OUT / "ctrl")     # id 1 = unmutated control
    mut = build(9, OUT / "m9")
    rc = run(ctrl)
    rm = run(mut)
    rn = run(ctrl)                    # negative control: identical
    n = min(len(rc), len(rm))
    diffs = [(i, rc[i], rm[i]) for i in range(n) if rc[i] != rm[i]]
    timeout_ctrl = col(rc, 6)
    timeout_mut = col(rm, 6)
    tdiff = [(i, a, b) for i, (a, b) in enumerate(zip(timeout_ctrl, timeout_mut)) if a != b]
    print(f"cycles ctrl={len(rc)} mut={len(rm)} row_diffs={len(diffs)} timeout_diffs={len(tdiff)}")
    print(f"negative_control_identical={rc == rn}")
    if tdiff:
        i, a, b = tdiff[0]
        print(f"first_timeout_diff cycle={i} ctrl=0x{a:08X} mut=0x{b:08X} xored=0x{a ^ b:08X}")
        print(f"ctrl bit25={(a >> 25) & 1} mut bit25={(b >> 25) & 1} ctrl bit28={(a >> 28) & 1}")
    other = [d for d in diffs if not any(d[0] == t[0] and d[1][6] != d[2][6] for t in tdiff) or
             any(d[1][k] != d[2][k] for k in range(11) if k != 6)]
    print(f"non_timeout_diffs={len(other)}")
    print(f"ctrl grant column nonzero={any(col(rc, 3))} mut grant nonzero={any(col(rm, 3))}")
    print(f"ctrl res rows={sum(1 for r in rc if r[1])} mut res rows={sum(1 for r in rm if r[1])}")
    verdict = bool(tdiff) and not other and rc == rn
    print(f"WITNESS_DECISIVE={verdict}")
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())
