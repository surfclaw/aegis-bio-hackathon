#!/usr/bin/env python3
"""P5.12: bio-sim traffic (T1 UART stream, T2 SPI stream, T4 timeout) with the
aegis12d candidates against the same traffic with aegis12. Simulation only.
usage: candidate_d_regress.py OUT_DIR(under repo root)"""
import hashlib, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host")); sys.path.insert(0, str(ROOT / "host" / "v12"))
import run_four_core, run_sentinel

out = Path(sys.argv[1]).resolve()
sig = {}
for name, mods in (("aegis12", [(0, "aegis12_uart"), (1, "aegis12_spi")]),
                   ("aegis12d", [(0, "aegis12d_uart"), (1, "aegis12d_spi")])):
    res, _, _ = run_four_core.run(out / name, mods)
    (out / f"{name}.json").write_text(json.dumps(res, indent=1) + "\n")
    s = run_sentinel.signature(res)
    sig[name] = hashlib.sha256(json.dumps(s, sort_keys=True).encode()).hexdigest()
    statuses = [r["status"] for r in res["traffic"]["UART"]["results"] + res["traffic"]["SPI"]["results"]] if "results" in res["traffic"]["UART"] else None
    sig[name + "_statuses"] = statuses
sig["equal"] = sig["aegis12"] == sig["aegis12d"]
(out / "result.json").write_text(json.dumps(sig, indent=1) + "\n"); print(json.dumps(sig))
