#!/usr/bin/env python3
"""P5.12: does a worker transfer survive the 30-bit aclk_counter wrap?

bio-sim, two cores (UART worker, SPI worker). One transfer right after
start (control), then idle until just before cycle 2^30, then the same
transfer again so that its waits straddle the wrap. Simulation only.
usage: clock_wrap_sim.py UART|SPI OUT_DIR(under repo root) [MARGIN_CYCLES]
FW_UART / FW_SPI select the worker modules (default aegis12_uart, aegis12_spi).
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import model
import run_four_core
import run_v12

CHUNK = 2_000_000


def xfer(client, worker, txn):
    op, proto, ep = ((model.OP_UART_XFER, model.PROTO_UART, model.EP_UART) if worker == "UART"
                     else (model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI))
    try:
        r = run_v12.perform(client, worker, txn, op, proto, ep, 4, 1_000_000,
                            tx_data=bytes([0x11, 0x22, 0x33, 0x44]),
                            rx_data=bytes([0xA1, 0xB2, 0xC3, 0xD4]))
        return {"completed": True, "status": r["status"], "bytes_done": r["bytes_done"],
                "status_latency_cycles": r["status_latency_cycles"]}
    except Exception as exc:  # recorded, not hidden
        return {"completed": False, "error": f"{type(exc).__name__}: {exc}"[:300]}


def main():
    worker, out = sys.argv[1], Path(sys.argv[2]).resolve()
    margin = int(sys.argv[3]) if len(sys.argv) > 3 else 3000
    mods = [(0, os.environ.get("FW_UART", "aegis12_uart")), (1, os.environ.get("FW_SPI", "aegis12_spi"))]
    result = {"worker": worker, "margin_cycles": margin, "modules": [m for _, m in mods]}
    t0 = time.time()
    with run_v12.SimSession(out, run_four_core.config_for(out, mods)) as client:
        result["control_at_cycle"] = client.cycle
        result["control"] = xfer(client, worker, 1)
        target = (1 << 30) - margin
        while client.cycle < target:
            client.run(min(CHUNK, target - client.cycle))
        result["wrap_xfer_at_cycle"] = client.cycle
        result["wrap_xfer"] = xfer(client, worker, 2)
        result["cycle_after_wrap_xfer"] = client.cycle
        if not result["wrap_xfer"]["completed"]:
            client.run(CHUNK)
            result["result_fifo_level_2M_cycles_later"] = client.fifo_level(run_v12.RESULT[worker])
    result["wall_seconds"] = round(time.time() - t0)
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
