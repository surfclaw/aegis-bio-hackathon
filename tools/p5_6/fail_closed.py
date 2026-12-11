#!/usr/bin/env python3
"""Frozen P5.6 fail-closed recovery suite (see evidence/p5_6/fail_closed)."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "p5_4"))
import concurrent_policy as cp
from concurrent_policy import bench, model, run_v12, spi_codec

OK = model.STATUS["OK"]
BAD_MAGIC = model.STATUS["ERR_BAD_MAGIC"]
BAD_LENGTH = model.STATUS["ERR_BAD_LENGTH"]
TIMEOUT = 1_000_000
W = {
    "SPI": dict(core=1, req=1, res=3, done=27, ready=26,
                op=model.OP_SPI_XFER, proto=model.PROTO_SPI, ep=model.EP_SPI,
                pins=(24, 21, 22)),
    "UART": dict(core=0, req=0, res=2, done=17, ready=18,
                 op=model.OP_UART_XFER, proto=model.PROTO_UART, ep=model.EP_UART,
                 pins=(20,)),
}
OTHER = {"SPI": "UART", "UART": "SPI"}
PREFIX = {"SPI": "evidence/p5_6/prefix_firmware/aegis12_spi.bin",
          "UART": "evidence/p5_6/prefix_firmware/aegis12_uart.bin"}
MUTANTS = {
    "M1": PREFIX["SPI"],
    "M2": "sw/aegis12_mut_fc_consume/aegis12_mut_fc_consume.bin",
    "M3": "sw/aegis12_mut_magic_bypass/aegis12_mut_magic_bypass.bin",
    "M4": "sw/aegis12_mut_relatch/aegis12_mut_relatch.bin",
}


def hdr(worker, txn, length, magic=None, op=None):
    w = W[worker]
    return run_v12._pack_header(worker, txn, w["op"] if op is None else op,
                                w["proto"], w["ep"], length, TIMEOUT, magic=magic)


def crafted(worker, inner_worker=None, txn=1):
    """Bad-magic len-16 header whose 4 payload words form a valid request."""
    inner = hdr(inner_worker or worker, 0x77, 4)
    return (*hdr(worker, txn, 16, magic=0x44), *inner, 0xDEADBEEF)


class S:
    def __init__(self, client, rng):
        self.c, self.rng = client, rng
        self.errors, self.obs = [], {}
        self.silent, self.normals, self.allowed = [], [], []

    def err(self, msg):
        self.errors.append(msg)

    def level(self, worker, which):
        return self.c.fifo_level(W[worker][which])

    def raw(self, worker, words, enforce=True):
        cycle = self.c.cycle
        self.c.fifo_write(W[worker]["req"], words, enforce=enforce)
        return cycle

    def data(self, n):
        return bytes(self.rng.randrange(256) for _ in range(n))

    def expect_words(self, worker, expected, label):
        n = self.level(worker, "res")
        words = list(self.c.fifo_read(W[worker]["res"], n)) if n else []
        self.obs.setdefault("results", []).append(
            {"label": label, "words": [f"0x{x:08x}" for x in words]})
        if words != list(expected):
            self.err(f"{label}: result {[hex(x) for x in words]} != "
                     f"{[hex(x) for x in expected]}")
        return words

    def expect_pending(self, worker, n, label):
        got = self.level(worker, "req")
        self.obs.setdefault("pending", []).append({"label": label, "level": got})
        if got != n:
            self.err(f"{label}: request level {got} != {n}")

    def window(self, worker, start, label, end=None):
        item = {"worker": worker, "start": start, "end": end, "label": label}
        self.silent.append(item)
        return item

    def xfer(self, reqs, pre=None):
        """reqs: list of (worker, txn, length). Submit all, service, check."""
        plans, items = {}, []
        for worker, txn, length in reqs:
            tx, rx = self.data(length), self.data(length)
            item = {"worker": worker, "txn": txn, "tx": tx.hex(), "rx": rx.hex(),
                    "write": self.c.cycle, "gpio": self.c.output}
            if worker == "SPI":
                self.c.set_pin(23, spi_codec.bytes_to_bits_msb(rx)[0])
            self.c.fifo_write(W[worker]["req"],
                              (*hdr(worker, txn, length), *model.pack_payload(tx)))
            plans[worker] = {"rx": rx} if worker == "UART" else {"miso": rx}
            items.append(item)
        if pre:
            pre()
        try:
            self.c.service_transfers(plans, wait_for=list(plans))
        except run_v12.driver.DriverError as exc:
            self.err(f"service {[r[:2] for r in reqs]}: {exc}")
        for item, (worker, txn, length) in zip(items, reqs):
            rx = bytes.fromhex(item["rx"])
            self.expect_words(
                worker, [*model.pack_payload(rx), (txn << 16) | (OK << 8) | length],
                f"{worker} txn {txn}")
            self.normals.append(item)
        return items

    def recover(self, worker, label="recovery"):
        w = W[worker]
        cycle = self.c.cycle
        self.c.restart_core_and_clear(w["core"], w["req"], w["res"])
        self.c.advance(4096)
        out = self.c.output
        if self.level(worker, "req") or self.level(worker, "res"):
            self.err(f"{label}: banks not empty after recovery")
        idle = ((out >> 24) & 1, (out >> 21) & 1, (out >> 26) & 1) == (1, 0, 0) \
            if worker == "SPI" else ((out >> 20) & 1, (out >> 18) & 1) == (1, 0)
        if not idle:
            self.err(f"{label}: pins not idle after recovery (gpio 0x{out:08x})")
        self.obs.setdefault("recoveries", []).append(
            {"label": label, "worker": worker, "cycle": cycle})
        return cycle


def fault_then_recover(s, worker, words, pending, uart_n=0, extra=None):
    """Common F01-style body. Returns the silent window."""
    other = OTHER[worker]
    start = s.raw(worker, words)
    win = s.window(worker, start, "fault window")
    for i in range(uart_n):
        s.xfer([(other, 100 + i, 8)])
    if not uart_n:
        s.c.advance(100_000)
    s.expect_words(worker, [(words[1] & 0xFFFF0000) | (BAD_MAGIC << 8)], "reject")
    if extra:
        s.raw(worker, extra)
        s.c.advance(100_000)
        s.expect_words(worker, [], "after extra request in FAULT")
    s.expect_pending(worker, pending, "FAULT pending")
    win["end"] = s.c.cycle
    return win


def f01(s):
    ping = run_v12._pack_header("SPI", 9, model.OP_PING, model.PROTO_SPI,
                                model.EP_UART, 0, 0)
    fault_then_recover(s, "SPI", crafted("SPI"), 7, uart_n=2, extra=ping)
    s.recover("SPI")
    s.xfer([("SPI", 2, 8), ("UART", 110, 8)])
    s.xfer([("SPI", 3, 8), ("UART", 111, 8)])


def f02(s):
    fault_then_recover(s, "SPI", crafted("SPI", "UART"), 4)


def f03(s):
    words = (*hdr("SPI", 1, 16, magic=0x44),
             0xA5200000, 0x00550000, 0, 0xA5A5A5A5)
    fault_then_recover(s, "SPI", words, 4)


def f04(s):
    words = (*hdr("SPI", 1, 8, magic=0x44), *hdr("SPI", 2, 8, magic=0x45))
    fault_then_recover(s, "SPI", words, 3)


def f05(s):
    w0, w1, w2 = hdr("SPI", 1, 8, magic=0x44)
    start = s.raw("SPI", (w0,))
    win = s.window("SPI", start, "truncated + fault")
    s.c.advance(200_000)
    s.expect_words("SPI", [], "truncated header")
    s.raw("SPI", (w1, w2))
    s.c.advance(100_000)
    s.expect_words("SPI", [(1 << 16) | (BAD_MAGIC << 8)], "completed bad header")
    s.expect_pending("SPI", 0, "after bad header")
    win["end"] = s.c.cycle


def f06(s):
    tx = s.data(8)
    start = s.raw("SPI", (*hdr("SPI", 1, 8), model.pack_payload(tx)[0]))
    win = s.window("SPI", start, "partial payload")
    s.c.advance(200_000)
    s.expect_words("SPI", [], "partial payload")
    win["end"] = s.c.cycle
    s.recover("SPI")
    s.xfer([("SPI", 2, 8)])


def f07(s):
    s.xfer([("SPI", 1, 1)])
    s.xfer([("SPI", 2, 16)])
    for txn, length in ((3, 17), (4, 0)):
        start = s.raw("SPI", hdr("SPI", txn, length))
        win = s.window("SPI", start, f"len {length} reject")
        s.c.advance(50_000)
        s.expect_words("SPI", [(txn << 16) | (BAD_LENGTH << 8)], f"len {length}")
        win["end"] = s.c.cycle
    s.xfer([("SPI", 5, 8)])


def f08(s):
    start = s.raw("SPI", crafted("SPI"))
    win = s.window("SPI", start, "unread reject")
    s.c.advance(250_000)
    s.raw("SPI", run_v12._pack_header("SPI", 9, model.OP_PING, model.PROTO_SPI,
                                      model.EP_UART, 0, 0))
    for _ in range(5):
        s.c.advance(50_000)
        if s.level("SPI", "res") != 1:
            s.err(f"result level {s.level('SPI', 'res')} != 1 while unread")
    s.expect_pending("SPI", 7, "unread reject")
    s.expect_words("SPI", [0x00010100], "late read")
    win["end"] = s.c.cycle


def f09(s):
    filled = 0
    while filled < 16:
        before = s.level("SPI", "res")
        s.c.fifo_write(W["SPI"]["res"], (0xF1110000 + filled,), enforce=False)
        if s.level("SPI", "res") == before:
            break
        filled += 1
    s.obs["result_bank_prefill_words"] = filled
    s.obs["result_bank_prefill_level"] = s.level("SPI", "res")
    start = s.raw("SPI", crafted("SPI"))
    win = s.window("SPI", start, "saturated result bank")
    low = 8
    for _ in range(6):
        s.c.advance(50_000)
        low = min(low, s.level("SPI", "req"))
    s.obs["min_request_level_while_saturated"] = low
    if low < 4:
        s.err(f"request level fell to {low} < 4 while result bank was full")
    n = s.level("SPI", "res")
    drained = list(s.c.fifo_read(W["SPI"]["res"], n))
    s.c.advance(100_000)
    n = s.level("SPI", "res")
    drained += list(s.c.fifo_read(W["SPI"]["res"], n)) if n else []
    s.obs["drained"] = [f"0x{x:08x}" for x in drained]
    if not drained or drained[-1] != 0x00010100 or \
            drained[:-1] != [0xF1110000 + i for i in range(filled)]:
        s.err(f"drained words unexpected: {s.obs['drained']}")
    s.c.advance(100_000)
    s.expect_words("SPI", [], "after drain")
    s.expect_pending("SPI", 4, "after drain")
    win["end"] = s.c.cycle


def f10(s):
    tx = s.data(8)
    words = (*hdr("SPI", 1, 4, magic=0x44),
             *hdr("SPI", 2, 8), *model.pack_payload(tx))
    start = s.raw("SPI", words)
    win = s.window("SPI", start, "no recovery 2,000,000 fclk")
    s.c.advance(100_000)
    s.expect_words("SPI", [0x00010100], "reject")
    s.expect_pending("SPI", 5, "start")
    s.c.advance(2_000_000, step=4096)
    s.expect_words("SPI", [], "end")
    s.expect_pending("SPI", 5, "end")
    win["end"] = s.c.cycle


def f11(s):
    start = s.raw("SPI", hdr("SPI", 1, 4, magic=0x44))
    win = s.window("SPI", start, "clear-only")
    s.c.advance(100_000)
    s.expect_words("SPI", [0x00010100], "reject")
    s.c.poke("sfr_fifo_clr", 1 << W["SPI"]["req"])
    s.raw("SPI", (*hdr("SPI", 2, 8), *model.pack_payload(s.data(8))))
    s.c.advance(600_000, step=4096)
    s.expect_words("SPI", [], "after clear-only")
    s.expect_pending("SPI", 5, "after clear-only")
    win["end"] = s.c.cycle


def f12(s):
    for rnd in range(3):
        base = 10 * (rnd + 1)
        fault_then_recover(s, "SPI", crafted("SPI", txn=base), 4)
        s.recover("SPI", f"round {rnd}")
        s.xfer([("SPI", base + 1, 8)])
        s.xfer([("SPI", base + 2, 8)])


def f13(s):
    for idx, phase in enumerate(("uart_tx", "uart_rx", "uart_idle")):
        base = 20 * (idx + 1)
        fault_then_recover(s, "SPI", crafted("SPI", txn=base), 4)

        def pre(phase=phase):
            if phase == "uart_tx":
                s.c.advance(20_000)
                if (s.c.output >> 18) & 1:
                    s.err("uart_tx phase: READY already high")
            elif phase == "uart_rx":
                if not s.c.wait_pin(18, 1):
                    s.err("uart_rx phase: READY never high")
            s.recover("SPI", phase) if phase != "uart_idle" else None
        if phase == "uart_idle":
            s.recover("SPI", phase)
            s.xfer([("UART", base + 1, 8)])
        else:
            # recovery advances 4096 fclk; UART RX is driven only after it,
            # so the request uses the default 1,000,000-quanta RX timeout.
            s.xfer([("UART", base + 1, 8)], pre=pre)
        s.xfer([("SPI", base + 2, 8), ("UART", base + 3, 8)])


def f14(s):
    start = s.raw("UART", crafted("UART"))
    win = s.window("UART", start, "UART fault window")
    s.xfer([("SPI", 100, 8)])
    s.expect_words("UART", [0x00010100], "UART reject")
    s.expect_pending("UART", 4, "UART FAULT pending")
    win["end"] = s.c.cycle

    def pre():
        if not s.c.wait_pin(26, 1):
            s.err("SPI READY never high")
        if (s.c.output >> 24) & 1:
            s.err("SPI CS not low at UART recovery")
        s.obs["uart_recovery_during_spi_cycle"] = s.c.cycle
        w = W["UART"]
        s.c.restart_core_and_clear(w["core"], w["req"], w["res"])
    s.xfer([("SPI", 101, 16)], pre=pre)
    s.c.advance(4096)
    if s.level("UART", "req") or s.level("UART", "res"):
        s.err("UART banks not empty after recovery")
    s.xfer([("UART", 2, 8), ("SPI", 102, 8)])
    s.xfer([("UART", 3, 8)])


def f15(s):
    tx = s.data(16)
    start = s.raw("SPI", (*hdr("SPI", 1, 16), *model.pack_payload(tx)))
    if not s.c.wait_pin(26, 1):
        s.err("SPI READY never high")
    s.c.advance(20_000)
    if (s.c.output >> 24) & 1:
        s.err("SPI CS not low mid-transfer")
    cycle = s.recover("SPI", "mid-transfer")
    s.allowed.append({"start": start, "end": cycle + 4096,
                      "label": "aborted accepted transfer"})
    win = s.window("SPI", cycle + 4096, "after mid-transfer restart")
    s.c.advance(100_000)
    s.expect_words("SPI", [], "stale completion check")
    win["end"] = s.c.cycle
    s.xfer([("SPI", 2, 8)])


def f16(s):
    start = s.raw("SPI", crafted("SPI"))
    win = s.window("SPI", start, "prefix crafted")
    s.c.advance(300_000)
    s.expect_words("SPI", [0x00010100], "prefix reject only")
    win["end"] = s.c.cycle


def f17(s):
    start = s.raw("UART", crafted("UART"))
    win = s.window("UART", start, "prefix UART crafted")
    s.c.advance(300_000)
    s.expect_words("UART", [0x00010100], "prefix UART reject only")
    win["end"] = s.c.cycle


def m5(s, clear_result=False):
    start = s.raw("SPI", crafted("SPI"))
    s.c.advance(100_000)
    w = W["SPI"]
    s.c.restart_core(w["core"])
    s.c.poke("sfr_fifo_clr", (1 << w["req"]) | ((1 << w["res"]) if clear_result else 0))
    s.c.advance(4096)
    if s.level("SPI", "req") or s.level("SPI", "res"):
        s.err("banks not empty after recovery")
    s.xfer([("SPI", 2, 8)])


SCENARIOS = {
    "F01": f01, "F02": f02, "F03": f03, "F04": f04, "F05": f05, "F06": f06,
    "F07": f07, "F08": f08, "F09": f09, "F10": f10, "F11": f11, "F12": f12,
    "F13": f13, "F14": f14, "F15": f15, "F16": f16, "F17": f17,
    "M5_control": lambda s: m5(s, True), "M5": lambda s: m5(s, False),
}
BINS = {"F16": {"SPI": PREFIX["SPI"]}, "F17": {"UART": PREFIX["UART"]}}


def run_scenario(run_dir, name, fn, bins=None, seed_index=0):
    test_dir = run_dir / name
    test_dir.mkdir(parents=True, exist_ok=False)
    config = bench.make_config(test_dir, ("UART", "SPI"), None, cp.MONITOR_PINS)
    cfg = json.loads(config.read_text())
    for command in cfg["commands"]:
        if command["cmd"] == "load":
            worker = "UART" if command["core"] == 0 else "SPI"
            if bins and worker in bins:
                command["bin"] = bins[worker]
    config.write_text(json.dumps(cfg, indent=2) + "\n")
    started = time.monotonic()
    state = None
    sim_error = None
    try:
        with run_v12.SimSession(test_dir, config) as client:
            state = S(client, random.Random(0xC600 + seed_index))
            client.set_pin(19, True)
            client.advance(4096)
            fn(state)
            state.obs["end_cycle"] = client.cycle
    except Exception:
        sim_error = traceback.format_exc()
    errors = list(state.errors) if state else []
    if sim_error:
        errors.append("simulation raised: " + sim_error.strip().splitlines()[-1])
    edges, _, mon_err = cp.read_monitor_edges(test_dir / "simulator.log")
    if mon_err:
        errors.append(mon_err)
    windows, normals = [], []
    if state:
        for win in state.silent:
            end = win["end"] if win["end"] is not None else state.obs.get("end_cycle", 0)
            counts = {pin: sum(win["start"] <= c < end for c, _, _ in edges.get(pin, []))
                      for pin in W[win["worker"]]["pins"]}
            done = sum(win["start"] <= c < end and (o, n) == (0, 1)
                       for c, o, n in edges.get(W[win["worker"]]["done"], []))
            windows.append({**win, "end": end, "edges": counts, "done_rises": done})
            if any(counts.values()):
                errors.append(f"{win['label']}: pin edges {counts}")
        for item in state.normals:
            w = W[item["worker"]]
            rises = [c for c, o, n in edges.get(w["done"], [])
                     if (o, n) == (0, 1) and c > item["write"]]
            if not rises:
                errors.append(f"{item['worker']} txn {item['txn']}: no DONE rise")
                continue
            item["done"] = rises[0]
            item["latency_fclk"] = rises[0] - item["write"]
            tx = bytes.fromhex(item["tx"])
            if item["worker"] == "UART":
                dec = cp.decode_uart(
                    cp.events_between(edges.get(20, []), item["write"], rises[0]), tx)
            else:
                dec = cp.decode_spi(
                    cp.events_between(edges.get(21, []), item["write"], rises[0]),
                    cp.events_between(edges.get(22, []), item["write"], rises[0]),
                    item["gpio"], item["write"], tx)
            errors.extend(f"{item['worker']} txn {item['txn']}: {e}"
                          for e in dec["errors"])
            normals.append({k: item[k] for k in
                            ("worker", "txn", "tx", "write", "done", "latency_fclk")})
        cs_falls = [c for c, o, n in edges.get(24, []) if (o, n) == (1, 0)]
        spi_writes = [i["write"] for i in state.normals if i["worker"] == "SPI"]
        spans = [(i["write"], i.get("done", i["write"])) for i in state.normals
                 if i["worker"] == "SPI"]
        spans += [(a["start"], a["end"]) for a in state.allowed]
        unauthorized = [c for c in cs_falls
                        if not any(a < c <= b for a, b in spans)]
    else:
        unauthorized, spi_writes = [], []
    result = {
        "scenario": name, "bins": bins or {}, "seed": f"0x{0xC600 + seed_index:04x}",
        "observations": state.obs if state else {},
        "windows": windows, "normals": normals,
        "unauthorized_spi_cs_falls": unauthorized,
        "simulation_error": sim_error, "validation_errors": errors,
        "verdict": "PASS" if not errors else "FAIL",
        "runtime_seconds": round(time.monotonic() - started, 3),
    }
    cp.json_write(test_dir / "result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    run_dir = args.run_dir if args.run_dir.is_absolute() else ROOT / args.run_dir
    run_dir.mkdir(parents=True, exist_ok=False)
    frozen = ROOT / "evidence/p5_6/fail_closed/EXPERIMENT_FROZEN.md"
    (run_dir / "EXPERIMENT_FROZEN.md").write_bytes(frozen.read_bytes())
    bins = {m: f"sw/{m}/{m}.bin" for m in ("aegis12_uart", "aegis12_spi")}
    bins.update({f"prefix_{k}": v for k, v in PREFIX.items()})
    bins.update(MUTANTS)
    meta = {
        "repo_head": (cp.command_output("git", "-C", str(ROOT), "rev-parse", "HEAD")
                      if (ROOT / ".git").exists() else "no-git-checkout"),
        "simulator_image_id": cp.command_output(
            "docker", "image", "inspect", "-f", "{{.Id}}", "bio-sim:aegis-p5"),
        "binary_sha256": {k: cp.sha256(ROOT / v) for k, v in bins.items()},
        "source_sha256": {m: cp.sha256(ROOT / f"sw/{m}/main.c")
                          for m in ("aegis12_uart", "aegis12_spi")},
        "frozen_sha256": cp.sha256(frozen), "runner_sha256": cp.sha256(Path(__file__)),
        "started_utc": datetime.now(timezone.utc).isoformat(),
    }
    started = time.monotonic()
    jobs = [(name, fn, BINS.get(name)) for name, fn in SCENARIOS.items()]
    for mutant, binary in MUTANTS.items():
        for base in ("F01", "F10"):
            jobs.append((f"{mutant}_{base}", SCENARIOS[base], {"SPI": binary}))
    names = list(SCENARIOS)
    summary = {}
    for name, fn, job_bins in jobs:
        if args.only and name not in args.only:
            continue
        base = name.split("_")[-1] if name[0] == "M" and "_F" in name else name
        index = names.index(base) if base in names else 99
        r = run_scenario(run_dir, name, fn, job_bins, index)
        summary[name] = {"verdict": r["verdict"],
                         "errors": r["validation_errors"][:4],
                         "unauthorized_spi_cs_falls": len(r["unauthorized_spi_cs_falls"]),
                         "windows": [(w["label"], w["edges"]) for w in r["windows"]]}
        print(f"{name} {r['verdict']} errors={len(r['validation_errors'])} "
              f"unauth_cs={len(r['unauthorized_spi_cs_falls'])}", flush=True)
    meta["runtime_seconds"] = round(time.monotonic() - started, 3)
    cp.json_write(run_dir / "metadata.json", meta)
    cp.json_write(run_dir / "summary.json", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
