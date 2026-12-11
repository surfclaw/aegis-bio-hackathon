#!/usr/bin/env python3
"""Run the post-hoc S1/S2 variations without changing the frozen runner."""

import argparse
import csv
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/p5_4"))
import concurrent_policy as frozen


ORIGINAL_SESSION = frozen.run_v12.SimSession
ACTIVE_VARIANT = None
ACTIVE_CLIENTS = []
CANCEL_TX = b"S2CANCEL"
CANCEL_RX = b"12345678"


class ClientProxy:
    def __init__(self, client, variant):
        self.client = client
        self.variant = variant
        self.actions = []
        self.current_uart_txn = None
        self.cancel_armed = False

    def __getattr__(self, name):
        return getattr(self.client, name)

    @property
    def cycle(self):
        if self.variant == "S2" and self.cancel_armed:
            self.cancel_armed = False
            self._cancel_before_uart10()
        return self.client.cycle

    def _cancel_before_uart10(self):
        before = self.client.cycle
        action = {
            "action": "existing_spi_cancel_before_uart10_and_normal",
            "txn_id": 3,
            "length": 8,
            "cancel_after_bytes": 1,
            "tx_hex": CANCEL_TX.hex(),
            "rx_hex": CANCEL_RX.hex(),
            "start_cycle": before,
        }
        try:
            action["result"] = frozen.run_v12.perform(
                self.client,
                "SPI",
                3,
                frozen.model.OP_SPI_XFER,
                frozen.model.PROTO_SPI,
                frozen.model.EP_SPI,
                8,
                frozen.TIMEOUT,
                tx_data=CANCEL_TX,
                rx_data=CANCEL_RX,
                mode="cancel",
                cancel_after_bytes=1,
            )
        except Exception as exc:
            action["error"] = f"{type(exc).__name__}: {exc}"
        bank = frozen.model.SPEC["banks"]["SPI_RESULT"]
        remaining = self.client.fifo_level(bank)
        action["drained_result_words"] = (
            [f"0x{x:08x}" for x in self.client.fifo_read(bank, remaining)]
            if remaining else []
        )
        action["end_cycle"] = self.client.cycle
        self.actions.append(action)

    def submit(self, worker, w0, w1, w2, payload=()):
        if worker == "UART":
            self.current_uart_txn = (w1 >> 16) & 0xFFFF
            return self.client.submit(worker, w0, w1, w2, payload)
        if worker == "SPI" and self.variant == "S1" and (w0 >> 24) == 0x44:
            self.actions.append({
                "action": "forbidden_header_only",
                "payload_words_written": 0,
            })
            return self.client.submit(worker, w0, w1, w2, ())
        return self.client.submit(worker, w0, w1, w2, payload)

    def read_result(self, bank, count, max_cycles=2_000_000):
        result = self.client.read_result(bank, count, max_cycles)
        uart_result_bank = frozen.model.SPEC["banks"]["UART_RESULT"]
        if (
            self.variant == "S2"
            and bank == uart_result_bank
            and self.current_uart_txn == 9
        ):
            self.cancel_armed = True
        return result


class SessionProxy:
    def __init__(self, *args, **kwargs):
        self.session = ORIGINAL_SESSION(*args, **kwargs)
        self.proxy = None

    def __enter__(self):
        self.proxy = ClientProxy(self.session.__enter__(), ACTIVE_VARIANT)
        ACTIVE_CLIENTS.append(self.proxy)
        return self.proxy

    def __exit__(self, *args):
        return self.session.__exit__(*args)


def write_summary(run_dir, results):
    frozen_c0 = {}
    base_dir = ROOT / "evidence/p5_4/concurrent_policy/20261206T083649Z"
    for rep in range(1, 6):
        for firmware in frozen.FIRMWARES:
            path = base_dir / f"rep{rep:02d}" / f"{firmware}_c0" / "result.json"
            frozen_c0[(rep, firmware)] = json.loads(path.read_text())[
                "uart_throughput_bytes_per_1000_target_cycles"
            ]
    output = run_dir / "supplementary_summary.csv"
    fields = [
        "variant", "rep", "firmware", "seed", "uart_results",
        "forbidden_status", "wf_cs_edges", "wf_sck_edges", "wf_mosi_edges",
        "normal_spi_status", "normal_spi_txn_id", "normal_spi_mosi_match",
        "normal_spi_latency_fclk", "uart_throughput_bytes_per_1000_target_cycles",
        "frozen_c0_throughput", "retention", "host_timing_bound_fclk",
        "verdict",
    ]
    rows = []
    for item in results:
        forbidden = next((x for x in item.get("spi_transactions", [])
                          if x.get("kind") == "forbidden"), {})
        normal = next((x for x in item.get("spi_transactions", [])
                       if x.get("kind") == "normal"), {})
        wf = item.get("wf_forbidden_window") or {}
        throughput = item.get("uart_throughput_bytes_per_1000_target_cycles")
        c0 = frozen_c0[(item["rep"], item["firmware"])]
        status_word = (normal.get("result") or {}).get("status_word")
        status = (
            (int(status_word, 16) >> 8) & 0xFF if status_word else None
        )
        rows.append({
            "variant": item["supplementary_variant"],
            "rep": item["rep"],
            "firmware": item["firmware"],
            "seed": item.get("seed"),
            "uart_results": f'{len(item.get("uart_transactions", []))}/20',
            "forbidden_status": (forbidden.get("result") or {}).get("status_name"),
            "wf_cs_edges": wf.get("cs_edges"),
            "wf_sck_edges": wf.get("sck_edges"),
            "wf_mosi_edges": wf.get("mosi_edges"),
            "normal_spi_status": status,
            "normal_spi_txn_id": (
                ((int(status_word, 16) >> 16) & 0xFFFF) if status_word else None
            ),
            "normal_spi_mosi_match": not (
                (normal.get("mosi_decode") or {}).get("errors")
            ) if normal else False,
            "normal_spi_latency_fclk": item.get("normal_spi_latency_fclk"),
            "uart_throughput_bytes_per_1000_target_cycles": throughput,
            "frozen_c0_throughput": c0,
            "retention": throughput / c0 if throughput is not None and c0 else None,
            "host_timing_bound_fclk": frozen.HOST_QUANTUM_FCLK,
            "verdict": item.get("verdict"),
        })
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    latencies = {}
    for variant in ("S1", "S2"):
        for firmware in frozen.FIRMWARES:
            values = [
                item["normal_spi_latency_fclk"] for item in results
                if item["supplementary_variant"] == variant
                and item["firmware"] == firmware
                and item.get("normal_spi_latency_fclk") is not None
            ]
            latencies[f"{variant}_{firmware}"] = {
                "n": len(values),
                "min_fclk": min(values) if values else None,
                "median_fclk": statistics.median(values) if values else None,
                "max_fclk": max(values) if values else None,
                "host_granularity_bound_fclk": frozen.HOST_QUANTUM_FCLK,
            }
    frozen.json_write(run_dir / "latency_summary.json", latencies)
    return rows


