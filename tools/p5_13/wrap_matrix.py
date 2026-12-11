#!/usr/bin/env python3
"""P5.13: worker transfers at several offsets around the 30-bit counter wrap.

Uses the SEEDED test image (bio-sim:aegis-p513-seed): core_clk_count starts
at 2^30 - 4,000,000 when a core is enabled, so the wrap happens about
4,000,000 fclk after start. This is NOT a native 2^30-cycle run; the native
runs are in evidence/p5_12/clock_wrap. The exact enable cycle is not read
back, so "margin" is relative to host cycle 4,000,000 and is off by the
(small, fixed) number of cycles between simulator start and core enable.

Each session: idle to host cycle 4,000,000 - margin, then UART 4 B, SPI 4 B,
UART 16 B, SPI 16 B, UART PING, SPI PING, one rejected request per worker
(bad length) and one more 4 B transfer per worker.
usage: [FIRST=SPI] wrap_matrix.py OUT_DIR FW_UART FW_SPI MARGIN [MARGIN ...]
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import model
import run_four_core
import run_v12

run_v12.IMAGE = "bio-sim:aegis-p513-seed"
WRAP_AT = 4_000_000
KIND = {"UART": (model.OP_UART_XFER, model.PROTO_UART, model.EP_UART),
        "SPI": (model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI)}


def step(client, worker, txn, length, op=None):
    xop, proto, ep = KIND[worker]
    data = bytes((0x11 * (i + 1)) & 0xFF for i in range(min(length, 16)))
    rx = bytes((0xA1 + i) & 0xFF for i in range(min(length, 16)))
    start = client.cycle
    try:
        if op == "PING":
            r = run_v12.perform(client, worker, txn, model.OP_PING, proto, ep, 0, 0)
        elif length > 16:
            r = run_v12.perform(client, worker, txn, xop, proto, ep, length, 1_000_000)
        else:
            r = run_v12.perform(client, worker, txn, xop, proto, ep, length, 1_000_000,
                                tx_data=data, rx_data=rx)
        return {"worker": worker, "txn": txn, "len": length, "op": op or "XFER",
                "start_cycle": start, "completed": True, "status": r["status"],
                "bytes_done": r["bytes_done"], "wire_ok": r.get("wire_ok"),
                "rx_ok": r.get("rx_ok")}
    except Exception as exc:
        return {"worker": worker, "txn": txn, "len": length, "op": op or "XFER",
                "start_cycle": start, "completed": False,
                "error": f"{type(exc).__name__}: {exc}"[:200]}


def session(out, mods, margin):
    rows = []
    with run_v12.SimSession(out, run_four_core.config_for(out, mods)) as client:
        while client.cycle < WRAP_AT - margin:
            client.run(min(1_000_000, WRAP_AT - margin - client.cycle))
        plan = [("UART", 4, None), ("SPI", 4, None), ("UART", 16, None), ("SPI", 16, None),
                ("UART", 0, "PING"), ("SPI", 0, "PING"), ("UART", 17, None), ("SPI", 17, None),
                ("UART", 4, None), ("SPI", 4, None)]
        if os.environ.get("FIRST") == "SPI":   # SPI before UART in each pair
            plan = [plan[i ^ 1] for i in range(len(plan))]
        dead = set()
        for txn, (worker, length, op) in enumerate(plan, 1):
            if worker in dead:
                rows.append({"worker": worker, "txn": txn, "skipped_after_hang": True})
                continue
            row = step(client, worker, txn, length, op)
            rows.append(row)
            if not row["completed"]:
                dead.add(worker)
        end = client.cycle
    return {"margin": margin, "end_cycle": end, "rows": rows,
            "all_completed": all(r.get("completed") for r in rows)}


def main():
    out = Path(sys.argv[1]).resolve()
    mods = [(0, sys.argv[2]), (1, sys.argv[3])]
    results = []
    for margin in map(int, sys.argv[4:]):
        res = session(out / f"m{margin}", mods, margin)
        results.append(res)
        print(margin, res["all_completed"], [(r.get("status"), r.get("bytes_done")) for r in res["rows"]], flush=True)
        done = sum(1 for r in res["rows"] if r.get("completed"))
        print(f"WRAP {sys.argv[2]} + {sys.argv[3]} | {margin:>7} cycles before the wrap | "
              f"{done}/{len(res['rows'])} requests answered | "
              + ("all completed" if res["all_completed"] else "NOT COMPLETED (worker stopped)"), flush=True)
    (out / "result.json").write_text(json.dumps({"modules": sys.argv[2:4], "results": results}, indent=1) + "\n")


if __name__ == "__main__":
    main()
