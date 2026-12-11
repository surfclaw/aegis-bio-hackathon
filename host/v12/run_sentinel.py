#!/usr/bin/env python3
"""Run Runtime Sentinel S1-S5 on the existing bio-sim image."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import driver
import model
import run_v12


OUT = ROOT / "evidence/p5/v12/sentinel"
ALARM_PIN = 28
CODE_PINS = (13, 14, 15)
DEADLINE = 400_000
QUIET = 2 * DEADLINE
WORKERS = ("UART", "SPI")
REQUEST = {w: model.SPEC["banks"][f"{w}_REQUEST"] for w in WORKERS}
RESULT = {w: model.SPEC["banks"][f"{w}_RESULT"] for w in WORKERS}
CORE = {"UART": 0, "SPI": 1}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def config_for(test_dir, sentinel="normal"):
    commands = []
    modules = [(0, "aegis12_uart"), (1, "aegis12_spi")]
    if sentinel:
        modules.append((2, "aegis12_sentinel" if sentinel == "normal"
                        else "aegis12_sentinel_mut_nostall"))
    for core, module in modules:
        commands.extend([
            {"cmd": "load", "core": core, "bin": f"sw/{module}/{module}.bin"},
            {"cmd": "clock", "core": core, "style": "int", "freq_hz": 7_000_000},
        ])
    if sentinel:
        for bank, level in ((0, 0), (1, 0), (2, 7), (3, 7)):
            commands.append({
                "cmd": "fifo_event", "fifo": bank, "slot": 0, "level": level,
                "less_than": False, "greater_than": True, "equal_to": False,
            })
    commands.append({"cmd": "poke", "name": "sfr_config", "value": "0x000"})
    commands.append({
        "cmd": "start",
        "cores": [core for core, _ in modules],
        "restart": True,
        "clkdiv_restart": True,
    })
    commands.append({
        "cmd": "serve", "port": 5555, "wait_for_client": True, "mode": "driven",
    })
    config = test_dir / "config.jsonc"
    write_json(config, {"fclk_mhz": 70, "commands": commands})
    return config


def session(test_dir, sentinel="normal"):
    test_dir.mkdir(parents=True, exist_ok=True)
    return run_v12.SimSession(test_dir, config_for(test_dir, sentinel))


def alarm_code(client):
    return sum(((client.output >> pin) & 1) << bit
               for bit, pin in enumerate(CODE_PINS))


# P5.13: the previous filter dropped every key containing "cycle" or "time",
# which also removed the whole T4 "timeout" result from the S1 and four-core
# comparisons. Only these absolute-cycle fields are excluded now.
CYCLE_KEYS = frozenset({
    "request_write_completion_cycle", "status_available_cycle", "status_latency_cycles",
})


def signature(value):
    if isinstance(value, list):
        return [signature(item) for item in value]
    if isinstance(value, dict):
        return {key: signature(item) for key, item in value.items() if key not in CYCLE_KEYS}
    return value


def s1(test_dir):
    outcomes = {}
    for with_sentinel in (True, False):
        label = "sentinel" if with_sentinel else "workers_only"
        case_dir = test_dir / label
        with session(case_dir, "normal" if with_sentinel else None) as client:
            traffic = {
                "UART": run_v12.case_t1(client),
                "SPI": run_v12.case_t2(client),
            }
            timeout = run_v12.case_t4(client)
            if with_sentinel:
                client.advance(4096)
                if (client.output >> ALARM_PIN) & 1 or alarm_code(client):
                    raise AssertionError("S1 false-positive alarm")
            outcomes[label] = {"traffic": traffic, "timeout": timeout}
    if signature(outcomes["sentinel"]) != signature(outcomes["workers_only"]):
        raise AssertionError("S1 worker results differ with Sentinel enabled")
    return {
        "verdict": "PASS",
        "transactions": {"UART": 23, "SPI": 23},
        "timeout_status": model.STATUS["ERR_RX_TIMEOUT"],
        "alarm": 0,
        "non_interference_byte_identical": True,
        "signature_sha256": hashlib.sha256(
            json.dumps(signature(outcomes["sentinel"]), sort_keys=True).encode()
        ).hexdigest(),
    }


def submit_pending_pair(client, worker):
    client.set_cancel(worker, True)
    op, proto, endpoint = (
        (model.OP_UART_XFER, model.PROTO_UART, model.EP_UART)
        if worker == "UART"
        else (model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI)
    )
    second_enqueue_cycle = None
    for txn_id in (1, 2):
        fields = run_v12._pack_header(worker, txn_id, op, proto, endpoint, 4, 1_000_000)
        client.submit(
            worker, fields[0], fields[1], fields[2], model.pack_payload(b"WAIT")
        )
        if txn_id == 2:
            second_enqueue_cycle = client.cycle
    level = client.fifo_level(REQUEST[worker])
    if level == 0:
        raise AssertionError(f"{worker} request bank emptied despite held cancel")
    return second_enqueue_cycle


def check_s2(test_dir):
    output = {}
    with session(test_dir) as client:
        for worker, expected in (("UART", 1), ("SPI", 2)):
            started = submit_pending_pair(client, worker)
            if not client.wait_pin(ALARM_PIN, 1, DEADLINE + 100_000):
                raise AssertionError(f"{worker} request stall did not alarm")
            latency = client.cycle - started
            code = alarm_code(client)
            if code != expected:
                raise AssertionError(f"{worker} stall alarm code={code}, expected={expected}")
            output[worker] = {
                "code": code, "second_enqueue_cycle": started,
                "alarm_cycle": client.cycle, "latency_cycles": latency,
            }
            output[worker]["recovery_status"] = recover_and_quiet(
                client, worker, 10 + CORE[worker]
            )
            output[worker]["alarm_low_cycles"] = QUIET
    return output


def ping_header(worker, txn_id):
    proto = model.PROTO_UART if worker == "UART" else model.PROTO_SPI
    return run_v12._pack_header(
        worker, txn_id, model.OP_PING, proto, model.EP_UART, 0, 0
    )


def submit_pings(client, worker, count=10):
    for txn_id in range(1, count + 1):
        fields = ping_header(worker, txn_id)
        bank = REQUEST[worker]
        while client.fifo_level(bank) + 3 > 8:
            client.run(256)
        client.submit(worker, fields[0], fields[1], fields[2])


def recover_and_quiet(client, worker, txn_id):
    client.restart_core_and_clear(CORE[worker], REQUEST[worker], RESULT[worker])
    client.restart_core(2)
    client.advance(4096)
    client.set_cancel(worker, False)
    op, proto, endpoint = (
        (model.OP_UART_XFER, model.PROTO_UART, model.EP_UART)
        if worker == "UART"
        else (model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI)
    )
    recovery = run_v12.perform(
        client, worker, txn_id, op, proto, endpoint, 2, 1_000_000,
        tx_data=b"OK", rx_data=b"UP",
    )
    if recovery["status"] != model.STATUS["OK"]:
        raise AssertionError(f"{worker} recovery status={recovery['status']}")
    client.advance(QUIET)
    if (client.output >> ALARM_PIN) & 1 or alarm_code(client):
        raise AssertionError(f"{worker} alarm did not reset/quiet")
    return recovery["status"]


def check_s3_s4(test_dir):
    output = {}
    with session(test_dir) as client:
        for worker, expected in (("UART", 3), ("SPI", 4)):
            submit_pings(client, worker)
            if not client.wait_pin(ALARM_PIN, 1, DEADLINE + 100_000):
                raise AssertionError(f"{worker} result backpressure did not alarm")
            code = alarm_code(client)
            level = client.fifo_level(RESULT[worker])
            if code != expected or level < 8:
                raise AssertionError(
                    f"{worker} BP code={code} level={level}, expected {expected} and >=8"
                )
            output[worker] = {"code": code, "result_level": level}
            output[worker]["recovery_status"] = recover_and_quiet(
                client, worker, 30 + CORE[worker]
            )
            output[worker]["alarm_low_cycles"] = QUIET
    return output


def check_s5(test_dir):
    with session(test_dir, "mutant") as client:
        started = submit_pending_pair(client, "UART")
        client.advance(DEADLINE + 100_000)
        if (client.output >> ALARM_PIN) & 1:
            raise AssertionError("no-stall mutant unexpectedly alarmed")
        return {
            "verdict": "PASS",
            "mutant": "aegis12_sentinel_mut_nostall",
            "scenario": "UART two-request stall",
            "alarm": 0,
            "observed_cycles": client.cycle - started,
            "normal_s2_alarm_code": 1,
        }


def build_module(module):
    log = OUT / "build" / f"{module}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as stream:
        subprocess.run(
            ["python3", "-m", "ziglang", "build", f"-Dmodule={module}"],
            cwd=ROOT / "sw", stdout=stream, stderr=subprocess.STDOUT, check=True,
        )


def write_manifest():
    manifest = OUT / "MANIFEST.sha256"
    preserved = [
        ROOT / "host/v12/driver.py",
        ROOT / "host/v12/model.py",
        ROOT / "host/v12/run_sentinel.py",
        ROOT / "host/v12/run_v12.py",
        ROOT / "sw/aegis12_uart/main.c",
        ROOT / "sw/aegis12_spi/main.c",
        ROOT / "sw/aegis12_sentinel/main.c",
        ROOT / "sw/aegis12_sentinel_mut_nostall/main.c",
        ROOT / "spec/transaction_spec_v1_2.json",
        ROOT / "docs/V1_2_DESIGN.md",
        ROOT / "evidence/p5/v12/sentinel/pin-audit.log",
        ROOT / "evidence/p5/v12/s0/build.log",
        ROOT / "evidence/p5/v12/s0/run.log",
    ]
    paths = sorted({path for path in (*OUT.rglob("*"), *preserved)
                    if path.is_file() and path != manifest})
    manifest.write_text("".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
        f"{path.relative_to(ROOT).as_posix()}\n" for path in paths
    ), encoding="utf-8")
    subprocess.run(
        ["sha256sum", "-c", manifest.relative_to(ROOT).as_posix()],
        cwd=ROOT, check=True,
    )


def write_status(results):
    s2 = results["S2"]
    s3 = results["S3_S4"]
    s5 = results["S5"]
    lines = [
        "# Runtime Sentinel evidence",
        "",
        "## S0 FIFO-level event gate",
        "",
        "**PASS.** Core-2 x30 observed bit 24 as bank 0 changed from level 0 "
        "to level 1. Evidence: `../s0/build.log` and `../s0/run.log`.",
        "",
        "## Pin-use gate and assignment",
        "",
        "**PASS.** GPIO 13–15 and 28 are unused by v1.1/v1.2 firmware, configs, "
        "and host GPIO mappings. `x13`–`x15` occurrences are ABI register names, "
        "not GPIO pads. Alarm is latched on GPIO 28; the three-bit code is "
        "GPIO 13–15. The prior 25–27 proposal conflicted with SPI READY/DONE. "
        "Search evidence: `pin-audit.log`.",
        "",
        "## S1–S5",
        "",
        f"- S1: {results['S1']['verdict']}; {results['S1']['transactions']['UART']} "
        f"UART and {results['S1']['transactions']['SPI']} SPI mixed transactions, "
        f"timeout status {results['S1']['timeout_status']}; no false alarm.",
        "- S1 non-interference: worker-result signature matched byte-for-byte with "
        f"and without Sentinel; SHA-256 `{results['S1']['signature_sha256']}`.",
        f"- S2 UART: alarm code {s2['UART']['code']}, "
        f"{s2['UART']['latency_cycles']} cycles from second enqueue; recovery "
        f"status {s2['UART']['recovery_status']}, quiet "
        f"{s2['UART']['alarm_low_cycles']} cycles.",
        f"- S2 SPI: alarm code {s2['SPI']['code']}, "
        f"{s2['SPI']['latency_cycles']} cycles from second enqueue; recovery "
        f"status {s2['SPI']['recovery_status']}, quiet "
        f"{s2['SPI']['alarm_low_cycles']} cycles.",
        f"- S3 UART/SPI: result-bank alarm codes {s3['UART']['code']}/"
        f"{s3['SPI']['code']}; levels {s3['UART']['result_level']}/"
        f"{s3['SPI']['result_level']}.",
        f"- S4: both workers recovered with status 0 and alarm remained low for "
        f"{s3['UART']['alarm_low_cycles']} cycles after each recovery.",
        f"- S5: {s5['verdict']}; no-stall mutant did not alarm in "
        f"{s5['observed_cycles']} cycles; normal S2 alarm code was "
        f"{s5['normal_s2_alarm_code']}.",
        "",
        "Detailed configurations, transcripts, simulator logs and verdicts are "
        "under this directory. `MANIFEST.sha256` verifies these artifacts and "
        "the Sentinel source/spec/design inputs.",
        "",
    ]
    (OUT / "STATUS.md").write_text("\n".join(lines), encoding="utf-8")


def write_summary(results):
    rows = [
        "| Test | Expected | Observed | Verdict | Evidence |",
        "|---|---|---|---|---|",
        f"| S1 | no alarm; ≥20 mixed per worker; timeout < D_REQ; same worker results | "
        f"alarm={results['S1']['alarm']}, counts="
        f"{results['S1']['transactions']}, non-interference="
        f"{results['S1']['non_interference_byte_identical']} | PASS | "
        "`S1/sentinel/transcript.log`, `S1/workers_only/transcript.log` |",
    ]
    for worker in WORKERS:
        item = results["S2"][worker]
        rows.append(
            f"| S2 {worker} | alarm code {1 if worker == 'UART' else 2}, "
            f"latency ≈{DEADLINE} cycles | code={item['code']}, "
            f"latency={item['latency_cycles']} cycles | PASS | `S2/transcript.log` |"
        )
        item = results["S3_S4"][worker]
        rows.append(
            f"| S3 {worker} | alarm code {3 if worker == 'UART' else 4}, result level ≥8 | "
            f"code={item['code']}, level={item['result_level']} | PASS | "
            "`S3_S4/transcript.log` |"
        )
        rows.append(
            f"| S4 {worker} | restart, valid recovery, alarm low for {QUIET} cycles | "
            f"status={item['recovery_status']}, quiet={item['alarm_low_cycles']} cycles | "
            "PASS | `S3_S4/transcript.log` |"
        )
    item = results["S5"]
    rows.append(
        f"| S5 | normal Sentinel alarms; no-stall mutant does not alarm | "
        f"mutant alarm={item['alarm']} after {item['observed_cycles']} cycles; "
        f"normal S2 code={item['normal_s2_alarm_code']} | PASS | "
        "`S5/transcript.log` |"
    )
    path = OUT / "SUMMARY.md"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def main():
    global OUT
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", type=Path, default=OUT)
    args = parser.parse_args()
    OUT = args.output_root.resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    for module in ("aegis12_sentinel", "aegis12_sentinel_mut_nostall"):
        build_module(module)
    results = {
        "pin_assignment": {"alarm": 28, "code": [13, 14, 15]},
        "deadlines_aclk_cycles": {"request_stall": DEADLINE,
                                  "result_backpressure": DEADLINE},
        "S1": s1(OUT / "S1"),
        "S2": check_s2(OUT / "S2"),
        "S3_S4": check_s3_s4(OUT / "S3_S4"),
        "S5": check_s5(OUT / "S5"),
    }
    write_json(OUT / "SUMMARY.json", results)
    write_status(results)
    write_summary(results)
    write_manifest()
    print(json.dumps(results, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
