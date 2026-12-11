#!/usr/bin/env python3
"""Capture AEGIS pin traffic for private Pavona UART/SPI interop checks."""
import argparse
import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "host"),
    str(ROOT / "host" / "v12"),
    str(ROOT / "tools" / "p5_4"),
]
import b8_monitor_audit
import bench
import model
import run_v12

UART_PINS = (17, 20)
SPI_PINS = (27, 21, 22, 24)
ALL_PINS = (17, 27, 20, 21, 22, 24)
MONITOR_EDGE = re.compile(
    r"\[mon\]\s+cyc=(\d+)\s+\(\d+\s+ps\)\s+gpio_out\[(\d+)\]: ([01]) -> ([01])"
)


def config_for(test_dir):
    return bench.make_config(
        test_dir,
        bench.WORKERS,
        {"UART": "aegis", "SPI": "aegis"},
        ALL_PINS,
    )


def _perform_uart(client, txn_id, tx_data, rx_data):
    return run_v12.perform(
        client, "UART", txn_id, model.OP_UART_XFER, model.PROTO_UART,
        model.EP_UART, len(tx_data), 1_000_000, tx_data=tx_data,
        rx_data=rx_data,
    )


def _perform_spi(client, txn_id, tx_data, rx_data, magic=None):
    return run_v12.perform(
        client, "SPI", txn_id, model.OP_SPI_XFER, model.PROTO_SPI,
        model.EP_SPI, len(tx_data), 1_000_000, tx_data=tx_data,
        rx_data=rx_data, magic=magic,
    )


def write_expected(path, values):
    path.write_text("".join(f"{value:02x}\n" for value in values),
                    encoding="ascii")


def parse_monitor_edges(log_path):
    raw = log_path.read_bytes()
    joined = b8_monitor_audit.PROGRESS.sub(b"", raw).decode(
        "utf-8", "replace"
    )
    edges = {
        pin: [
            (int(match.group(1)), int(match.group(3)), int(match.group(4)))
            for match in MONITOR_EDGE.finditer(joined)
            if int(match.group(2)) == pin
        ]
        for pin in ALL_PINS
    }
    return raw, joined, edges


def filtered_edges(events, start_cycle, end_cycle):
    return [
        (cycle - start_cycle, new)
        for cycle, _old, new in events
        if start_cycle < cycle <= end_cycle
    ]


def write_edge_csv(path, initial_level, events):
    rows = [(0, initial_level), *events]
    path.write_text(
        "".join(f"{cycle},{level}\n" for cycle, level in rows),
        encoding="ascii",
    )


def write_vcd(path, initial, events_by_pin):
    ids = {"cs": "A", "sck": "B", "mosi": "C"}
    with path.open("w", encoding="ascii") as out:
        out.write("$date private run $end\n")
        out.write("$version Pavona interop monitor-edge export $end\n")
        out.write("$timescale 1ps $end\n")
        out.write("$scope module spi_top $end\n")
        for name, ident in ids.items():
            out.write(f"$var wire 1 {ident} {name} $end\n")
        out.write("$upscope $end\n$enddefinitions $end\n")
        out.write("#0\n")
        for name, ident in ids.items():
            out.write(f"{initial[name]}{ident}\n")
        changes = []
        for name, events in events_by_pin.items():
            for cycle, level in events:
                changes.append((cycle * 14286, name, level))
        for time_ps, name, level in sorted(changes):
            out.write(f"#{time_ps}\n{level}{ids[name]}\n")


