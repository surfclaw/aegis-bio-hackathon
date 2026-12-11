#!/usr/bin/env python3
"""Measure the v1.2 policy workers against minimal plain-worker baselines."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import random
import re
import statistics
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import driver
import model
import run_v12


OUT = ROOT / "evidence" / "p5" / "bench"
WORKERS = ("UART", "SPI")
FIRMWARES = ("aegis", "plain")
LENGTHS = (1, 8, 16)
FCLK_MHZ = 70
FCLK_PERIOD_PS = 14286
LOG_LIMIT = 20 * 1024 * 1024
REQUEST = {name: model.SPEC["banks"][f"{name}_REQUEST"] for name in WORKERS}
RESULT = {name: model.SPEC["banks"][f"{name}_RESULT"] for name in WORKERS}
CORE = {"UART": 0, "SPI": 1}
DONE = {"UART": 17, "SPI": 27}
PINS = {
    "UART": {"tx": 20, "rx": 19},
    "SPI": {"sck": 21, "mosi": 22, "miso": 23, "cs": 24},
}


def json_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def firmware_module(worker, firmware):
    return f"{firmware}12_{worker.lower()}"


def make_config(test_dir, workers, firmware_by_worker=None, monitor_pins=()):
    test_dir.mkdir(parents=True, exist_ok=True)
    firmware_by_worker = firmware_by_worker or {
        worker: "aegis" for worker in workers
    }
    commands = []
    for worker in workers:
        core = CORE[worker]
        module = firmware_module(worker, firmware_by_worker[worker])
        commands.append({
            "cmd": "load",
            "core": core,
            "bin": f"sw/{module}/{module}.bin",
        })
        commands.append({
            "cmd": "clock",
            "core": core,
            "style": "int",
            "freq_hz": 7_000_000,
        })
    if workers:
        commands.append({"cmd": "poke", "name": "sfr_config", "value": "0x000"})
    for pin in dict.fromkeys(monitor_pins):
        commands.append({"cmd": "monitor", "signal": "gpio_out", "bit": pin})
    if workers:
        commands.append({
            "cmd": "start",
            "cores": [CORE[worker] for worker in workers],
            "restart": True,
            "clkdiv_restart": True,
        })
    commands.append({
        "cmd": "serve",
        "port": 5555,
        "wait_for_client": True,
        "mode": "driven",
    })
    config = test_dir / "config.jsonc"
    config.write_text(json.dumps(
        {"fclk_mhz": FCLK_MHZ, "commands": commands}, indent=2
    ) + "\n", encoding="utf-8")
    return config


def monitor_pins(workers):
    pins = []
    for worker in workers:
        pins.extend((DONE[worker],))
    return pins


def pack_valid(worker, txn_id, length, timeout=1_000_000):
    if worker == "UART":
        op, proto, endpoint = model.OP_UART_XFER, model.PROTO_UART, model.EP_UART
    else:
        op, proto, endpoint = model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI
    return run_v12._pack_header(
        worker, txn_id, op, proto, endpoint, length, timeout
    )


def expected_payload(worker, rx_data, w0, w1, w2):
    prediction = model.predict(worker, w0, w1, w2, received=rx_data)
    if prediction.status != model.STATUS["OK"]:
        raise AssertionError(f"valid benchmark request predicted {prediction.status}")
    return prediction


def decode_monitor_rises(log_path, pin):
    text = log_path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        rf"\[mon\] cyc=(\d+) \(\d+ ps\)\s+gpio_out\[{pin}\]: 0 -> 1"
    )
    return [int(match.group(1)) for match in pattern.finditer(text)]


def sim_time(log_path):
    text = log_path.read_text(encoding="utf-8", errors="replace")
    matches = re.findall(
        r"\[done\] sim_time = (\d+) ps\s+\((\d+) cycles\)", text
    )
    if not matches:
        raise RuntimeError(f"missing final simulator time in {log_path}")
    time_ps, run_cycles = matches[-1]
    return {"time_ps": int(time_ps), "sim_run_cycles": int(run_cycles)}


def request_start_counts(client):
    return {
        "tx": len(client.transitions[20]),
        "sck": len(client.transitions[21]),
        "mosi": len(client.transitions[22]),
        "cs": len(client.transitions[24]),
    }


def has_pin_activity(client, worker, counts):
    if worker == "UART":
        return len(client.transitions[20]) != counts["tx"]
    return (
        len(client.transitions[21]) != counts["sck"] or
        len(client.transitions[22]) != counts["mosi"] or
        len(client.transitions[24]) != counts["cs"]
    )


def check_result_words(worker, txn_id, length, rx_data, words):
    if not words:
        raise AssertionError(f"{worker} returned no result words")
    w0, w1, w2 = pack_valid(worker, txn_id, length)
    expected = expected_payload(worker, rx_data, w0, w1, w2)
    if tuple(words[:-1]) != expected.data_words:
        raise AssertionError(
            f"{worker} data mismatch: expected={expected.data_words} "
            f"observed={tuple(words[:-1])}"
        )
    if words[-1] != expected.status_word:
        raise AssertionError(
            f"{worker} status mismatch: expected=0x{expected.status_word:08x} "
            f"observed=0x{words[-1]:08x}"
        )
    return expected


def build_plain(run_root):
    build_dir = run_root / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    failures = []
    for module in ("plain12_uart", "plain12_spi"):
        log_path = build_dir / f"{module}.log"
        with log_path.open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                [sys.executable, "-m", "ziglang", "build", f"-Dmodule={module}"],
                cwd=ROOT / "sw",
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
        if completed.returncode != 0:
            failures.append(f"{module}: exit {completed.returncode} ({log_path})")
            continue
        binary = ROOT / "sw" / module / f"{module}.bin"
        if not binary.is_file():
            failures.append(f"{module}: missing binary {binary} ({log_path})")
            continue
        results[module] = {
            "binary": binary.relative_to(ROOT).as_posix(),
            "bytes": binary.stat().st_size,
            "build_log": log_path.relative_to(ROOT).as_posix(),
        }
    if failures:
        raise RuntimeError("plain firmware build failures: " + "; ".join(failures))
    results["assembly_call_scan"] = scan_generated_assembly_calls(run_root)
    return results


def scan_generated_assembly_calls(run_root):
    symbols = ("memset", "memcpy", "__mulsi3", "__udivsi3", "__umodsi3")
    pattern = re.compile(r"\b(?:call|tail)\s+(?:" +
                         "|".join(re.escape(symbol) for symbol in symbols) +
                         r")\b")
    modules = ("aegis12_uart", "aegis12_spi", "plain12_uart", "plain12_spi")
    report = [
        "Targeted call/tail scan in generated .rs assembly strings.",
        "Symbols: " + ", ".join(symbols),
    ]
    failures = []
    for module in modules:
        path = ROOT / "sw" / module / f"{module}.rs"
        matches = [
            (line_number, line.strip())
            for line_number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            )
            if pattern.search(line)
        ]
        if matches:
            report.extend(
                f"{module}/{path.name}:{line_number}: {line}"
                for line_number, line in matches
            )
            failures.append(module)
        else:
            report.append(f"{module}: no targeted call/tail references")
    log_path = run_root / "build" / "assembly-call-scan.log"
    log_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    if failures:
        raise RuntimeError(
            "targeted compiler-runtime calls found in: " + ", ".join(failures)
        )
    return log_path.relative_to(ROOT).as_posix()


def run_b1(run_root):
    outcomes = {}
    for worker in WORKERS:
        edge_pin = PINS[worker]["tx"] if worker == "UART" else PINS[worker]["cs"]
        for firmware in FIRMWARES:
            for length in LENGTHS:
                test_dir = run_root / "B1" / firmware / worker / f"len{length}"
                config = make_config(
                    test_dir, (worker,), {worker: firmware}, (edge_pin,)
                )
                tx_data = bytes((i * 37 + length) & 0xFF for i in range(length))
                w0, w1, w2 = pack_valid(worker, 1, length)
                with run_v12.SimSession(test_dir, config) as client:
                    client.submit(
                        worker, w0, w1, w2, model.pack_payload(tx_data)
                    )
                    start_cycle = client.cycle
                    edge_cycle = None
                    for _ in range(10_000):
                        changes = client.run(1)
                        falling = [
                            cycle for cycle, old, new in changes[edge_pin]
                            if old == 1 and new == 0
                        ]
                        if falling:
                            edge_cycle = falling[0]
                            break
                    if edge_cycle is None:
                        raise RuntimeError(
                            f"{firmware} {worker} len{length}: no first edge"
                        )
                item = {
                    "firmware": firmware,
                    "worker": worker,
                    "length": length,
                    "header_write_completion_cycle": start_cycle,
                    "first_edge_cycle": edge_cycle,
                    "cycles": edge_cycle - start_cycle,
                    "edge": "UART TX falling" if worker == "UART" else "SPI CS falling",
                    "header_pop_to_first_edge": "not measured",
                    "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
                    "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
                }
                json_write(test_dir / "result.json", item)
                outcomes[f"{firmware}_{worker}_{length}"] = item
    pairs = {}
    for worker in WORKERS:
        for length in LENGTHS:
            aegis = outcomes[f"aegis_{worker}_{length}"]["cycles"]
            plain = outcomes[f"plain_{worker}_{length}"]["cycles"]
            pairs[f"{worker}_len{length}"] = {
                "aegis_cycles": aegis,
                "plain_cycles": plain,
                "aegis_minus_plain_cycles": aegis - plain,
            }
    return {"measurements": outcomes, "pairs": pairs}


def run_b2(run_root):
    outcomes = {}
    for worker in WORKERS:
        done_pin = DONE[worker]
        for firmware in FIRMWARES:
            test_dir = run_root / "B2" / firmware / worker
            config = make_config(
                test_dir, (worker,), {worker: firmware}, (done_pin,)
            )
            rng = random.Random(0xB202 + (0 if worker == "UART" else 1) +
                                (0 if firmware == "aegis" else 0x100))
            records = []
            with run_v12.SimSession(test_dir, config) as client:
                for txn_id in range(1, 21):
                    tx_data = bytes(rng.randrange(256) for _ in range(16))
                    rx_data = bytes(rng.randrange(256) for _ in range(16))
                    result = run_v12.perform(
                        client, worker, txn_id,
                        model.OP_UART_XFER if worker == "UART" else model.OP_SPI_XFER,
                        model.PROTO_UART if worker == "UART" else model.PROTO_SPI,
                        model.EP_UART if worker == "UART" else model.EP_SPI,
                        16, 1_000_000, tx_data=tx_data, rx_data=rx_data,
                    )
                    records.append({
                        **result,
                        "tx_data": tx_data.hex(),
                        "rx_data": rx_data.hex(),
                    })
            done_cycles = decode_monitor_rises(test_dir / "simulator.log", done_pin)
            if len(done_cycles) != 20:
                raise RuntimeError(
                    f"{firmware} {worker}: expected 20 DONE rises, got {len(done_cycles)}"
                )
            latencies = [item["status_latency_cycles"] for item in records]
            if any(value <= 0 for value in latencies):
                raise AssertionError(f"non-positive {worker} latency: {latencies}")
            item = {
                "firmware": firmware,
                "worker": worker,
                "n": len(latencies),
                "cycles": latencies,
                "mean_cycles": statistics.mean(latencies),
                "min_cycles": min(latencies),
                "max_cycles": max(latencies),
                "transactions": records,
                "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
                "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
            }
            json_write(test_dir / "result.json", item)
            outcomes[f"{firmware}_{worker}"] = item
    return outcomes


def run_empty_sim(test_dir, workers, firmware_by_worker):
    config = make_config(
        test_dir, workers, firmware_by_worker, monitor_pins(workers)
    )
    with run_v12.SimSession(test_dir, config):
        pass
    result = sim_time(test_dir / "simulator.log")
    json_write(test_dir / "result.json", result)
    return result


def run_b3_batch(run_root, worker, firmware, count=50):
    test_dir = run_root / "B3" / firmware / worker / "traffic"
    config = make_config(
        test_dir, (worker,), {worker: firmware}, monitor_pins((worker,))
    )
    rng = random.Random(0xB300 + (0 if worker == "UART" else 1) +
                        (0 if firmware == "aegis" else 0x100))
    transactions = []
    starts = []
    with run_v12.SimSession(test_dir, config) as client:
        for txn_id in range(1, count + 1):
            tx_data = bytes(rng.randrange(256) for _ in range(16))
            rx_data = bytes(rng.randrange(256) for _ in range(16))
            starts.append(client.cycle)
            result = run_v12.perform(
                client, worker, txn_id,
                model.OP_UART_XFER if worker == "UART" else model.OP_SPI_XFER,
                model.PROTO_UART if worker == "UART" else model.PROTO_SPI,
                model.EP_UART if worker == "UART" else model.EP_SPI,
                16, 1_000_000, tx_data=tx_data, rx_data=rx_data,
            )
            transactions.append({
                **result,
                "tx_data": tx_data.hex(),
                "rx_data": rx_data.hex(),
                "write_completion_cycle": starts[-1],
            })
    time_info = sim_time(test_dir / "simulator.log")
    transcript_lines = (test_dir / "transcript.log").read_text().splitlines()
    commands = [line[2:] for line in transcript_lines if line.startswith("> ")]
    writes = [i for i, line in enumerate(commands) if line.startswith("fifo_write ")]
    if len(writes) != count or any(
        i == 0 or commands[i - 1] != "peek sfr_flevel" for i in writes
    ):
        raise AssertionError("flow-control pre-read check failed")
    item = {
        "firmware": firmware,
        "worker": worker,
        "transactions": count,
        "length": 16,
        "logical_payload_bytes": count * 16,
        "flow_control_prechecks": count,
        "data_loss": 0,
        **time_info,
        "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
        "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
        "transaction_records": transactions,
    }
    json_write(test_dir / "result.json", item)
    return item


def run_b3(run_root):
    outcomes = {}
    for worker in WORKERS:
        for firmware in FIRMWARES:
            baseline_dir = run_root / "B3" / firmware / worker / "baseline"
            baseline = run_empty_sim(
                baseline_dir, (worker,), {worker: firmware}
            )
            traffic = run_b3_batch(run_root, worker, firmware)
            delta_ps = traffic["time_ps"] - baseline["time_ps"]
            if delta_ps <= 0 or delta_ps % FCLK_PERIOD_PS:
                raise AssertionError(
                    f"non-integral simulation time delta: {delta_ps} ps"
                )
            cycles = delta_ps // FCLK_PERIOD_PS
            payload_bytes = traffic["logical_payload_bytes"]
            item = {
                "firmware": firmware,
                "worker": worker,
                "baseline_time_ps": baseline["time_ps"],
                "traffic_time_ps": traffic["time_ps"],
                "workload_time_delta_ps": delta_ps,
                "workload_fclk_cycles": cycles,
                "logical_payload_bytes": payload_bytes,
                "payload_bytes_per_second_at_70MHz": payload_bytes * FCLK_MHZ * 1_000_000 / cycles,
                "measurement_scope": (
                    "From first host flow-control level read through the final result drain; "
                    "includes APB reads/writes and worker execution, excludes common setup."
                ),
                "flow_control_prechecks": traffic["flow_control_prechecks"],
                "completed_transactions": traffic["transactions"],
                "data_loss": traffic["data_loss"],
                "baseline_log": (baseline_dir / "simulator.log").relative_to(ROOT).as_posix(),
                "traffic_log": traffic["simulator_log"],
                "transcript": traffic["transcript"],
            }
            json_write(run_root / "B3" / firmware / worker / "result.json", item)
            outcomes[f"{firmware}_{worker}"] = item
    return outcomes


def run_b5_overflow(run_root):
    test_dir = run_root / "B5" / "no_flow_control"
    config = make_config(test_dir, (), {}, ())
    outcomes = []
    with run_v12.SimSession(test_dir, config) as client:
        for bank in (0, 1):
            words = tuple(range(12))
            client.fifo_write(bank, words, enforce=False)
            level = client.fifo_level(bank)
            retained = client.fifo_read(bank, level)
            item = {
                "request_bank": bank,
                "attempted_words": len(words),
                "level_after_write": level,
                "retained_words": list(retained),
                "dropped_words": len(words) - len(retained),
                "hardware_capacity_observed": level,
            }
            if level != 9 or retained != tuple(range(9)):
                raise AssertionError(f"unexpected no-flow-control result: {item}")
            outcomes.append(item)
    result = {
        "firmware_dependency": "none; both request banks tested without a worker started",
        "interpretation": (
            "The unflow-controlled write is handled by the shared FIFO/APB hardware path, "
            "not by either policy worker."
        ),
        "banks": outcomes,
        "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
        "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
    }
    json_write(test_dir / "result.json", result)
    return result


def malformed_cases(worker):
    if worker == "UART":
        op, proto, endpoint = model.OP_UART_XFER, model.PROTO_UART, model.EP_UART
        other_proto = model.PROTO_SPI
    else:
        op, proto, endpoint = model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI
        other_proto = model.PROTO_UART
    common = {"op": op, "proto": proto, "endpoint": endpoint, "length": 8,
              "timeout": 1_000_000, "magic": None}
    cases = []
    for name, override in (
        ("bad_magic", {"magic": 0x44}),
        ("bad_opcode", {"op": 6}),
        ("bad_protocol", {"proto": other_proto}),
        ("bad_endpoint", {"endpoint": 3}),
        ("bad_length_zero", {"length": 0}),
        ("bad_length_17", {"length": 17}),
        ("bad_timeout", {"timeout": model.SPEC["limits"]["max_timeout_quanta"] + 1}),
    ):
        cases.append({"name": name, **(common | override)})
    return cases


def run_b6_case(run_root, worker, firmware, case, txn_id):
    test_dir = run_root / "B6" / firmware / worker / case["name"]
    pins = (PINS[worker]["tx"],) if worker == "UART" else (
        PINS[worker]["sck"], PINS[worker]["mosi"], PINS[worker]["cs"]
    )
    config = make_config(test_dir, (worker,), {worker: firmware}, pins)
    length = case["length"]
    rng = random.Random(0xB600 + txn_id + (0 if worker == "UART" else 100))
    tx_data = bytes(rng.randrange(256) for _ in range(length))
    rx_data = bytes(rng.randrange(256) for _ in range(length))
    with run_v12.SimSession(test_dir, config) as client:
        if worker == "UART":
            client.set_pin(PINS[worker]["rx"], True)
        client.advance(4096)
        initial_gpio = client.output
        initial_cycle = client.cycle
        counts = request_start_counts(client)
        w0, w1, w2 = run_v12._pack_header(
            worker, txn_id, case["op"], case["proto"], case["endpoint"],
            length, case["timeout"], magic=case["magic"],
        )
        client.submit(worker, w0, w1, w2, model.pack_payload(tx_data))
        if firmware == "plain" and length:
            plan = {"rx": rx_data} if worker == "UART" else {"miso": rx_data}
            client.service_transfers({worker: plan})
            result_count = ((length + 3) // 4) + 1
        else:
            if not client.wait_fifo_level(RESULT[worker], 1):
                raise driver.DriverError(
                    f"{firmware} {worker} {case['name']} did not complete"
                )
            if firmware == "plain":
                result_count = 1
            else:
                result_count = 1
        words = client.read_result(RESULT[worker], result_count)
        status_word = words[-1]
        observed_id = (status_word >> 16) & 0xFFFF
        status = (status_word >> 8) & 0xFF
        bytes_done = status_word & 0xFF
        if observed_id != txn_id:
            raise AssertionError(f"txn_id {txn_id} returned as {observed_id}")
        if firmware == "plain":
            if status != model.STATUS["OK"] or bytes_done != length:
                raise AssertionError(
                    f"plain result was not status OK/len: {status}/{bytes_done}"
                )
            if length:
                expected_words = model.pack_payload(rx_data)
                if tuple(words[:-1]) != expected_words:
                    raise AssertionError("plain result data does not match received bytes")
                run_v12._wire_check(
                    client, worker, tx_data, counts, initial_gpio, initial_cycle
                )
        else:
            expected_status = model.policy(worker, w0, w1, w2)
            if status != expected_status or status == model.STATUS["OK"]:
                raise AssertionError(
                    f"AEGIS reject status {status}, expected {expected_status}"
                )
        activity = has_pin_activity(client, worker, counts)
        expected_activity = bool(length and firmware == "plain")
        if activity != expected_activity:
            raise AssertionError(
                f"{firmware} {worker} {case['name']}: pin activity {activity}, "
                f"expected {expected_activity}"
            )
    result = {
        "firmware": firmware,
        "worker": worker,
        "case": case["name"],
        "length": length,
        "status": status,
        "bytes_done": bytes_done,
        "status_non_ok": status != model.STATUS["OK"],
        "pin_activity": activity,
        "result_words": [f"0x{word:08x}" for word in words],
        "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
        "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
    }
    json_write(test_dir / "result.json", result)
    return result


def run_b6_truncated(run_root, worker, firmware, missing_words):
    name = f"truncated_missing_{missing_words}"
    test_dir = run_root / "B6" / firmware / worker / name
    pins = (PINS[worker]["tx"],) if worker == "UART" else (
        PINS[worker]["sck"], PINS[worker]["mosi"], PINS[worker]["cs"]
    )
    config = make_config(test_dir, (worker,), {worker: firmware}, pins)
    w0, w1, w2 = pack_valid(worker, 1, 8)
    with run_v12.SimSession(test_dir, config) as client:
        if worker == "UART":
            client.set_pin(PINS[worker]["rx"], True)
        client.advance(4096)
        initial_counts = request_start_counts(client)
        provided = 2 - missing_words
        client.submit(worker, w0, w1, w2, tuple(range(provided)))
        run_cycles = client.advance(200_000)
        result_level = client.fifo_level(RESULT[worker])
        activity = has_pin_activity(client, worker, initial_counts)
        if result_level != 0 or activity:
            raise AssertionError(
                f"{firmware} {worker} truncated case progressed: "
                f"level={result_level} pin_activity={activity}"
            )
    result = {
        "firmware": firmware,
        "worker": worker,
        "case": name,
        "length": 8,
        "expected_payload_words": 2,
        "provided_payload_words": provided,
        "missing_payload_words": missing_words,
        "run_cycles": run_cycles,
        "status_available": False,
        "status_non_ok": None,
        "pin_activity": activity,
        "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
        "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
    }
    json_write(test_dir / "result.json", result)
    return result


def run_b6(run_root):
    outcomes = {}
    for worker in WORKERS:
        cases = malformed_cases(worker)
        for firmware in FIRMWARES:
            results = [
                run_b6_case(run_root, worker, firmware, case, index)
                for index, case in enumerate(cases, start=1)
            ]
            truncated = [
                run_b6_truncated(run_root, worker, firmware, missing)
                for missing in (1, 2)
            ]
            summary = {
                "worker": worker,
                "firmware": firmware,
                "reject_classes": len(results),
                "pin_activity_requests": sum(item["pin_activity"] for item in results),
                "status_non_ok_requests": sum(item["status_non_ok"] for item in results),
                "truncated_cases": len(truncated),
                "truncated_status_available": sum(
                    item["status_available"] for item in truncated
                ),
                "malformed_results": results,
                "truncated_results": truncated,
            }
            json_write(run_root / "B6" / firmware / worker / "summary.json", summary)
            outcomes[f"{firmware}_{worker}"] = summary
    return outcomes


def run_b7(run_root):
    outcomes = {}
    timeout_length = 2
    timeout_value = 100_000
    for firmware in FIRMWARES:
        test_dir = run_root / "B7" / firmware / "UART"
        config = make_config(
            test_dir, ("UART",), {"UART": firmware}, (DONE["UART"],)
        )
        if firmware == "aegis":
            starts = []
            with run_v12.SimSession(test_dir, config) as client:
                starts.append(client.cycle)
                timeout_result = run_v12.perform(
                    client, "UART", 1, model.OP_UART_XFER, model.PROTO_UART,
                    model.EP_UART, timeout_length, timeout_value,
                    tx_data=b"\x12\x34", mode="timeout",
                )
                starts.append(client.cycle)
                recovery = run_v12.perform(
                    client, "UART", 2, model.OP_UART_XFER, model.PROTO_UART,
                    model.EP_UART, 1, 1_000_000,
                    tx_data=b"\x56", rx_data=b"\xa5",
                )
            done_cycles = decode_monitor_rises(test_dir / "simulator.log", DONE["UART"])
            if len(done_cycles) != 2:
                raise RuntimeError(f"AEGIS timeout/recovery DONE count {len(done_cycles)}")
            if timeout_result["status"] != model.STATUS["ERR_RX_TIMEOUT"]:
                raise AssertionError("AEGIS timeout did not return ERR_RX_TIMEOUT")
            item = {
                "firmware": firmware,
                "timeout_status": timeout_result["status"],
                "timeout_cycles": done_cycles[0] - starts[0],
                "recovery_status": recovery["status"],
                "recovery_cycles": done_cycles[1] - starts[1],
                "recovery_completed": recovery["status"] == model.STATUS["OK"],
                "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
                "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
            }
        else:
            with run_v12.SimSession(test_dir, config) as client:
                client.set_pin(PINS["UART"]["rx"], True)
                w0, w1, w2 = pack_valid("UART", 1, timeout_length, timeout_value)
                start = client.cycle
                client.submit("UART", w0, w1, w2, model.pack_payload(b"\x12\x34"))
                elapsed1 = client.advance(200_000)
                first_level = client.fifo_level(RESULT["UART"])
                valid_header = pack_valid("UART", 2, 1, 1_000_000)
                client.submit(
                    "UART", *valid_header,
                    payload=model.pack_payload(b"\x56")
                )
                elapsed2 = client.advance(200_000)
                second_level = client.fifo_level(RESULT["UART"])
                done_high = (client.output >> DONE["UART"]) & 1
            item = {
                "firmware": firmware,
                "timeout_status": None,
                "cycle_limit_per_attempt": 200_000,
                "first_wait_cycles": elapsed1,
                "first_result_level": first_level,
                "valid_request_queued": True,
                "second_wait_cycles": elapsed2,
                "second_result_level": second_level,
                "done_high": done_high,
                "outcome": "hangs in RX start-bit wait; no timeout status or queued-request recovery",
                "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
                "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
            }
            if first_level or second_level or done_high:
                raise AssertionError("plain worker unexpectedly completed a timeout request")
            item["start_cycle"] = start
        json_write(test_dir / "result.json", item)
        outcomes[firmware] = item
    return outcomes


def run_b8_serial(run_root, firmware):
    test_dir = run_root / "B8" / firmware / "serial"
    firmware_by_worker = {worker: firmware for worker in WORKERS}
    config = make_config(
        test_dir, WORKERS, firmware_by_worker, monitor_pins(WORKERS)
    )
    rng = random.Random(0xB801 + (0 if firmware == "aegis" else 0x100))
    first_cycle = None
    last_cycle = None
    completed = []
    with run_v12.SimSession(test_dir, config) as client:
        first_cycle = client.cycle
        txn_id = 1
        for worker in WORKERS:
            for _ in range(50):
                tx_data = bytes(rng.randrange(256) for _ in range(8))
                rx_data = bytes(rng.randrange(256) for _ in range(8))
                result = run_v12.perform(
                    client, worker, txn_id,
                    model.OP_UART_XFER if worker == "UART" else model.OP_SPI_XFER,
                    model.PROTO_UART if worker == "UART" else model.PROTO_SPI,
                    model.EP_UART if worker == "UART" else model.EP_SPI,
                    8, 1_000_000, tx_data=tx_data, rx_data=rx_data,
                )
                completed.append({"worker": worker, **result})
                txn_id += 1
        last_cycle = client.cycle
    done_events = {
        worker: decode_monitor_rises(test_dir / "simulator.log", DONE[worker])
        for worker in WORKERS
    }
    validated_counts = {
        worker: sum(record["worker"] == worker for record in completed)
        for worker in WORKERS
    }
    if any(validated_counts[worker] != 50 for worker in WORKERS):
        raise RuntimeError(f"serial transaction counts: {validated_counts}")
    item = {
        "firmware": firmware,
        "scenario": "UART 50 then SPI 50; both cores loaded, one request active at a time",
        "transactions": {worker: 50 for worker in WORKERS},
        "first_request_cycle": first_cycle,
        "sim_run_cycle_interval": last_cycle - first_cycle,
        "done_event_counts": {worker: len(done_events[worker]) for worker in WORKERS},
        "monitor_last_done_cycles": {
            worker: done_events[worker][-1] if done_events[worker] else None
            for worker in WORKERS
        },
        "client_validated_transaction_counts": validated_counts,
        "transaction_records": completed,
        "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
        "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
    }
    json_write(test_dir / "result.json", item)
    return item


def run_b8_concurrent(run_root, firmware):
    test_dir = run_root / "B8" / firmware / "concurrent"
    firmware_by_worker = {worker: firmware for worker in WORKERS}
    config = make_config(
        test_dir, WORKERS, firmware_by_worker, monitor_pins(WORKERS)
    )
    rng = random.Random(0xB802 + (0 if firmware == "aegis" else 0x100))
    first_cycle = None
    last_cycle = None
    pairs = []
    with run_v12.SimSession(test_dir, config) as client:
        first_cycle = client.cycle
        for txn_id in range(1, 51):
            tx = {
                worker: bytes(rng.randrange(256) for _ in range(8))
                for worker in WORKERS
            }
            rx = {
                worker: bytes(rng.randrange(256) for _ in range(8))
                for worker in WORKERS
            }
            fields = {worker: pack_valid(worker, txn_id, 8) for worker in WORKERS}
            initial_gpio = client.output
            initial_cycle = client.cycle
            counts = request_start_counts(client)
            for worker in WORKERS:
                client.submit(
                    worker, *fields[worker], model.pack_payload(tx[worker])
                )
            client.service_transfers({
                "UART": {"rx": rx["UART"]},
                "SPI": {"miso": rx["SPI"]},
            })
            pair_result = {}
            for worker in WORKERS:
                words = client.read_result(
                    RESULT[worker], model.payload_words(fields[worker][0],
                                                       fields[worker][1]) + 1
                )
                expected = check_result_words(
                    worker, txn_id, 8, rx[worker], words
                )
                run_v12._wire_check(
                    client, worker, tx[worker], counts, initial_gpio, initial_cycle
                )
                pair_result[worker] = {
                    "txn_id": txn_id,
                    "status_word": f"0x{words[-1]:08x}",
                    "data_words": [f"0x{word:08x}" for word in words[:-1]],
                    "status": expected.status,
                    "bytes_done": expected.bytes_done,
                }
            pairs.append(pair_result)
        last_cycle = client.cycle
    done_events = {
        worker: decode_monitor_rises(test_dir / "simulator.log", DONE[worker])
        for worker in WORKERS
    }
    if len(pairs) != 50:
        raise RuntimeError(f"concurrent pair count: {len(pairs)}")
    item = {
        "firmware": firmware,
        "scenario": "50 UART/SPI request pairs queued before servicing on cores 0+1",
        "transactions": {worker: 50 for worker in WORKERS},
        "first_request_cycle": first_cycle,
        "sim_run_cycle_interval": last_cycle - first_cycle,
        "done_event_counts": {worker: len(done_events[worker]) for worker in WORKERS},
        "monitor_last_done_cycles": {
            worker: done_events[worker][-1] if done_events[worker] else None
            for worker in WORKERS
        },
        "client_validated_transaction_counts": {
            worker: len(pairs) for worker in WORKERS
        },
        "pairs": pairs,
        "simulator_log": (test_dir / "simulator.log").relative_to(ROOT).as_posix(),
        "transcript": (test_dir / "transcript.log").relative_to(ROOT).as_posix(),
    }
    json_write(test_dir / "result.json", item)
    return item


def run_b8(run_root):
    outcomes = {}
    for firmware in FIRMWARES:
        baseline_dir = run_root / "B8" / firmware / "baseline"
        baseline = run_empty_sim(
            baseline_dir, WORKERS, {worker: firmware for worker in WORKERS}
        )
        serial = run_b8_serial(run_root, firmware)
        concurrent = run_b8_concurrent(run_root, firmware)
        serial_time = sim_time(Path(ROOT / serial["simulator_log"]))
        concurrent_time = sim_time(Path(ROOT / concurrent["simulator_log"]))
        serial_ps = serial_time["time_ps"] - baseline["time_ps"]
        concurrent_ps = concurrent_time["time_ps"] - baseline["time_ps"]
        if min(serial_ps, concurrent_ps) <= 0 or \
                serial_ps % FCLK_PERIOD_PS or concurrent_ps % FCLK_PERIOD_PS:
            raise AssertionError("B8 time_ps delta is not a positive whole fclk cycle count")
        serial["total_sim_cycles_including_host_apb"] = serial_ps // FCLK_PERIOD_PS
        concurrent["total_sim_cycles_including_host_apb"] = concurrent_ps // FCLK_PERIOD_PS
        item = {
            "firmware": firmware,
            "baseline_time_ps": baseline["time_ps"],
            "serial": serial,
            "concurrent": concurrent,
            "concurrent_minus_serial_cycles": (
                concurrent["total_sim_cycles_including_host_apb"] -
                serial["total_sim_cycles_including_host_apb"]
            ),
            "measurement_scope": (
                "Physical fclk cycles from simulator time_ps, baseline-subtracted; includes "
                "host APB traffic, worker execution, and result draining."
            ),
        }
        json_write(run_root / "B8" / firmware / "summary.json", item)
        outcomes[firmware] = item
    return outcomes


def binary_sizes():
    paths = {
        "aegis12_uart": ROOT / "sw/aegis12_uart/aegis12_uart.bin",
        "plain12_uart": ROOT / "sw/plain12_uart/plain12_uart.bin",
        "v1_1_uart": ROOT / "sw/aegis_uart/aegis_uart.bin",
        "aegis12_spi": ROOT / "sw/aegis12_spi/aegis12_spi.bin",
        "plain12_spi": ROOT / "sw/plain12_spi/plain12_spi.bin",
        "v1_1_spi": ROOT / "sw/aegis_spi/aegis_spi.bin",
    }
    result = {}
    for name, path in paths.items():
        if not path.is_file():
            raise FileNotFoundError(path)
        result[name] = {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "path": path.relative_to(ROOT).as_posix(),
        }
    return result


def format_number(value):
    if isinstance(value, float):
        return f"{value:,.2f}"
    return f"{value:,}"


def report_text(results):
    groups = results["groups"]
    lines = [
        "# P5 Benchmark — AEGIS-BIO v1.2 vs plain baseline",
        "",
        f"- Run ID: `{results['run_id']}`",
        f"- Source HEAD before benchmark changes: `{results['repository_head']}`",
        f"- Simulator: `{results['simulator_image']}`",
        f"- Simulator image ID: `{results['simulator_image_id']}`",
        f"- Clock: {FCLK_MHZ} MHz fclk; core 0/1 at 7 MHz",
        f"- Evidence: `evidence/p5/bench/run-{results['run_id']}/`",
        "- The v1.1 firmware and frozen paths were not modified.",
        f"- Host: `{results['host_platform']}`; Python `{results['python_version']}`.",
        f"- Generated assembly call scan: `{results['builds']['assembly_call_scan']}`.",
        "",
        "## Measurement method",
        "",
        "- All sessions use the same patched simulator image and the existing "
        "`host/v12/driver.py` lock-step client.",
        "- B1 counts single-cycle driven runs after the host request write "
        "returns. B2 records the first 256-cycle driven-run sample that observes "
        "DONE high after status is pushed; each value is an observed upper bound "
        "that can exceed the exact edge by 0–255 cycles.",
        "- B3 and B8 use the simulator's `time_ps` field, subtract an otherwise "
        "identical no-traffic session, then convert the measured time delta to "
        f"whole fclk cycles at {FCLK_PERIOD_PS} ps/cycle. These totals include "
        "host APB reads/writes and result draining.",
        "- B3 counts one logical payload byte per requested byte; UART wire traffic "
        "also includes the received bytes, while SPI is full duplex.",
        "- No improvement percentages are reported; cycle differences are computed "
        "directly from measured pairs.",
        "",
    ]
    if "B1" in groups:
        lines += [
            "## B1 — header write completion to first wire edge",
            "",
            "| Worker | Length | AEGIS cycles | Plain cycles | AEGIS − plain |",
            "|---|---:|---:|---:|---:|",
        ]
        for key, item in groups["B1"]["pairs"].items():
            worker, length = key.split("_len")
            lines.append(
                f"| {worker} | {length} | {format_number(item['aegis_cycles'])} | "
                f"{format_number(item['plain_cycles'])} | "
                f"{format_number(item['aegis_minus_plain_cycles'])} |"
            )
        lines += [
            "",
            "Header-pop-to-first-edge was not measured: DONE is already low while "
            "idle and remains low when the header is popped.",
            "",
        ]
    if "B2" in groups:
        lines += [
            "## B2 — length-16 write-to-status latency (20 transactions per pair; 256-cycle sampling)",
            "",
            "| Worker | Firmware | n | Mean observed cycles | Min observed | Max observed |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for worker in WORKERS:
            for firmware in FIRMWARES:
                item = groups["B2"][f"{firmware}_{worker}"]
                lines.append(
                    f"| {worker} | {firmware} | {item['n']} | "
                    f"{format_number(item['mean_cycles'])} | "
                    f"{format_number(item['min_cycles'])} | "
                    f"{format_number(item['max_cycles'])} |"
                )
        lines += ["", "Per-transaction cycles and payloads are in the B2 `result.json` files.", ""]
    if "B3" in groups:
        lines += [
            "## B3 — 50 length-16 transactions with flow control",
            "",
            "| Worker | Firmware | Payload bytes | Workload fclk cycles | Throughput bytes/s |",
            "|---|---|---:|---:|---:|",
        ]
        for worker in WORKERS:
            for firmware in FIRMWARES:
                item = groups["B3"][f"{firmware}_{worker}"]
                lines.append(
                    f"| {worker} | {firmware} | "
                    f"{format_number(item['logical_payload_bytes'])} | "
                    f"{format_number(item['workload_fclk_cycles'])} | "
                    f"{format_number(item['payload_bytes_per_second_at_70MHz'])} |"
                )
        lines += [
            "",
            "Each request write had a preceding `sfr_flevel` read and passed the "
            "`level + words <= 8` check. Every transaction was decoded and checked "
            "against the independent v1.2 model before the result was drained.",
            "",
        ]
    if "B4" in groups or "binary_sizes" in results:
        lines += [
            "## B4 — binary sizes",
            "",
            "| Worker | AEGIS v1.2 | Plain v1.2 | v1.1 |",
            "|---|---:|---:|---:|",
        ]
        sizes = results["binary_sizes"]
        for worker in WORKERS:
            suffix = worker.lower()
            lines.append(
                f"| {worker} | {format_number(sizes[f'aegis12_{suffix}']['bytes'])} B | "
                f"{format_number(sizes[f'plain12_{suffix}']['bytes'])} B | "
                f"{format_number(sizes[f'v1_1_{suffix}']['bytes'])} B |"
            )
        lines.append("")
    if "B5" in groups:
        lines += [
            "## B5 — FIFO data loss",
            "",
            "| Condition | Bank | Attempted | Retained | Dropped |",
            "|---|---:|---:|---:|---:|",
        ]
        for bank in groups["B5"]["banks"]:
            lines.append(
                f"| No-flow-control negative control | {bank['request_bank']} | "
                f"{bank['attempted_words']} | {len(bank['retained_words'])} | "
                f"{bank['dropped_words']} |"
            )
        lines += [
            "",
            "The flow-controlled B3 runs completed all 50 transactions for each "
            "worker/firmware pair with zero data loss. The negative control used "
            "the shared FIFO path with no worker started: both request banks "
            "retained the first nine of twelve words and dropped three. This is "
            "a hardware/FIFO property, not a policy-worker difference.",
            "",
        ]
    if "B6" in groups:
        lines += [
            "## B6 — malformed requests and truncated payloads",
            "",
            "| Worker | Firmware | Reject classes | Pin activity | Status != OK | Truncated | Truncated status |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
        for worker in WORKERS:
            for firmware in FIRMWARES:
                item = groups["B6"][f"{firmware}_{worker}"]
                lines.append(
                    f"| {worker} | {firmware} | {item['reject_classes']} | "
                    f"{item['pin_activity_requests']} | "
                    f"{item['status_non_ok_requests']} | "
                    f"{item['truncated_cases']} | "
                    f"{item['truncated_status_available']} |"
                )
        lines += [
            "",
            "Per-reject-class observations:",
            "",
            "| Worker | Firmware | Case | Status | Bytes done | Pin activity |",
            "|---|---|---|---:|---:|---|",
        ]
        for worker in WORKERS:
            for firmware in FIRMWARES:
                item = groups["B6"][f"{firmware}_{worker}"]
                for case in item["malformed_results"]:
                    lines.append(
                        f"| {worker} | {firmware} | {case['case']} | "
                        f"{case['status']} | {case['bytes_done']} | "
                        f"{case['pin_activity']} |"
                    )
        lines += [
            "",
            "The seven reject classes are bad magic, bad opcode, bad protocol, bad "
            "endpoint, length zero, length 17, and bad timeout. Truncated cases "
            "supply zero or one of the two required payload words; both workers "
            "remain blocked before pin activity/status within the 200,000-cycle "
            "observation window. Per-class results are preserved in each B6 "
            "`summary.json`.",
            "",
        ]
    if "B7" in groups:
        lines += [
            "## B7 — timeout and recovery",
            "",
            "| Firmware | Timeout result | Timeout cycles/limit | Valid recovery |",
            "|---|---|---:|---|",
        ]
        for firmware in FIRMWARES:
            item = groups["B7"][firmware]
            if firmware == "aegis":
                lines.append(
                    f"| {firmware} | status {item['timeout_status']} | "
                    f"{format_number(item['timeout_cycles'])} | "
                    f"status {item['recovery_status']} "
                    f"({format_number(item['recovery_cycles'])} cycles) |"
                )
            else:
                lines.append(
                    f"| {firmware} | no status | "
                    f"{format_number(item['cycle_limit_per_attempt'])} per wait | "
                    "not recovered; valid request remains queued |"
                )
        lines += [
            "",
            "The plain worker has no RX timeout and remains in its RX start-bit "
            "wait; it does not process the queued valid request during either "
            "cycle-limit window.",
            "",
        ]
    if "B8" in groups:
        lines += [
            "## B8 — 50 UART + 50 SPI length-8 transactions",
            "",
            "| Firmware | Serialized total sim cycles | Concurrent total sim cycles | Concurrent − serialized | Monitor DONE rises (serial U/S; concurrent U/S) |",
            "|---|---:|---:|---:|---:|",
        ]
        for firmware in FIRMWARES:
            item = groups["B8"][firmware]
            serial_counts = item["serial"]["done_event_counts"]
            concurrent_counts = item["concurrent"]["done_event_counts"]
            lines.append(
                f"| {firmware} | "
                f"{format_number(item['serial']['total_sim_cycles_including_host_apb'])} | "
                f"{format_number(item['concurrent']['total_sim_cycles_including_host_apb'])} | "
                f"{format_number(item['concurrent_minus_serial_cycles'])} | "
                f"{serial_counts['UART']}/{serial_counts['SPI']}; "
                f"{concurrent_counts['UART']}/{concurrent_counts['SPI']} |"
            )
        lines += [
            "",
            "Serialized mode loaded/enabled both cores but issued all UART requests "
            "before SPI requests, one at a time. Concurrent mode queued one request "
            "per worker and serviced them together on cores 0+1. Totals include "
            "host APB traffic and result draining. Each result/status pair was "
            "validated; serial sessions also validated each DONE transition through "
            "the host driver. Simulator-monitor DONE counts are shown separately "
            "and are not used as transaction counts or for total-cycle timing; any "
            "count mismatch is an unresolved instrumentation discrepancy.",
            "",
        ]
    lines += [
        "## Reproduction and evidence",
        "",
        "Run `python3 host/v12/bench.py` from the repository root. The script builds "
        "only the two new plain-worker binaries, reuses the local "
        "`bio-sim:aegis-p5` image, runs B1–B8, writes per-session configurations, "
        "logs and machine-readable results, then verifies its SHA-256 manifest with "
        "`sha256sum -c evidence/p5/bench/MANIFEST.sha256`.",
        "",
        "## Scope and limitations",
        "",
        "- The plain workers intentionally omit policy validation, timeout handling, "
        "and cancel handling. They are simulation baselines, not production firmware.",
        "- The plain-worker storage is sized for the specified malformed length-17 "
        "case; lengths above 17 are outside this benchmark's defined test envelope.",
        "- The start-to-first-edge B1 metric is measured; header-pop-to-edge is not.",
        "- Sentinel S1–S5 uses GPIO 13–15 for the alarm code and GPIO 28 for "
        "ALARM; results are recorded in `evidence/p5/v12/sentinel/`.",
        "",
    ]
    return "\n".join(lines)


def write_report(results):
    path = ROOT / "docs" / "P5_BENCHMARK.md"
    path.write_text(report_text(results), encoding="utf-8")
    return path


def write_manifest():
    manifest = OUT / "MANIFEST.sha256"
    preserved = [
        ROOT / "host/v12/bench.py",
        ROOT / "host/v12/driver.py",
        ROOT / "host/v12/model.py",
        ROOT / "host/v12/run_v12.py",
        ROOT / "sw/plain12_uart/main.c",
        ROOT / "sw/plain12_uart/aegis_regs.h",
        ROOT / "sw/plain12_spi/main.c",
        ROOT / "sw/plain12_spi/aegis_regs.h",
        ROOT / "sw/aegis12_uart/main.c",
        ROOT / "sw/aegis12_uart/aegis_regs.h",
        ROOT / "sw/aegis12_spi/main.c",
        ROOT / "sw/aegis12_spi/aegis_regs.h",
        ROOT / "spec/transaction_spec_v1_2.json",
        ROOT / "docs/V1_2_DESIGN.md",
        ROOT / "docs/P5_BENCHMARK.md",
    ]
    paths = sorted(
        path for path in (*OUT.rglob("*"), *preserved)
        if path.is_file() and path != manifest
    )
    with manifest.open("w", encoding="utf-8") as stream:
        for path in paths:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            stream.write(f"{digest}  {path.relative_to(ROOT).as_posix()}\n")
    return manifest


def summarize_large_logs():
    summaries = []
    for path in OUT.rglob("*.log"):
        size = path.stat().st_size
        if size <= LOG_LIMIT:
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        summary = path.with_suffix(path.suffix + ".summary.txt")
        body = [
            f"Original log: {path.relative_to(ROOT).as_posix()}",
            f"Original bytes: {size}",
            f"Original SHA-256: {digest}",
            "First 40 lines:",
            *lines[:40],
            "Last 40 lines:",
            *lines[-40:],
        ]
        summary.write_text("\n".join(body) + "\n", encoding="utf-8")
        path.write_text(
            f"Original simulator log exceeded {LOG_LIMIT} bytes; summarized at "
            f"{summary.relative_to(ROOT).as_posix()}.\nSHA-256: {digest}\n",
            encoding="utf-8",
        )
        summaries.append({
            "path": path.relative_to(ROOT).as_posix(),
            "bytes": size,
            "sha256": digest,
            "summary": summary.relative_to(ROOT).as_posix(),
        })
    return summaries


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--only",
        action="append",
        choices=("B1", "B2", "B3", "B5", "B6", "B7", "B8"),
        help="run selected measurement groups (repeatable); default runs all",
    )
    args = parser.parse_args()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_root = OUT / f"run-{run_id}"
    run_root.mkdir(parents=True, exist_ok=False)
    results = {
        "run_id": run_id,
        "repository_head": (subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip() if (ROOT / ".git").exists() else "no-git-checkout"),
        "simulator_image": "bio-sim:aegis-p5 (reused; not rebuilt)",
        "simulator_image_id": subprocess.check_output(
            [
                "docker", "image", "inspect", "--format={{.Id}}",
                "bio-sim:aegis-p5",
            ],
            cwd=ROOT, text=True,
        ).strip(),
        "host_platform": platform.platform(),
        "python_version": platform.python_version(),
        "fclk_mhz": FCLK_MHZ,
        "fclk_period_ps": FCLK_PERIOD_PS,
        "cycle_accounting": (
            "B1 counts single-cycle driven runs after request-write completion. "
            "B2 records the first 256-cycle run sample observing DONE high, an "
            "observed upper bound within 0-255 cycles of the exact edge. "
            "B3/B8 total workload intervals use baseline-subtracted time_ps, "
            "including APB host accesses; 70 MHz throughput uses measured cycles."
        ),
        "groups": {},
    }
    results["builds"] = build_plain(run_root)
    selected = set(args.only or ("B1", "B2", "B3", "B5", "B6", "B7", "B8"))
    runners = {
        "B1": lambda: run_b1(run_root),
        "B2": lambda: run_b2(run_root),
        "B3": lambda: run_b3(run_root),
        "B5": lambda: run_b5_overflow(run_root),
        "B6": lambda: run_b6(run_root),
        "B7": lambda: run_b7(run_root),
        "B8": lambda: run_b8(run_root),
    }
    for name in ("B1", "B2", "B3", "B5", "B6", "B7", "B8"):
        if name not in selected:
            continue
        print(f"[bench] {name} starting", flush=True)
        results["groups"][name] = runners[name]()
        print(f"[bench] {name} complete", flush=True)
    results["binary_sizes"] = binary_sizes()
    results["oversized_logs"] = summarize_large_logs()
    summary_path = run_root / "SUMMARY.json"
    json_write(summary_path, results)
    report_path = write_report(results)
    manifest = write_manifest()
    manifest_check = subprocess.run(
        ["sha256sum", "-c", manifest.relative_to(ROOT).as_posix()],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    print(f"[bench] summary={summary_path.relative_to(ROOT)}", flush=True)
    print(f"[bench] report={report_path.relative_to(ROOT)}", flush=True)
    print(f"[bench] manifest={manifest.relative_to(ROOT)}", flush=True)
    print(f"[bench] manifest entries verified={len(manifest_check.stdout.splitlines())}",
          flush=True)


if __name__ == "__main__":
    main()
