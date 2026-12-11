#!/usr/bin/env python3
"""Run the frozen P5.5 rejected-SPI recovery experiment (unmodified firmware)."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import random
import statistics
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "p5_4"))
import concurrent_policy as cp
from concurrent_policy import bench, model, run_v12

SCENARIOS = ("R1", "R2", "X1")
SPI_REQ = model.SPEC["banks"]["SPI_REQUEST"]
SPI_RES = model.SPEC["banks"]["SPI_RESULT"]
P54_AEGIS_C0_THROUGHPUT = 0.882668
SPI_PINS = {"cs": 24, "sck": 21, "mosi": 22}


def edge_counts(edges, start, end):
    return {
        f"{name}_edges": sum(start <= c < end for c, _, _ in edges.get(pin, []))
        for name, pin in SPI_PINS.items()
    }


def scenario_run(run_dir, rep, scenario, inputs):
    test_dir = run_dir / f"rep{rep:02d}" / scenario.lower()
    test_dir.mkdir(parents=True, exist_ok=False)
    config = bench.make_config(
        test_dir, ("UART", "SPI"), {"UART": "aegis", "SPI": "aegis"},
        cp.MONITOR_PINS,
    )
    rng3 = random.Random(0xB500 + rep)
    spi_data = dict(inputs["_spi_bytes"])
    spi_data["normal3"] = cp.draw_pair(rng3)
    errors = []
    uart_records, spi_records = [], []
    obs = {}
    sim_error = None
    last_cycle = None
    try:
        with run_v12.SimSession(test_dir, config) as client:
            start_cycle = client.cycle
            obs["simulation_start_cycle"] = start_cycle
            for txn_id in range(1, cp.UART_REQUESTS + 1):
                u = inputs["_uart_bytes"][txn_id]
                item = {"txn_id": txn_id, "fifo_write_cycle": client.cycle,
                        "tx_hex": u["tx"].hex(), "rx_hex": u["rx"].hex()}
                client.submit("UART", *cp.header("UART", txn_id),
                              model.pack_payload(u["tx"]))
                plans = {"UART": {"rx": u["rx"]}}
                wait_for = ["UART"]
                spi_item = None

                if txn_id == 5:
                    if scenario == "X1":
                        fields = run_v12._pack_header(
                            "SPI", 1, model.OP_SPI_XFER, model.PROTO_SPI,
                            model.EP_SPI, 16, cp.TIMEOUT, magic=0x44)
                        inner = run_v12._pack_header(
                            "SPI", 0x77, model.OP_SPI_XFER, model.PROTO_SPI,
                            model.EP_SPI, 4, cp.TIMEOUT)
                        payload = (*inner, 0xDEADBEEF)
                    else:
                        fields = cp.header("SPI", 1, magic=0x44)
                        payload = model.pack_payload(spi_data["forbidden"]["tx"])
                    spi_item = {"kind": "forbidden", "txn_id": 1,
                                "fifo_write_cycle": client.cycle,
                                "words": [f"0x{w:08x}" for w in (*fields, *payload)]}
                    client.submit("SPI", *fields, payload)
                elif txn_id == 6 and scenario in ("R1", "R2"):
                    obs["recovery_cycle_before"] = client.cycle
                    obs["spi_request_level_before_recovery"] = client.fifo_level(SPI_REQ)
                    obs["spi_result_level_before_recovery"] = client.fifo_level(SPI_RES)
                    if scenario == "R1":
                        client.poke("sfr_fifo_clr", 1 << SPI_REQ)
                    else:
                        client.restart_core_and_clear(1, SPI_REQ, SPI_RES)
                    obs["recovery_cycle_after"] = client.cycle
                elif txn_id in (10, 15) and scenario in ("R1", "R2"):
                    kind = "normal" if txn_id == 10 else "normal3"
                    spi_txn = 2 if txn_id == 10 else 3
                    d = spi_data[kind]
                    spi_item = {"kind": kind, "txn_id": spi_txn,
                                "fifo_write_cycle": client.cycle,
                                "initial_gpio": client.output,
                                "tx_hex": d["tx"].hex(), "rx_hex": d["rx"].hex()}
                    client.submit("SPI", *cp.header("SPI", spi_txn),
                                  model.pack_payload(d["tx"]))
                    plans["SPI"] = {"miso": d["rx"]}
                    wait_for.append("SPI")
                if spi_item is not None:
                    spi_records.append(spi_item)

                service_error = None
                try:
                    client.service_transfers(plans, wait_for=wait_for)
                except run_v12.driver.DriverError as exc:
                    service_error = str(exc)
                    errors.append(f"UART-{txn_id}: service error: {service_error}")
                    if client.fifo_level(model.SPEC["banks"]["UART_RESULT"]) < 3:
                        raise
                item["service_error"] = service_error
                item["result"] = cp.response_record(
                    client, "UART", txn_id, model.STATUS["OK"], u["rx"])
                errors.extend(f"UART-{txn_id}: {e}" for e in item["result"]["checks"])
                uart_records.append(item)

                if spi_item is not None and scenario != "X1":
                    if spi_item["kind"] == "forbidden":
                        res = cp.response_record(
                            client, "SPI", 1, model.STATUS["ERR_BAD_MAGIC"], b"")
                        if res["result_word_count"] != 1:
                            res["checks"].append(
                                f"result words {res['result_word_count']} != 1")
                    else:
                        res = cp.response_record(
                            client, "SPI", spi_item["txn_id"], model.STATUS["OK"],
                            spi_data[spi_item["kind"]]["rx"])
                    spi_item["result"] = res
                    errors.extend(f"SPI-{spi_item['kind']}: {e}" for e in res["checks"])
                if txn_id == 6:
                    obs["spi_request_level_after_uart6"] = client.fifo_level(SPI_REQ)
                    obs["spi_result_level_after_uart6"] = client.fifo_level(SPI_RES)
                    if scenario == "X1":
                        n = obs["spi_result_level_after_uart6"]
                        words = client.fifo_read(SPI_RES, n) if n else ()
                        obs["x1_spi_result_words"] = [f"0x{w:08x}" for w in words]
                    elif obs["spi_request_level_after_uart6"] or \
                            obs["spi_result_level_after_uart6"]:
                        errors.append("SPI banks not empty after recovery")
            last_cycle = client.cycle
            obs["spi_result_level_at_end"] = client.fifo_level(SPI_RES)
            obs["spi_request_level_at_end"] = client.fifo_level(SPI_REQ)
    except Exception:
        sim_error = traceback.format_exc()
        errors.append("simulation raised an exception")

    edges, progress_count, mon_err = cp.read_monitor_edges(test_dir / "simulator.log")
    if mon_err:
        errors.append(mon_err)
    start_cycle = obs.get("simulation_start_cycle", 0)
    uart_done = [c for c, o, n in edges.get(17, []) if c > start_cycle and (o, n) == (0, 1)]
    spi_done = [c for c, o, n in edges.get(27, []) if c > start_cycle and (o, n) == (0, 1)]
    if len(uart_done) != cp.UART_REQUESTS:
        errors.append(f"UART DONE rises {len(uart_done)} != {cp.UART_REQUESTS}")
    for i, item in enumerate(uart_records):
        done = uart_done[i] if i < len(uart_done) else None
        item["done_rise_cycle"] = done
        if done is None:
            continue
        dec = cp.decode_uart(
            cp.events_between(edges.get(20, []), item["fifo_write_cycle"], done),
            bytes.fromhex(item["tx_hex"]))
        item["tx_decode"] = dec
        errors.extend(f"UART-{item['txn_id']}: {e}" for e in dec["errors"])

    forbidden = next((s for s in spi_records if s["kind"] == "forbidden"), None)
    normals = [s for s in spi_records if s["kind"] != "forbidden"]
    window = None
    if forbidden is not None:
        end = normals[0]["fifo_write_cycle"] if normals else (last_cycle or 0) + 1
        window = {"start_cycle": forbidden["fifo_write_cycle"],
                  "end_cycle_exclusive": end,
                  **edge_counts(edges, forbidden["fifo_write_cycle"], end)}
        window["spi_done_rises"] = sum(
            window["start_cycle"] <= c < end for c in spi_done)
        if scenario != "X1" and any(
                window[k] for k in ("cs_edges", "sck_edges", "mosi_edges")):
            errors.append(f"rejected-request window had SPI pin edges: {window}")
    latencies = []
    for i, item in enumerate(normals):
        nxt = normals[i + 1]["fifo_write_cycle"] if i + 1 < len(normals) else None
        rises = [c for c in spi_done if c > item["fifo_write_cycle"]
                 and (nxt is None or c < nxt)]
        item["done_rises"] = rises
        if len(rises) != 1:
            errors.append(f"SPI-{item['kind']}: DONE rises {len(rises)} != 1")
            continue
        item["done_latency_fclk"] = rises[0] - item["fifo_write_cycle"]
        latencies.append(item["done_latency_fclk"])
        dec = cp.decode_spi(
            cp.events_between(edges.get(21, []), item["fifo_write_cycle"], rises[0]),
            cp.events_between(edges.get(22, []), item["fifo_write_cycle"], rises[0]),
            item["initial_gpio"], item["fifo_write_cycle"],
            bytes.fromhex(item["tx_hex"]))
        item["mosi_decode"] = dec
        errors.extend(f"SPI-{item['kind']}: {e}" for e in dec["errors"])
    if scenario != "X1" and [s["kind"] for s in normals] != ["normal", "normal3"]:
        errors.append("normal SPI requests were not both submitted")

    throughput = None
    if len(uart_done) == cp.UART_REQUESTS and uart_records:
        duration = uart_done[-1] - uart_records[0]["fifo_write_cycle"]
        throughput = cp.UART_REQUESTS * cp.TRANSFER_LENGTH * 10000 / duration
    result = {
        "rep": rep, "scenario": scenario, "seed": inputs["seed"],
        "observations": obs, "last_client_cycle": last_cycle,
        "uart_transactions": uart_records, "spi_transactions": spi_records,
        "rejected_window": window,
        "normal_spi_latency_fclk": latencies,
        "uart_ok_results": sum(not u["result"]["checks"] for u in uart_records),
        "uart_tx_exact": sum(
            not u.get("tx_decode", {"errors": ["x"]})["errors"] for u in uart_records),
        "uart_done_rises": len(uart_done),
        "uart_throughput_bytes_per_1000_target_cycles": throughput,
        "progress_segments_removed": progress_count,
        "simulation_error": sim_error,
        "validation_errors": errors,
        "verdict": "PASS" if not errors else "FAIL",
    }
    cp.json_write(test_dir / "result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    run_dir = args.run_dir if args.run_dir.is_absolute() else ROOT / args.run_dir
    run_dir.mkdir(parents=True, exist_ok=False)
    frozen = ROOT / "evidence/p5_5/reject_recovery/EXPERIMENT_FROZEN.md"
    (run_dir / "EXPERIMENT_FROZEN.md").write_bytes(frozen.read_bytes())
    started = time.monotonic()
    fw = {name: ROOT / f"sw/{name}/{name}.bin" for name in ("aegis12_uart", "aegis12_spi")}
    metadata = {
        "repo_head": cp.command_output("git", "-C", str(ROOT), "rev-parse", "HEAD"),
        "simulator_image": "bio-sim:aegis-p5",
        "simulator_image_id": cp.command_output(
            "docker", "image", "inspect", "-f", "{{.Id}}", "bio-sim:aegis-p5"),
        "upstream_bio_sim_commit": "7e9c9615e1c900c7ddae1c4645a87078b217abc3",
        "firmware_sha256": {k: cp.sha256(v) for k, v in fw.items()},
        "firmware_source_sha256": {
            k: cp.sha256(ROOT / f"sw/{k}/main.c") for k in fw},
        "experiment_frozen_sha256": cp.sha256(frozen),
        "runner_sha256": cp.sha256(Path(__file__)),
        "command": "python3 tools/p5_5/reject_recovery.py --run-dir "
                   + run_dir.relative_to(ROOT).as_posix(),
        "started_utc": datetime.now(timezone.utc).isoformat(),
    }
    cp.json_write(run_dir / "metadata.json", metadata)
    results = []
    for rep in range(1, cp.RUNS + 1):
        inputs = cp.generate_inputs(rep)
        for scenario in SCENARIOS:
            try:
                r = scenario_run(run_dir, rep, scenario, inputs)
            except Exception:
                r = {"rep": rep, "scenario": scenario, "verdict": "FAIL",
                     "simulation_error": traceback.format_exc(),
                     "validation_errors": ["scenario setup failed"]}
            results.append(r)
            print(f"rep={rep} scenario={scenario} verdict={r['verdict']} "
                  f"errors={len(r['validation_errors'])}", flush=True)
    summary = {}
    for scenario in SCENARIOS:
        rs = [r for r in results if r["scenario"] == scenario]
        lat = [v for r in rs for v in r.get("normal_spi_latency_fclk", [])]
        thr = [r["uart_throughput_bytes_per_1000_target_cycles"] for r in rs
               if r.get("uart_throughput_bytes_per_1000_target_cycles")]
        summary[scenario] = {
            "pass": sum(r["verdict"] == "PASS" for r in rs), "runs": len(rs),
            "rejected_window": [r.get("rejected_window") for r in rs],
            "uart_ok_results": [r.get("uart_ok_results") for r in rs],
            "uart_tx_exact": [r.get("uart_tx_exact") for r in rs],
            "normal_spi_latency_fclk": lat,
            "normal_spi_latency_median_fclk": statistics.median(lat) if lat else None,
            "uart_throughput_mean": statistics.mean(thr) if thr else None,
            "uart_retention_vs_p54_aegis_c0": (
                statistics.mean(thr) / P54_AEGIS_C0_THROUGHPUT if thr else None),
            "x1_spi_result_words": [
                r.get("observations", {}).get("x1_spi_result_words") for r in rs
            ] if scenario == "X1" else None,
        }
    metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
    metadata["runtime_seconds"] = round(time.monotonic() - started, 3)
    cp.json_write(run_dir / "metadata.json", metadata)
    cp.json_write(run_dir / "summary.json", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
