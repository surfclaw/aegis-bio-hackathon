#!/usr/bin/env python3
"""Decode the whole UART TX pin of P5.6 fault/recovery runs with Pavona uart_rx.

Reuses the P5.4 Verilator testbench (experiments/p5_4/pavona_rx) and its
bit period (539 fclk). The capture spans the entire scenario, including the
FAULT window, so any byte the faulted worker sent would appear as an extra
received byte. Simulation only.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "p5_6"))
import fail_closed as fc

TB = "experiments/p5_4/pavona_rx"
BIT_PERIOD = 539


def docker(cmd, log):
    full = ["docker", "run", "--rm", "--user", "1000:1000", "-v", f"{ROOT}:/work",
            "-w", "/work", "--entrypoint", "/bin/sh", "bio-sim:aegis-p5", "-c", cmd]
    done = subprocess.run(full, capture_output=True, text=True)
    log.write_text(f"command={cmd}\n{done.stdout}{done.stderr}exit={done.returncode}\n")
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True, type=Path)
    args = ap.parse_args()
    run_dir = ROOT / args.run_dir
    run_dir.mkdir(parents=True, exist_ok=False)
    rel = run_dir.relative_to(ROOT)
    build = docker(
        f"verilator --cc --exe --build --top-module uart_rx --Mdir {rel}/obj_dir "
        f"-Wno-fatal /work/{TB}/third_party/uart_rx.sv /work/{TB}/uart_rx_tb.cpp",
        run_dir / "verilator-build.log")
    if build.returncode:
        print("BUILD_FAILED"); return 1
    summary = {}
    for index, name in enumerate(("F01", "F14")):
        result = fc.run_scenario(run_dir, name, fc.SCENARIOS[name],
                                 seed_index=list(fc.SCENARIOS).index(name))
        edges, _, _ = fc.cp.read_monitor_edges(run_dir / name / "simulator.log")
        uart = sorted((n for n in result["normals"] if n["worker"] == "UART"),
                      key=lambda n: n["done"])
        expected = b"".join(bytes.fromhex(n["tx"]) for n in uart)
        test = run_dir / name
        (test / "tx_edges.csv").write_text(
            "0,1\n" + "".join(f"{c},{new}\n" for c, _old, new in edges.get(20, [])))
        (test / "expected.hex").write_text("".join(f"{b:02x}\n" for b in expected))
        done = docker(f"/work/{rel}/obj_dir/Vuart_rx /work/{rel}/{name}/tx_edges.csv "
                      f"/work/{rel}/{name}/expected.hex {BIT_PERIOD}",
                      run_dir / f"pavona-{name}.log")
        out = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
        summary[name] = {
            "scenario_verdict": result["verdict"], "expected_bytes": len(expected),
            "expected_hex": expected.hex(), "observed_hex": out.get("observed_hex"),
            "testbench_exit": done.returncode, "testbench_fields": out,
            "verdict": "PASS" if done.returncode == 0 and
                       out.get("observed_hex") == expected.hex() else "FAIL",
        }
        print(name, summary[name]["verdict"], len(expected))
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
