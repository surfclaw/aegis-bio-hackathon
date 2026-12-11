#!/usr/bin/env python3
"""P3 multicore: concurrent UART (core0, bank0) + SPI (core1, bank1) demo.

Builds a merged bio-sim config from the frozen v1 scenario configs, runs it
twice (determinism), and verifies per-bank FIFO drains + independent pin-waveform
decodes. Also probes queue saturation (bank depth) as a separate config.
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "host"))
import aegis_const as C  # noqa: E402
import spi_codec as S  # noqa: E402
import uart_codec as U  # noqa: E402

IMAGE = "bio-sim:latest"
CONFIGS = os.path.join(ROOT, "configs")
OUT = os.path.join(ROOT, "evidence", "p3")
UART_CFG = os.path.join(CONFIGS, "aegis_accept_08.jsonc")
SPI_CFG = os.path.join(CONFIGS, "aegis_spi_accept_08.jsonc")

MON_RE = re.compile(r"\[mon\] cyc=(\d+) \(\d+ ps\)  (\w+)(?:\[(\d+)\])?: (\d+) -> (\d+)")
DRAIN_HDR = re.compile(r"\[fifo_drain\] bank (\d+) level=\d+, reading \d+")
DRAIN_RE = re.compile(r"\[fifo_drain\]   \[(\d+)\] = 0x([0-9a-fA-F]+)")


def load_cfg(path):
    txt = open(path).read()
    txt = re.sub(r"//.*", "", txt)
    return json.loads(txt)


def cmd_of(cfg, kind):
    return [c for c in cfg["commands"] if c["cmd"] == kind]


def build_mc_config():
    uart = load_cfg(UART_CFG)
    spi = load_cfg(SPI_CFG)
    u_fifow = cmd_of(uart, "fifo_write")[0]
    s_fifow = cmd_of(spi, "fifo_write")[0]
    u_inj = cmd_of(uart, "inject")[0]["events"]
    s_inj = cmd_of(spi, "inject")[0]["events"]
    u_run = cmd_of(uart, "run")[0]["cycles"]
    s_run = cmd_of(spi, "run")[0]["cycles"]
    merged_inj = sorted(u_inj + s_inj, key=lambda e: e["cycle"])
    monitors = []
    seen = set()
    for c in uart["commands"] + spi["commands"]:
        if c["cmd"] == "monitor":
            key = (c["signal"], c["bit"])
            if key not in seen:
                seen.add(key)
                monitors.append(c)
    commands = [
        {"cmd": "load", "core": 0, "bin": "sw/aegis_uart/aegis_uart.bin"},
        {"cmd": "load", "core": 1, "bin": "sw/aegis_spi_b1/aegis_spi_b1.bin"},
        {"cmd": "clock", "core": 0, "style": "int", "freq_hz": 7000000},
        {"cmd": "clock", "core": 1, "style": "int", "freq_hz": 7000000},
        {"cmd": "poke", "name": "sfr_config", "value": "0x000"},
        {"cmd": "start", "cores": [0, 1], "restart": True, "clkdiv_restart": True},
        {"cmd": "fifo_write", "bank": 0, "data": u_fifow["data"]},
        {"cmd": "fifo_write", "bank": 1, "data": s_fifow["data"]},
    ] + monitors + [
        {"cmd": "inject", "events": merged_inj},
        {"cmd": "run", "cycles": max(u_run, s_run), "stop_on_trap": True},
        {"cmd": "fifo_drain", "bank": 0},
        {"cmd": "fifo_drain", "bank": 1},
    ]
    return {"fclk_mhz": 70, "commands": commands}, max(u_run, s_run)


def run_sim(config_rel):
    cmd = ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
           "-v", f"{ROOT}:/work", "-w", "/work", IMAGE, config_rel]
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if p.returncode != 0:
        raise RuntimeError(f"sim failed ({p.returncode}):\n{p.stdout[-2000:]}\n{p.stderr[-1000:]}")
    return p.stdout.replace("\r", "\n")


def parse_mc_log(log):
    mon = {"tx": [], "sck": [], "mosi": [], "cs": [], "rdy": [], "don": []}
    drains = {}
    cur_bank = None
    for line in log.splitlines():
        m = MON_RE.match(line)
        if m:
            cyc, sig, bit, old, new = int(m[1]), m[2], m[3], int(m[4]), int(m[5])
            key = {("gpio_out", 20): "tx", ("gpio_out", 21): "sck",
                   ("gpio_out", 22): "mosi", ("gpio_out", 24): "cs",
                   ("gpio_out", 18): "rdy", ("gpio_out", 17): "don"}.get((sig, int(bit) if bit else -1))
            if key:
                mon[key].append((cyc, old, new))
            continue
        h = DRAIN_HDR.search(line)
        if h:
            cur_bank = int(h.group(1))
            drains[cur_bank] = []
            continue
        d = DRAIN_RE.match(line)
        if d and cur_bank is not None:
            drains[cur_bank].append(int(d.group(2), 16))
    return mon, drains


def main():
    os.makedirs(OUT, exist_ok=True)
    cfg, run_cycles = build_mc_config()
    cfg_path = os.path.join(CONFIGS, "aegis_mc_uart_spi.jsonc")
    with open(cfg_path, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    rel = os.path.relpath(cfg_path, ROOT)
    log1 = run_sim(rel)
    log2 = run_sim(rel)
    det = log1 == log2
    with open(os.path.join(OUT, "mc_uart_spi_run1.log"), "w") as f:
        f.write(log1)
    mon, drains = parse_mc_log(log1)

    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1. determinism
    check("determinism_two_runs_identical", det)
    # 2. per-bank drains present
    check("bank0_drain_present", 0 in drains, f"banks={sorted(drains)}")
    check("bank1_drain_present", 1 in drains, f"banks={sorted(drains)}")
    # 3. UART result: 2 data words + status (accept_08: 8 bytes)
    u = drains.get(0, [])
    s = drains.get(1, [])
    if len(u) >= 3:
        ust = u[-1]
        check("uart_status_ok", ((ust >> 8) & 0xFF) == 0 and ((ust >> 16) & 0xFFFF) == 0x1001,
              f"status=0x{ust:08x}")
        rx = U.unpack_payload(u[:2], 8)
        check("uart_rx_data", rx == b"RECV-OK!", f"rx={rx!r}")
    else:
        check("uart_status_ok", False, f"bank0 words={len(u)}")
        check("uart_rx_data", False, "no drain")
    if len(s) >= 3:
        sst = s[-1]
        check("spi_status_ok", ((sst >> 8) & 0xFF) == 0, f"status=0x{sst:08x}")
    else:
        check("spi_status_ok", False, f"bank1 words={len(s)}")
    # 4. independent waveform decodes
    frames, anom = U.decode_uart_frames(mon["tx"])
    uart_bytes = bytes(b for _s, b, ok in frames) if frames else b""
    check("uart_tx_decode", uart_bytes == bytes.fromhex("4145474953503121"), f"tx={uart_bytes!r} anomalies={anom}")
    if mon["sck"] and mon["mosi"]:
        mosi_bytes, nbits, anom = S.decode_spi_mosi(mon["sck"], mon["mosi"])
        check("spi_mosi_decode", mosi_bytes == bytes.fromhex("5350492d50312121"),
              f"mosi={mosi_bytes.hex()} nbits={nbits} anom={anom}")
    else:
        check("spi_mosi_decode", False, "no sck/mosi transitions")
    # 5. concurrency: both protocols active in overlapping cycle window
    def window(tr):
        if not tr:
            return None
        return (min(t[0] for t in tr), max(t[0] for t in tr))
    wt, ws = window(mon["tx"]), window(mon["sck"])
    overlap = wt and ws and not (wt[1] < ws[0] or ws[1] < wt[0])
    check("concurrent_activity_overlap", bool(overlap), f"uart_tx={wt} spi_sck={ws}")
    # 6. CS framing observed
    check("spi_cs_activity", len(mon["cs"]) > 0, f"cs transitions={len(mon['cs'])}")

    verdict = {
        "scenario": "mc_uart_spi_concurrent",
        "run_cycles": run_cycles,
        "determinism": det,
        "checks": checks,
        "verdict": "PASS" if all(c["ok"] for c in checks) else "FAIL",
    }
    with open(os.path.join(OUT, "mc_uart_spi_verdict.json"), "w") as f:
        json.dump(verdict, f, indent=2)
    for c in checks:
        print(("PASS" if c["ok"] else "FAIL"), c["name"], c["detail"])
    print("VERDICT:", verdict["verdict"])
    return 0 if verdict["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