def capture_uart(test_dir, payloads, seed=None):
    config = config_for(test_dir)
    records = []
    expected = []
    rng = random.Random(seed) if seed is not None else None
    with run_v12.SimSession(test_dir, config) as client:
        client.advance(4096)
        capture_start = client.cycle
        initial_gpio = client.output
        for txn_id, payload in enumerate(payloads, 1):
            if rng is None:
                rx_data = bytes((0xA5 ^ txn_id) for _ in payload)
            else:
                payload = bytes(rng.randrange(256) for _ in range(8))
                rx_data = bytes(rng.randrange(256) for _ in range(8))
            result = _perform_uart(client, txn_id, payload, rx_data)
            records.append({
                "txn_id": txn_id,
                "tx_data_hex": payload.hex(),
                "rx_data_hex": rx_data.hex(),
                "result": result,
            })
            expected.extend(payload)
        capture_end = client.cycle

    raw, joined, edges = parse_monitor_edges(test_dir / "simulator.log")
    tx_events = filtered_edges(edges[20], capture_start, capture_end)
    edge_csv = test_dir / "tx_edges.csv"
    expected_file = test_dir / "expected.hex"
    write_edge_csv(edge_csv, (initial_gpio >> 20) & 1, tx_events)
    write_expected(expected_file, expected)
    result = {
        "transactions": records,
        "expected_tx_hex": bytes(expected).hex(),
        "capture_start_cycle": capture_start,
        "capture_end_cycle": capture_end,
        "initial_gpio_out": f"0x{initial_gpio:08x}",
        "monitor_tx_edge_count": len(tx_events),
        "estimated_bit_period_fclk": estimate_bit_period(tx_events),
        "rejoined_monitor_lines": len(MONITOR_EDGE.findall(joined)),
        "raw_log_bytes": len(raw),
        "edge_csv": edge_csv.name,
        "expected_file": expected_file.name,
    }
    (test_dir / "capture.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def capture_spi(test_dir):
    config = config_for(test_dir)
    requests = (
        ("normal_len8", bytes(range(0x10, 0x18)), bytes(range(0x80, 0x88)), None),
        ("short_len1", b"\xa5", b"\x5a", None),
        ("rejected_bad_magic", b"\xde\xad\xbe\xef\x12\x34\x56\x78",
         b"\x00" * 8, 0x44),
    )
    windows = []
    with run_v12.SimSession(test_dir, config) as client:
        client.advance(4096)
        for txn_id, (name, tx_data, rx_data, magic) in enumerate(requests, 1):
            start_cycle = client.cycle
            initial_gpio = client.output
            result = _perform_spi(client, txn_id, tx_data, rx_data, magic)
            end_cycle = client.cycle
            windows.append({
                "name": name,
                "txn_id": txn_id,
                "tx_data_hex": tx_data.hex(),
                "rx_data_hex": rx_data.hex(),
                "start_cycle": start_cycle,
                "end_cycle": end_cycle,
                "initial_gpio_out": f"0x{initial_gpio:08x}",
                "result": result,
            })

    raw, joined, edges = parse_monitor_edges(test_dir / "simulator.log")
    pin_names = {"cs": 24, "sck": 21, "mosi": 22}
    for window in windows:
        initial_gpio = int(window["initial_gpio_out"], 16)
        events = {
            name: filtered_edges(
                edges[pin], window["start_cycle"], window["end_cycle"]
            )
            for name, pin in pin_names.items()
        }
        window["raw_edge_counts"] = {
            name: len(pin_events) for name, pin_events in events.items()
        }
        vcd_path = test_dir / f"{window['name']}.vcd"
        write_vcd(
            vcd_path,
            {
                "cs": (initial_gpio >> 24) & 1,
                "sck": (initial_gpio >> 21) & 1,
                "mosi": (initial_gpio >> 22) & 1,
            },
            events,
        )
        window["vcd"] = vcd_path.name
    output = {
        "cases": windows,
        "rejoined_monitor_lines": len(MONITOR_EDGE.findall(joined)),
        "raw_log_bytes": len(raw),
        "monitor_pins": list(ALL_PINS),
    }
    (test_dir / "capture.json").write_text(
        json.dumps(output, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


def synthetic_waveform(path, expected_file):
    payload = bytes((0x00, 0x55, 0xAA, 0xFF))
    bit_period = 80
    cycle = 100
    level = 1
    events = []
    for byte in payload:
        for value in (0, *((byte >> bit) & 1 for bit in range(8)), 1):
            if value != level:
                events.append((cycle, value))
                level = value
            cycle += bit_period
    write_edge_csv(path, 1, events)
    write_expected(expected_file, payload)
    return {"expected_hex": payload.hex(), "bit_period_fclk": bit_period,
            "start_cycle": 100, "edges": len(events)}


def estimate_bit_period(events):
    gaps = [
        right[0] - left[0]
        for left, right in zip(events, events[1:])
        if right[0] > left[0]
    ]
    if not gaps:
        raise RuntimeError("no TX edge gaps available to estimate bit period")
    return min(gaps)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--phase", choices=("synthetic", "capture"),
                        default="capture")
    args = parser.parse_args()
    run_dir = (ROOT / args.run_dir).resolve()
    if args.phase == "synthetic":
        run_dir.mkdir(parents=True, exist_ok=False)
        synthetic_dir = run_dir / "synthetic"
        synthetic_dir.mkdir()
        synthetic = synthetic_waveform(
            synthetic_dir / "tx_edges.csv",
            synthetic_dir / "expected.hex",
        )
        print(json.dumps({"run_dir": args.run_dir, **synthetic}, indent=2))
        return
    if not (run_dir / "synthetic" / "tx_edges.csv").is_file():
        raise RuntimeError("run --phase synthetic before capture")
    if (run_dir / "capture_summary.json").exists():
        raise RuntimeError("capture output already exists; choose a new run directory")
    synthetic = {
        "expected_hex": "0055aaff",
        "bit_period_fclk": 80,
        "start_cycle": 100,
    }

    known_payloads = (
        b"\x00\x55\xaa\xff",
        b"\xde\xad\xbe\xef",
        b"\xaa\x55\x00\xff",
    )
    known_dir = run_dir / "uart_known_consecutive"
    known_dir.mkdir()
    known = capture_uart(known_dir, known_payloads)
    b8_dir = run_dir / "uart_b8_seed_b801"
    b8_dir.mkdir()
    b8 = capture_uart(b8_dir, [b""] * 50, seed=0xB801)
    spi_dir = run_dir / "spi_cases"
    spi_dir.mkdir()
    spi = capture_spi(spi_dir)

    summary = {
        "synthetic": synthetic,
        "uart_known_consecutive": known,
        "uart_b8_seed_b801": b8,
        "spi": spi,
    }
    (run_dir / "capture_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "run_dir": args.run_dir,
        "synthetic": synthetic,
        "uart_known_valid": len(known["transactions"]),
        "uart_b8_valid": len(b8["transactions"]),
        "uart_bit_period_fclk": {
            name: item["estimated_bit_period_fclk"]
            for name, item in (
                ("known", known), ("b8", b8)
            )
        },
        "spi_raw_edge_counts": {
            case["name"]: case["raw_edge_counts"] for case in spi["cases"]
        },
    }, indent=2))


if __name__ == "__main__":
    main()
