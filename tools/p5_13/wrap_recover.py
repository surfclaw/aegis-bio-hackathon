#!/usr/bin/env python3
"""P5.13: recovery after the ORIGINAL firmware hangs at the counter wrap.

Seeded test image (not a native 2^30-cycle run, see wrap_matrix.py). Per
worker: idle to MARGIN before the wrap, submit a 16 B transfer that the
pre-fix firmware does not finish, record the pins, then use the documented
host recovery (restart core, clear both banks) and run one 4 B transfer.
In the seeded image a core restart reloads the counter to 2^30 - 4,000,000
(native RTL reloads 0); either way the next transfer is far from the wrap.
usage: wrap_recover.py OUT_DIR FW_UART FW_SPI MARGIN [MARGIN ...]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "p5_13"))
import wrap_matrix as wm
from wrap_matrix import run_v12, run_four_core

CORE = {"UART": 0, "SPI": 1}


def session(out, mods, margin, worker):
    with run_v12.SimSession(out, run_four_core.config_for(out, mods)) as client:
        while client.cycle < wm.WRAP_AT - margin:
            client.run(min(1_000_000, wm.WRAP_AT - margin - client.cycle))
        first = wm.step(client, worker, 1, 16)
        pins = {k: (client.output >> v) & 1 for k, v in run_v12.PINS[worker].items()
                if isinstance(v, int)}
        row = {"margin": margin, "worker": worker, "first": first, "pins_after_first": pins}
        if not first["completed"]:
            client.restart_core_and_clear(CORE[worker], run_v12.REQUEST[worker],
                                          run_v12.RESULT[worker])
            client.advance(4096)
            row["pins_after_restart"] = {k: (client.output >> v) & 1
                                         for k, v in run_v12.PINS[worker].items()
                                         if isinstance(v, int)}
            row["after_restart"] = wm.step(client, worker, 2, 4)
            other = "SPI" if worker == "UART" else "UART"
            row["other_worker"] = wm.step(client, other, 3, 4)
        return row


def main():
    out = Path(sys.argv[1]).resolve()
    mods = [(0, sys.argv[2]), (1, sys.argv[3])]
    rows = []
    for margin in map(int, sys.argv[4:]):
        for worker in ("UART", "SPI"):
            row = session(out / f"m{margin}_{worker}", mods, margin, worker)
            rows.append(row)
            print(json.dumps(row), flush=True)
            ar = row.get("after_restart", {})
            print(f"RECOVER {worker} | 16 B transfer {margin} cycles before the wrap: "
                  + ("completed" if row["first"]["completed"] else "NOT COMPLETED")
                  + f" | pins then {row['pins_after_first']}"
                  + (f" | after core restart + FIFO clear: pins {row['pins_after_restart']}, "
                     f"4 B transfer {'completed' if ar.get('completed') else 'NOT COMPLETED'}"
                     if ar else ""), flush=True)
    (out / "result.json").write_text(json.dumps({"modules": sys.argv[2:4], "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
