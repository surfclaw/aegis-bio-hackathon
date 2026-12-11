#!/usr/bin/env python3
"""Run one Embench verification kernel on BIO and report target cycles."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import run_v12


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--binary", required=True)
    parser.add_argument("--expected", required=True, type=int)
    args = parser.parse_args()

    output = (ROOT / args.output).resolve()
    binary = Path(args.binary)
    if binary.is_absolute():
        binary_arg = binary.relative_to(ROOT).as_posix()
    else:
        binary_arg = binary.as_posix()
    output.mkdir(parents=True, exist_ok=True)
    config = output / "config.jsonc"
    config.write_text(json.dumps({
        "fclk_mhz": 70,
        "commands": [
            {"cmd": "load", "core": 0, "bin": binary_arg},
            {"cmd": "clock", "core": 0, "style": "int", "freq_hz": 7000000},
            {"cmd": "poke", "name": "sfr_config", "value": "0x000"},
            {"cmd": "start", "cores": [0], "restart": True,
             "clkdiv_restart": True},
            {"cmd": "serve", "port": 5555, "wait_for_client": True,
             "mode": "driven"},
        ],
    }, indent=2) + "\n", encoding="utf-8")

    with run_v12.SimSession(output, config) as client:
        if not client.wait_fifo_level(2, 3, max_cycles=1_000_000):
            raise RuntimeError("BIO did not publish three result words")
        result, valid, aclk_counter_delta = client.fifo_read(2, 3)

    if valid != 1 or result != args.expected:
        raise AssertionError(
            f"validation failed: result={result}, valid={valid}, "
            f"expected={args.expected}"
        )
    record = {
        "verdict": "PASS",
        "result": result,
        "expected_result": args.expected,
        "verify_benchmark": valid,
        "bio_aclk_cycles": aclk_counter_delta,
        "target_core_cycles_floor": aclk_counter_delta // 10,
        "target_core_cycles_ceiling": (aclk_counter_delta + 9) // 10,
        "aclk_phase_remainder": aclk_counter_delta % 10,
        "core_clock_hz": 7000000,
        "simulator_image": run_v12.IMAGE,
    }
    (output / "result.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(record, sort_keys=True))


if __name__ == "__main__":
    main()