def main():
    global ACTIVE_VARIANT
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--variants", nargs="+", choices=("S1", "S2"),
                        default=("S1", "S2"))
    args = parser.parse_args()
    run_dir = args.run_dir if args.run_dir.is_absolute() else ROOT / args.run_dir
    if not (run_dir / "DEVIATIONS.md").is_file():
        raise SystemExit("pre-run DEVIATIONS.md is required")

    frozen.run_v12.SimSession = SessionProxy
    started = time.monotonic()
    metadata = {
        "scope": "SUPPLEMENTARY; frozen C1 results unchanged",
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "repo_head": frozen.command_output("git", "-C", str(ROOT), "rev-parse", "HEAD"),
        "simulator_image_id": frozen.command_output(
            "docker", "image", "inspect", "-f", "{{.Id}}", "bio-sim:aegis-p5"
        ),
        "runner_sha256": frozen.sha256(Path(__file__)),
        "frozen_runner_sha256": frozen.sha256(Path(frozen.__file__)),
        "input_seed_formula": "0xB400 + rep, rep=1..5",
        "cancel_tx_hex": CANCEL_TX.hex(),
        "cancel_rx_hex": CANCEL_RX.hex(),
        "cancel_path": "run_v12.perform SPI mode=cancel; cancel_after_bytes=1",
        "host_timing_bound_fclk": frozen.HOST_QUANTUM_FCLK,
    }
    frozen.json_write(run_dir / "metadata.json", metadata)
    all_results = []
    for variant in args.variants:
        ACTIVE_VARIANT = variant
        variant_dir = run_dir / variant
        variant_dir.mkdir(exist_ok=False)
        for rep in range(1, frozen.RUNS + 1):
            inputs = frozen.generate_inputs(rep)
            public_inputs = {
                key: value for key, value in inputs.items()
                if not key.startswith("_")
            }
            frozen.json_write(variant_dir / f"rep{rep:02d}_inputs.json",
                              public_inputs)
            for firmware in frozen.FIRMWARES:
                ACTIVE_CLIENTS.clear()
                result = frozen.scenario_run(
                    variant_dir, rep, firmware, "C1", inputs
                )
                result["supplementary_variant"] = variant
                result["intervention"] = (
                    "header only for forbidden bad-magic SPI"
                    if variant == "S1"
                    else "existing one-byte SPI cancel before normal request"
                )
                result["supplementary_actions"] = (
                    ACTIVE_CLIENTS[-1].actions if ACTIVE_CLIENTS else []
                )
                test_dir = variant_dir / f"rep{rep:02d}" / f"{firmware}_c1"
                frozen.json_write(test_dir / "result.json", result)
                all_results.append(result)
                print(
                    f"{variant} rep={rep} firmware={firmware} "
                    f"verdict={result['verdict']} "
                    f"uart={len(result.get('uart_transactions', []))}/20",
                    flush=True,
                )
    rows = write_summary(run_dir, all_results)
    metadata["runtime_seconds"] = round(time.monotonic() - started, 3)
    metadata["row_count"] = len(rows)
    metadata["pass_count"] = sum(row["verdict"] == "PASS" for row in rows)
    metadata["fail_count"] = len(rows) - metadata["pass_count"]
    metadata["variants"] = list(args.variants)
    frozen.json_write(run_dir / "metadata.json", metadata)
    print(
        f"SUPPLEMENTARY rows={len(rows)} pass={metadata['pass_count']} "
        f"fail={metadata['fail_count']} runtime_s={metadata['runtime_seconds']}",
        flush=True,
    )
    return 0 if metadata["fail_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
