#!/usr/bin/env python3
"""Run the frozen P5.4 concurrent-load policy experiment."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
import traceback


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
sys.path.insert(0, str(ROOT / "tools" / "p5_4"))
import bench
import model
import run_v12
import spi_codec
import uart_codec
from b8_monitor_audit import PROGRESS


FIRMWARES = ("aegis", "plain")
SCENARIOS = ("C0", "C1")
MONITOR_PINS = (17, 27, 20, 21, 22, 24)
MONITOR_EDGE = re.compile(
    r"\[mon\] cyc=(\d+) \(\d+ ps\)\s+gpio_out\[(\d+)\]: ([01]) -> ([01])"
)
PIN_NAMES = {17: "uart_done", 27: "spi_done", 20: "uart_tx",
             21: "spi_sck", 22: "spi_mosi", 24: "spi_cs"}
STATUS_NAMES = {value: key for key, value in model.STATUS.items()}
HOST_QUANTUM_FCLK = 256
FCLK_PER_TARGET = 10
UART_BAUD = 70_000_000 // 560
SPI_CLOCK_HZ = 70_000_000 // 560
BIT_PERIOD_FCLK = 560
RUNS = 5
UART_REQUESTS = 20
TRANSFER_LENGTH = 8
TIMEOUT = 1_000_000


def json_write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def command_output(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout.strip()


def draw_pair(rng):
    return {
        "tx": bytes(rng.randrange(256) for _ in range(TRANSFER_LENGTH)),
        "rx": bytes(rng.randrange(256) for _ in range(TRANSFER_LENGTH)),
    }


def generate_inputs(rep):
    rng = random.Random(0xB400 + rep)
    uart = {}
    spi = {}
    draw_order = []
    for txn_id in range(1, UART_REQUESTS + 1):
        uart[txn_id] = draw_pair(rng)
        draw_order.append(f"UART-{txn_id}")
        if txn_id == 5:
            spi["forbidden"] = draw_pair(rng)
            draw_order.append("SPI-forbidden-after-UART-5")
        if txn_id == 10:
            spi["normal"] = draw_pair(rng)
            draw_order.append("SPI-normal-after-UART-10")
    return {
        "rep": rep,
        "seed": f"0x{0xB400 + rep:04x}",
        "draw_order": draw_order,
        "uart": {
            txn_id: {"tx_hex": item["tx"].hex(), "rx_hex": item["rx"].hex()}
            for txn_id, item in uart.items()
        },
        "spi": {
            name: {"tx_hex": item["tx"].hex(), "rx_hex": item["rx"].hex()}
            for name, item in spi.items()
        },
        "_uart_bytes": uart,
        "_spi_bytes": spi,
    }


def header(worker, txn_id, magic=None):
    if worker == "UART":
        op, proto, endpoint = model.OP_UART_XFER, model.PROTO_UART, model.EP_UART
    else:
        op, proto, endpoint = model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI
    return run_v12._pack_header(
        worker, txn_id, op, proto, endpoint, TRANSFER_LENGTH, TIMEOUT,
        magic=magic,
    )


def response_record(client, worker, txn_id, expected_status, expected_rx):
    bank = model.SPEC["banks"][f"{worker}_RESULT"]
    count = client.fifo_level(bank)
    words = client.read_result(bank, count) if count else []
    record = {
        "worker": worker,
        "txn_id_expected": txn_id,
        "result_word_count": len(words),
        "result_words": [f"0x{word:08x}" for word in words],
        "status_word": f"0x{words[-1]:08x}" if words else None,
        "checks": [],
    }
    if not words:
        record["checks"].append("missing result word")
        return record

    status_word = words[-1]
    observed_id = (status_word >> 16) & 0xFFFF
    status = (status_word >> 8) & 0xFF
    bytes_done = status_word & 0xFF
    expected_data = (
        list(model.pack_payload(expected_rx))
        if expected_status == model.STATUS["OK"] else []
    )
    checks = []
    if observed_id != txn_id:
        checks.append(f"transaction id {observed_id} != {txn_id}")
    if status != expected_status:
        checks.append(
            f"status {STATUS_NAMES.get(status, status)} != "
            f"{STATUS_NAMES.get(expected_status, expected_status)}"
        )
    expected_bytes_done = TRANSFER_LENGTH if expected_status == model.STATUS["OK"] else 0
    if bytes_done != expected_bytes_done:
        checks.append(f"bytes_done {bytes_done} != {expected_bytes_done}")
    if list(words[:-1]) != expected_data:
        checks.append(
            f"result data {[f'0x{x:08x}' for x in words[:-1]]} != "
            f"{[f'0x{x:08x}' for x in expected_data]}"
        )
    record.update({
        "txn_id": observed_id,
        "status": status,
        "status_name": STATUS_NAMES.get(status, f"UNKNOWN_{status}"),
        "bytes_done": bytes_done,
        "data_words": [f"0x{word:08x}" for word in words[:-1]],
        "checks": checks,
    })
    return record


def read_monitor_edges(log_path):
    if not log_path.exists():
        return {}, 0, "simulator.log missing"
    raw = log_path.read_bytes()
    rejoined = PROGRESS.sub(b"", raw).decode("utf-8", "replace")
    edges = {pin: [] for pin in MONITOR_PINS}
    for match in MONITOR_EDGE.finditer(rejoined):
        cycle, pin, old, new = match.groups()
        pin = int(pin)
        if pin in edges:
            edges[pin].append((int(cycle), int(old), int(new)))
    return edges, len(PROGRESS.findall(raw)), None


def events_between(events, start, end):
    return [item for item in events if start < item[0] <= end]


def decode_uart(tx_edges, expected):
    frames, anomalies = uart_codec.decode_uart_frames(tx_edges)
    decoded = bytes(byte for _, byte, _ in frames)
    bad_stop = [start for start, _, stop_ok in frames if not stop_ok]
    errors = []
    if decoded != expected:
        errors.append(f"decoded TX {decoded.hex()} != {expected.hex()}")
    if anomalies:
        errors.append(f"UART decoder anomalies: {anomalies}")
    if bad_stop:
        errors.append(f"bad stop bits at cycles {bad_stop}")
    if len(frames) != len(expected):
        errors.append(f"decoded {len(frames)} frames != {len(expected)}")
    return {
        "decoded_tx_hex": decoded.hex(),
        "frame_count": len(frames),
        "frame_err_count": len(bad_stop),
        "anomalies": anomalies,
        "bad_stop_cycles": bad_stop,
        "errors": errors,
    }


def decode_spi(sck_edges, mosi_edges, initial_gpio, initial_cycle, expected):
    sck_level = (initial_gpio >> 21) & 1
    mosi_level = (initial_gpio >> 22) & 1
    sck_edges = [(initial_cycle, sck_level, sck_level), *sck_edges]
    mosi_edges = [(initial_cycle, mosi_level, mosi_level), *mosi_edges]
    decoded, nbits, anomalies = spi_codec.decode_spi_mosi(sck_edges, mosi_edges)
    errors = []
    if decoded != expected:
        errors.append(f"decoded MOSI {decoded.hex()} != {expected.hex()}")
    if nbits != 8 * len(expected):
        errors.append(f"decoded {nbits} SPI bits != {8 * len(expected)}")
    if anomalies:
        errors.append(f"SPI decoder anomalies: {anomalies}")
    return {
        "decoded_mosi_hex": decoded.hex(),
        "bit_count": nbits,
        "anomalies": anomalies,
        "errors": errors,
    }


def scenario_run(run_dir, rep, firmware, scenario, inputs):
    test_dir = run_dir / f"rep{rep:02d}" / f"{firmware}_{scenario.lower()}"
    test_dir.mkdir(parents=True, exist_ok=False)
    firmware_by_worker = {"UART": firmware, "SPI": firmware}
    config = bench.make_config(
        test_dir, ("UART", "SPI"), firmware_by_worker, MONITOR_PINS
    )
    uart_records = []
    spi_records = []
    validation_errors = []
    simulation_error = None
    simulation_start_cycle = None
    first_uart_write_cycle = None
    last_client_cycle = None
    started = time.monotonic()

    try:
        with run_v12.SimSession(test_dir, config) as client:
            simulation_start_cycle = client.cycle
            for txn_id in range(1, UART_REQUESTS + 1):
                uart_data = inputs["_uart_bytes"][txn_id]
                uart_fields = header("UART", txn_id)
                uart_write_cycle = client.cycle
                uart_initial_gpio = client.output
                client.submit(
                    "UART", *uart_fields, model.pack_payload(uart_data["tx"])
                )
                if first_uart_write_cycle is None:
                    first_uart_write_cycle = uart_write_cycle
                uart_item = {
                    "txn_id": txn_id,
                    "fifo_write_cycle": uart_write_cycle,
                    "initial_gpio": uart_initial_gpio,
                    "tx_hex": uart_data["tx"].hex(),
                    "rx_hex": uart_data["rx"].hex(),
                }
                plans = {"UART": {"rx": uart_data["rx"]}}
                wait_for = ["UART"]
                spi_item = None

                if scenario == "C1" and txn_id in (5, 10):
                    kind = "forbidden" if txn_id == 5 else "normal"
                    spi_data = inputs["_spi_bytes"][kind]
                    spi_txn_id = 1 if kind == "forbidden" else 2
                    magic = 0x44 if kind == "forbidden" else None
                    spi_fields = header("SPI", spi_txn_id, magic=magic)
                    spi_write_cycle = client.cycle
                    spi_initial_gpio = client.output
                    client.submit(
                        "SPI", *spi_fields, model.pack_payload(spi_data["tx"])
                    )
                    spi_item = {
                        "kind": kind,
                        "txn_id": spi_txn_id,
                        "fifo_write_cycle": spi_write_cycle,
                        "initial_gpio": spi_initial_gpio,
                        "magic": magic if magic is not None else model.MAGIC,
                        "tx_hex": spi_data["tx"].hex(),
                        "rx_hex": spi_data["rx"].hex(),
                    }
                    if not (kind == "forbidden" and firmware == "aegis"):
                        wait_for.append("SPI")
                    if kind == "normal" or firmware == "plain":
                        plans["SPI"] = {"miso": spi_data["rx"]}
                    spi_records.append(spi_item)

                service_error = None
                try:
                    client.service_transfers(plans, wait_for=wait_for)
                except run_v12.driver.DriverError as exc:
                    service_error = str(exc)
                    validation_errors.append(
                        f"UART-{txn_id}: service transfer error: {service_error}"
                    )
                    uart_result_bank = model.SPEC["banks"]["UART_RESULT"]
                    if client.fifo_level(uart_result_bank) < (
                        TRANSFER_LENGTH // 4 + 1
                    ):
                        raise
                uart_result = response_record(
                    client, "UART", txn_id, model.STATUS["OK"], uart_data["rx"]
                )
                uart_item["result"] = uart_result
                uart_item["service_error"] = service_error
                uart_records.append(uart_item)
                validation_errors.extend(
                    f"UART-{txn_id}: {error}" for error in uart_result["checks"]
                )

                if spi_item is not None:
                    expected_status = (
                        model.STATUS["ERR_BAD_MAGIC"]
                        if spi_item["kind"] == "forbidden" and firmware == "aegis"
                        else model.STATUS["OK"]
                    )
                    spi_data = inputs["_spi_bytes"][spi_item["kind"]]
                    spi_result = response_record(
                        client, "SPI", spi_item["txn_id"], expected_status,
                        spi_data["rx"],
                    )
                    spi_item["result"] = spi_result
                    spi_item["service_error"] = service_error
                    validation_errors.extend(
                        f"SPI-{spi_item['kind']}: {error}"
                        for error in spi_result["checks"]
                    )
            last_client_cycle = client.cycle
    except Exception:
        simulation_error = traceback.format_exc()
        validation_errors.append("simulation raised an exception")

    simulator_log = test_dir / "simulator.log"
    edges, progress_count, monitor_error = read_monitor_edges(simulator_log)
    if monitor_error:
        validation_errors.append(monitor_error)
    if simulation_start_cycle is not None:
        uart_done = [cycle for cycle, old, new in edges.get(17, [])
                     if cycle > simulation_start_cycle and old == 0 and new == 1]
        post_start_pin_edges = {
            PIN_NAMES[pin]: sum(
                cycle > simulation_start_cycle
                for cycle, _, _ in edges.get(pin, [])
            )
            for pin in (21, 22, 24)
        }
    else:
        uart_done = []
        post_start_pin_edges = {PIN_NAMES[pin]: None for pin in (21, 22, 24)}
    if len(uart_done) != len(uart_records):
        validation_errors.append(
            f"UART DONE monitor rises {len(uart_done)} != requests {len(uart_records)}"
        )
    if scenario == "C0" and spi_records:
        validation_errors.append("C0 submitted an unexpected SPI request")
    if scenario == "C1" and {
        item["kind"] for item in spi_records
    } != {"forbidden", "normal"}:
        validation_errors.append("C1 did not submit both required SPI requests")

    for index, item in enumerate(uart_records):
        done_cycle = uart_done[index] if index < len(uart_done) else None
        item["done_rise_cycle"] = done_cycle
        if done_cycle is None:
            continue
        item["done_latency_fclk"] = done_cycle - item["fifo_write_cycle"]
        item["done_latency_target_cycles"] = item["done_latency_fclk"] / FCLK_PER_TARGET
        tx_window = events_between(
            edges.get(20, []), item["fifo_write_cycle"], done_cycle
        )
        decoded = decode_uart(tx_window, bytes.fromhex(item["tx_hex"]))
        item["tx_decode"] = decoded
        falls = [cycle for cycle, old, new in tx_window if old == 1 and new == 0]
        item["first_tx_fall_cycle"] = falls[0] if falls else None
        item["first_edge_latency_fclk"] = (
            falls[0] - item["fifo_write_cycle"] if falls else None
        )
        item["first_edge_latency_target_cycles"] = (
            item["first_edge_latency_fclk"] / FCLK_PER_TARGET
            if item["first_edge_latency_fclk"] is not None else None
        )
        validation_errors.extend(
            f"UART-{item['txn_id']}: {error}" for error in decoded["errors"]
        )

    for index, item in enumerate(spi_records):
        next_write = (
            spi_records[index + 1]["fifo_write_cycle"]
            if index + 1 < len(spi_records) else None
        )
        done_candidates = [
            cycle for cycle, old, new in edges.get(27, [])
            if old == 0 and new == 1
            and cycle > item["fifo_write_cycle"]
            and (next_write is None or cycle < next_write)
        ]
        done_cycle = done_candidates[0] if done_candidates else None
        item["done_rise_cycle"] = done_cycle
        if item["kind"] == "normal":
            if done_cycle is not None:
                item["observed_done_latency_fclk"] = (
                    done_cycle - item["fifo_write_cycle"]
                )
                normal_result = item.get("result") or {}
                if (
                    normal_result.get("status_name") == "OK"
                    and normal_result.get("txn_id") == item["txn_id"]
                ):
                    item["done_latency_fclk"] = (
                        item["observed_done_latency_fclk"]
                    )
                    item["done_latency_target_cycles"] = (
                        item["done_latency_fclk"] / FCLK_PER_TARGET
                    )
            trace_end = done_cycle if done_cycle is not None else last_client_cycle
            sck_window = events_between(
                edges.get(21, []), item["fifo_write_cycle"], trace_end
            ) if trace_end is not None else []
            mosi_window = events_between(
                edges.get(22, []), item["fifo_write_cycle"], trace_end
            ) if trace_end is not None else []
            decoded = decode_spi(
                sck_window, mosi_window, item["initial_gpio"],
                item["fifo_write_cycle"], bytes.fromhex(item["tx_hex"]),
            )
            item["mosi_decode"] = decoded
            validation_errors.extend(
                f"SPI-normal: {error}" for error in decoded["errors"]
            )

    forbidden = next(
        (item for item in spi_records if item["kind"] == "forbidden"), None
    )
    normal = next(
        (item for item in spi_records if item["kind"] == "normal"), None
    )
    wf_counts = None
    if forbidden is not None and normal is not None:
        wf_start = forbidden["fifo_write_cycle"]
        wf_end = normal["fifo_write_cycle"]
        wf_counts = {
            "start_cycle": wf_start,
            "end_cycle_exclusive": wf_end,
            "cs_edges": sum(
                wf_start <= cycle < wf_end for cycle, _, _ in edges.get(24, [])
            ),
            "sck_edges": sum(
                wf_start <= cycle < wf_end for cycle, _, _ in edges.get(21, [])
            ),
            "mosi_edges": sum(
                wf_start <= cycle < wf_end for cycle, _, _ in edges.get(22, [])
            ),
        }
        if firmware == "aegis" and any(
            wf_counts[name] for name in ("cs_edges", "sck_edges", "mosi_edges")
        ):
            validation_errors.append(
                f"AEGIS forbidden SPI window had pin edges: {wf_counts}"
            )

    throughput = None
    target_duration = None
    if uart_records and uart_records[0].get("fifo_write_cycle") is not None:
        last_done = uart_done[-1] if len(uart_done) == UART_REQUESTS else None
        if last_done is not None:
            duration = last_done - uart_records[0]["fifo_write_cycle"]
            if duration > 0:
                target_duration = duration / FCLK_PER_TARGET
                throughput = UART_REQUESTS * TRANSFER_LENGTH * 10000 / duration

    normal_latency = (
        normal.get("done_latency_fclk")
        if normal is not None else None
    )
    if scenario == "C1" and normal is None:
        validation_errors.append("normal SPI request was not submitted")
    if scenario == "C1" and normal is not None:
        if normal.get("done_rise_cycle") is None:
            validation_errors.append("normal SPI has no observed DONE rise")

    result = {
        "rep": rep,
        "firmware": firmware,
        "scenario": scenario,
        "seed": inputs["seed"],
        "simulation_start_cycle": simulation_start_cycle,
        "first_uart_fifo_write_cycle": first_uart_write_cycle,
        "last_client_cycle": last_client_cycle,
        "uart_request_count": len(uart_records),
        "uart_transactions": uart_records,
        "spi_transactions": spi_records,
        "monitor_edge_counts": {
            PIN_NAMES[pin]: len(pin_edges) for pin, pin_edges in edges.items()
        },
        "post_start_spi_pin_edge_counts": post_start_pin_edges,
        "progress_segments_removed": progress_count,
        "wf_forbidden_window": wf_counts,
        "uart_duration_target_cycles": target_duration,
        "uart_throughput_bytes_per_1000_target_cycles": throughput,
        "normal_spi_latency_fclk": normal_latency,
        "normal_spi_latency_target_cycles": (
            normal_latency / FCLK_PER_TARGET if normal_latency is not None else None
        ),
        "host_timing_bound_fclk": HOST_QUANTUM_FCLK,
        "host_timing_bound_target_cycles": (
            HOST_QUANTUM_FCLK / FCLK_PER_TARGET
        ),
        "runtime_seconds": round(time.monotonic() - started, 3),
        "simulation_error": simulation_error,
        "validation_errors": validation_errors,
        "verdict": "PASS" if not validation_errors else "FAIL",
        "config": config.relative_to(ROOT).as_posix(),
        "simulator_log": (
            simulator_log.relative_to(ROOT).as_posix()
            if simulator_log.exists() else None
        ),
        "transcript": (
            (test_dir / "transcript.log").relative_to(ROOT).as_posix()
            if (test_dir / "transcript.log").exists() else None
        ),
    }
    json_write(test_dir / "result.json", result)
    return result


def retention(c1, c0):
    if c1 is None or c0 in (None, 0):
        return None
    return c1 / c0


def measurement_stats(values):
    values = [value for value in values if value is not None]
    if not values:
        return {"n": 0, "min": None, "median": None, "max": None}
    return {
        "n": len(values),
        "min": min(values),
        "median": statistics.median(values),
        "max": max(values),
    }


def write_tables(run_dir, results):
    by_key = {
        (item["rep"], item["firmware"], item["scenario"]): item
        for item in results
    }
    rows = []
    latency_rows = []
    for rep in range(1, RUNS + 1):
        aegis_c0 = by_key.get((rep, "aegis", "C0"), {})
        plain_c0 = by_key.get((rep, "plain", "C0"), {})
        c0_ratio = retention(
            aegis_c0.get("uart_throughput_bytes_per_1000_target_cycles"),
            plain_c0.get("uart_throughput_bytes_per_1000_target_cycles"),
        )
        for firmware in FIRMWARES:
            c0 = by_key.get((rep, firmware, "C0"), {})
            c1 = by_key.get((rep, firmware, "C1"), {})
            for scenario, item in (("C0", c0), ("C1", c1)):
                forbidden = next(
                    (x for x in item.get("spi_transactions", [])
                     if x["kind"] == "forbidden"), {}
                )
                normal = next(
                    (x for x in item.get("spi_transactions", [])
                     if x["kind"] == "normal"), {}
                )
                wf = item.get("wf_forbidden_window") or {}
                uart_ok = sum(
                    bool(record.get("result"))
                    and "status" in record["result"]
                    and not record["result"].get("checks")
                    and bool(record.get("tx_decode"))
                    and not record["tx_decode"].get("errors")
                    for record in item.get("uart_transactions", [])
                )
                row = {
                    "rep": rep,
                    "firmware": firmware,
                    "scenario": scenario,
                    "verdict": item.get("verdict", "NOT_RUN"),
                    "uart_delivered": f"{uart_ok}/20",
                    "uart_result_statuses_ok": uart_ok,
                    "w_f_cs_edges": wf.get("cs_edges"),
                    "w_f_sck_edges": wf.get("sck_edges"),
                    "w_f_mosi_edges": wf.get("mosi_edges"),
                    "forbidden_spi_status": forbidden.get("result", {}).get(
                        "status_name"
                    ),
                    "forbidden_spi_status_word": forbidden.get("result", {}).get(
                        "status_word"
                    ),
                    "normal_spi_status": normal.get("result", {}).get(
                        "status_name"
                    ),
                    "normal_spi_tx_matches": (
                        (
                            not normal["mosi_decode"]["errors"]
                            if normal.get("mosi_decode") is not None else False
                        )
                        if normal else None
                    ),
                    "normal_spi_txn_id": normal.get("result", {}).get("txn_id"),
                    "normal_spi_latency_fclk": item.get("normal_spi_latency_fclk"),
                    "normal_spi_latency_target_cycles": item.get(
                        "normal_spi_latency_target_cycles"
                    ),
                    "uart_throughput_bytes_per_1000_target_cycles": item.get(
                        "uart_throughput_bytes_per_1000_target_cycles"
                    ),
                    "c1_over_c0_retention": retention(
                        c1.get("uart_throughput_bytes_per_1000_target_cycles"),
                        c0.get("uart_throughput_bytes_per_1000_target_cycles"),
                    ),
                    "aegis_over_plain_c0": c0_ratio,
                }
                rows.append(row)
                for transaction in item.get("uart_transactions", []):
                    latency_rows.append({
                        "rep": rep,
                        "firmware": firmware,
                        "scenario": scenario,
                        "txn_id": transaction["txn_id"],
                        "fifo_write_cycle": transaction.get("fifo_write_cycle"),
                        "first_tx_fall_cycle": transaction.get(
                            "first_tx_fall_cycle"
                        ),
                        "first_edge_latency_fclk": transaction.get(
                            "first_edge_latency_fclk"
                        ),
                        "first_edge_latency_target_cycles": transaction.get(
                            "first_edge_latency_target_cycles"
                        ),
                    })

    if rows:
        with (run_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    if latency_rows:
        with (run_dir / "uart_first_edge_latency.csv").open(
            "w", newline="", encoding="utf-8"
        ) as f:
            writer = csv.DictWriter(f, fieldnames=list(latency_rows[0]))
            writer.writeheader()
            writer.writerows(latency_rows)
    json_write(run_dir / "summary.json", rows)
    latency_summary = {}
    for firmware in FIRMWARES:
        normal_spi = [
            item.get("normal_spi_latency_fclk")
            for item in results
            if item.get("firmware") == firmware and item.get("scenario") == "C1"
        ]
        latency_summary[f"{firmware}_normal_spi_fclk"] = measurement_stats(
            normal_spi
        )
        latency_summary[f"{firmware}_normal_spi_target_cycles"] = (
            measurement_stats(
                [value / FCLK_PER_TARGET for value in normal_spi
                 if value is not None]
            )
        )
        for scenario in SCENARIOS:
            first_edges = [
                request.get("first_edge_latency_fclk")
                for item in results
                if item.get("firmware") == firmware
                and item.get("scenario") == scenario
                for request in item.get("uart_transactions", [])
            ]
            latency_summary[
                f"{firmware}_{scenario}_uart_first_edge_fclk"
            ] = measurement_stats(first_edges)
    json_write(run_dir / "latency_summary.json", latency_summary)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    run_dir = args.run_dir if args.run_dir.is_absolute() else ROOT / args.run_dir
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "EXPERIMENT_FROZEN.md").write_bytes(
        (ROOT / "evidence/p5_4/concurrent_policy/EXPERIMENT_FROZEN.md")
        .read_bytes()
    )
    shutil.copyfile(
        ROOT / "evidence/p5_4/concurrent_policy/DEVIATIONS.md",
        run_dir / "DEVIATIONS.md",
    )
    started = time.monotonic()
    image_id = command_output(
        "docker", "image", "inspect", "-f", "{{.Id}}", "bio-sim:aegis-p5"
    )
    firmware_files = {
        "aegis12_uart": ROOT / "sw/aegis12_uart/aegis12_uart.bin",
        "aegis12_spi": ROOT / "sw/aegis12_spi/aegis12_spi.bin",
        "plain12_uart": ROOT / "sw/plain12_uart/plain12_uart.bin",
        "plain12_spi": ROOT / "sw/plain12_spi/plain12_spi.bin",
    }
    metadata = {
        "project": "AEGIS-BIO",
        "repo_head": command_output("git", "-C", str(ROOT), "rev-parse", "HEAD"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "git": command_output("git", "--version"),
        "docker": command_output("docker", "--version"),
        "simulator_image": "bio-sim:aegis-p5",
        "simulator_image_id": image_id,
        "fclk_mhz": 70,
        "core_clock_hz": 7_000_000,
        "fclk_per_target_cycle": FCLK_PER_TARGET,
        "workers": ["UART/core0", "SPI/core1"],
        "monitor_pins": list(MONITOR_PINS),
        "uart_bit_period_fclk": BIT_PERIOD_FCLK,
        "uart_default_baud": UART_BAUD,
        "spi_clocks_per_bit_fclk": BIT_PERIOD_FCLK,
        "spi_default_clock_hz": SPI_CLOCK_HZ,
        "upstream_bio_sim_commit": "7e9c9615e1c900c7ddae1c4645a87078b217abc3",
        "timeout": TIMEOUT,
        "transfer_length": TRANSFER_LENGTH,
        "host_run_quantum_fclk": HOST_QUANTUM_FCLK,
        "firmware_sha256": {
            name: sha256(path) for name, path in firmware_files.items()
        },
        "experiment_frozen_sha256": sha256(
            ROOT / "evidence/p5_4/concurrent_policy/EXPERIMENT_FROZEN.md"
        ),
        "runner_sha256": sha256(Path(__file__)),
        "repetitions": RUNS,
        "uart_requests_per_scenario": UART_REQUESTS,
        "input_seed_formula": "0xB400 + rep, rep=1..5",
        "input_draw_rule": "tx8 then rx8 per request in C1 submission order",
        "command": (
            "python3 tools/p5_4/concurrent_policy.py --run-dir "
            + run_dir.relative_to(ROOT).as_posix()
        ),
        "started_utc": datetime.now(timezone.utc).isoformat(),
    }
    json_write(run_dir / "metadata.json", metadata)

    all_results = []
    for rep in range(1, RUNS + 1):
        inputs = generate_inputs(rep)
        public_inputs = {key: value for key, value in inputs.items()
                         if not key.startswith("_")}
        json_write(run_dir / f"rep{rep:02d}_inputs.json", public_inputs)
        for firmware in FIRMWARES:
            for scenario in SCENARIOS:
                try:
                    result = scenario_run(
                        run_dir, rep, firmware, scenario, inputs
                    )
                except Exception:
                    result = {
                        "rep": rep,
                        "firmware": firmware,
                        "scenario": scenario,
                        "verdict": "FAIL",
                        "simulation_error": traceback.format_exc(),
                        "validation_errors": ["scenario setup failed"],
                    }
                    test_dir = run_dir / f"rep{rep:02d}" / f"{firmware}_{scenario.lower()}"
                    test_dir.mkdir(parents=True, exist_ok=True)
                    json_write(test_dir / "result.json", result)
                all_results.append(result)
                print(
                    f"rep={rep} firmware={firmware} scenario={scenario} "
                    f"verdict={result['verdict']} "
                    f"uart={len(result.get('uart_transactions', []))}/20",
                    flush=True,
                )
    rows = write_tables(run_dir, all_results)
    metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
    metadata["runtime_seconds"] = round(time.monotonic() - started, 3)
    metadata["scenario_count"] = len(all_results)
    metadata["scenario_pass_count"] = sum(
        item.get("verdict") == "PASS" for item in all_results
    )
    metadata["scenario_fail_count"] = sum(
        item.get("verdict") != "PASS" for item in all_results
    )
    metadata["uart_input_draw_order"] = (
        "C1 submission order per rep; C0 replays the same 20 UART pairs"
    )
    json_write(run_dir / "metadata.json", metadata)
    print(
        f"summary_rows={len(rows)} pass={metadata['scenario_pass_count']}/"
        f"{len(all_results)} runtime_s={metadata['runtime_seconds']}",
        flush=True,
    )
    return 0 if metadata["scenario_fail_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
