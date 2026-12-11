#!/usr/bin/env python3
"""P5.11: all four BIO cores running at once in bio-sim.

core 0 UART worker, core 1 SPI worker, core 2 Runtime Sentinel,
core 3 heartbeat (toggles pin 25, uses no FIFO bank).
Check: the worker results (T1, T2, T4; absolute-cycle fields removed) equal those of a
two-core run of the same traffic, the Sentinel raises no alarm, and the
heartbeat pin is seen at both levels. Simulation only.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import run_sentinel
import run_v12

BEAT_PIN = 25
FOUR = [(0, "aegis12_uart"), (1, "aegis12_spi"), (2, "aegis12_sentinel"), (3, "aegis12_heartbeat")]
TWO = FOUR[:2]


def config_for(test_dir, modules):
    commands = []
    for core, module in modules:
        commands += [
            {"cmd": "load", "core": core, "bin": f"sw/{module}/{module}.bin"},
            {"cmd": "clock", "core": core, "style": "int", "freq_hz": 7_000_000},
        ]
    if len(modules) > 2:
        for bank, level in ((0, 0), (1, 0), (2, 7), (3, 7)):
            commands.append({"cmd": "fifo_event", "fifo": bank, "slot": 0, "level": level,
                             "less_than": False, "greater_than": True, "equal_to": False})
    commands += [
        {"cmd": "poke", "name": "sfr_config", "value": "0x000"},
        {"cmd": "start", "cores": [c for c, _ in modules], "restart": True, "clkdiv_restart": True},
        {"cmd": "serve", "port": 5555, "wait_for_client": True, "mode": "driven"},
    ]
    test_dir.mkdir(parents=True, exist_ok=True)
    path = test_dir / "config.jsonc"
    path.write_text(json.dumps({"fclk_mhz": 70, "commands": commands}, indent=2) + "\n")
    return path


def run(test_dir, modules):
    beat = set()
    with run_v12.SimSession(test_dir, config_for(test_dir, modules)) as client:
        traffic = {"UART": run_v12.case_t1(client), "SPI": run_v12.case_t2(client)}
        timeout = run_v12.case_t4(client)
        for _ in range(64):
            client.advance(97)
            beat.add((client.output >> BEAT_PIN) & 1)
        alarm = (client.output >> run_sentinel.ALARM_PIN) & 1 or run_sentinel.alarm_code(client)
    return {"traffic": traffic, "timeout": timeout}, sorted(beat), alarm


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    for module in ("aegis12_sentinel", "aegis12_heartbeat"):
        run_sentinel.build_module(module)
    four, beat4, alarm4 = run(out / "four_core", FOUR)
    two, beat2, _ = run(out / "two_core", TWO)
    same = run_sentinel.signature(four) == run_sentinel.signature(two)
    digest = hashlib.sha256(json.dumps(run_sentinel.signature(four), sort_keys=True).encode()).hexdigest()
    result = {
        "cores_started": [c for c, _ in FOUR],
        "worker_results_equal_to_two_core_run": same,
        "compared_sections": sorted(run_sentinel.signature(four)),
        "worker_result_signature_sha256": digest,
        "sentinel_alarm": alarm4,
        "heartbeat_levels_seen_four_core": beat4,
        "heartbeat_levels_seen_two_core": beat2,
        "verdict": "PASS" if same and not alarm4 and beat4 == [0, 1] and beat2 == [0] else "FAIL",
    }
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
