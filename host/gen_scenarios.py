#!/usr/bin/env python3
"""AEGIS-BIO P1 scenario orchestrator.

Phases (all deterministic, all re-run by `make demo`):
  calibrate : run RX scenarios without injects to measure READY rise cycle R
  freeze    : bake R+margin RX start edges into final configs + expectations
  run       : execute every scenario twice, diff for determinism
  verify    : independent decode + status/FIFO/policy checks per scenario

Usage: python3 host/gen_scenarios.py all|calibrate|freeze|verify [name]
"""
import json
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import aegis_const as C  # noqa: E402
import uart_codec as U   # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIGS = ROOT / "configs"
SCEN_DIR = ROOT / "host" / "scenarios"
EVID = ROOT / "evidence" / "p1"
IMAGE = "bio-sim:latest"
FW_BIN = "sw/aegis_uart/aegis_uart.bin"

PIN = {"tx": C.PIN_UART_TX, "rx": C.PIN_UART_RX, "rdy": C.PIN_READY, "don": C.PIN_DONE}
RX_MARGIN = 5000          # fclk cycles from READY rise to RX start edge
CAL_RUN = 140000          # cycles for calibration runs (covers TX + READY)
NO_RX_RUN = 80000         # cycles for header-only scenarios
TAIL_SLACK = 90000        # cycles after RX frame end

MON_RE = re.compile(r"\[mon\] cyc=(\d+) \(\d+ ps\)  (\w+)(?:\[(\d+)\])?: (\d+) -> (\d+)")
DRAIN_RE = re.compile(r"\[fifo_drain\]   \[(\d+)\] = 0x([0-9a-fA-F]+)")
READY_RE = re.compile(r"\[mon\] cyc=(\d+) \(\d+ ps\)  gpio_out\[18\]: 0 -> 1")


def scenario_table():
    return [
        dict(name="accept_08", kind="xfer", txn_id=0x1001, magic=0xA5, proto=C.PROTO_UART,
             endpoint=C.ENDPOINT, op=C.OP_UART_XFER, payload=b"AEGISP1!", rx=b"RECV-OK!",
             expect_status=C.ST_OK, expect_done=8, expect_rx=b"RECV-OK!"),
        dict(name="boundary_16", kind="xfer", txn_id=0x1002, magic=0xA5, proto=C.PROTO_UART,
             endpoint=C.ENDPOINT, op=C.OP_UART_XFER, payload=b"0123456789ABCDEF",
             rx=b"FEDCBA9876543210", expect_status=C.ST_OK, expect_done=16,
             expect_rx=b"FEDCBA9876543210"),
        dict(name="reject_magic", kind="reject", txn_id=0x2001, magic=0xA4, proto=C.PROTO_UART,
             endpoint=C.ENDPOINT, op=C.OP_UART_XFER, payload=b"NOPE",
             expect_status=C.ST_ERR_BAD_MAGIC, expect_done=0, expect_rx=None),
        dict(name="reject_len17", kind="reject", txn_id=0x2002, magic=0xA5, proto=C.PROTO_UART,
             endpoint=C.ENDPOINT, op=C.OP_UART_XFER, payload=b"X" * 17,
             expect_status=C.ST_ERR_BAD_LENGTH, expect_done=0, expect_rx=None),
        dict(name="err_framing", kind="xfer_badstop", txn_id=0x3001, magic=0xA5, proto=C.PROTO_UART,
             endpoint=C.ENDPOINT, op=C.OP_UART_XFER, payload=b"ABCD", rx=b"GOOD",
             bad_index=3, expect_status=C.ST_ERR_FRAMING, expect_done=3,
             expect_rx=b"GOO\x00"),
        dict(name="ping", kind="ping", txn_id=0x4001, magic=0xA5, proto=C.PROTO_UART,
             endpoint=C.ENDPOINT, op=C.OP_PING, payload=b"",
             expect_status=C.ST_OK, expect_done=0, expect_rx=None),
        dict(name="rx_timeout", kind="xfer_rx_timeout", txn_id=0x5001, magic=0xA5,
             proto=C.PROTO_UART, endpoint=C.ENDPOINT, op=C.OP_UART_XFER,
             payload=b"ABCD", rx=b"", timeout_override=2000,
             expect_status=C.ST_ERR_RX_TIMEOUT, expect_done=0, expect_rx=None),
    ]


def header_words(scn):
    w0 = U.header_word0(scn["op"], scn["proto"], scn["endpoint"], magic=scn["magic"])
    length = 0 if scn["kind"] in ("ping", "reject") else len(scn["payload"])
    w1 = U.header_word1(scn["txn_id"], length)
    w2 = scn.get("timeout_override", C.MAX_TIMEOUT_QUANTA)
    return [w0, w1, w2]


def payload_words(scn):
    if scn["kind"] in ("reject", "ping"):
        return []  # spec: rejected/ping headers carry no payload
    return U.pack_payload(scn["payload"])


def fifo_write_cmd(scn):
    return {"cmd": "fifo_write", "bank": 0, "data": header_words(scn) + payload_words(scn)}


def rx_events(scn, start_cycle):
    events = [{"cycle": 0, "pin": PIN["rx"], "value": 1}]  # establish idle-high
    if scn["kind"] == "xfer":
        raw = U.uart_tx_events(scn["rx"], start_cycle)
    elif scn["kind"] == "xfer_badstop":
        raw = U.uart_tx_events_bad_stop(scn["rx"], scn["bad_index"], start_cycle)
    else:
        raw = []
    events += [{"cycle": cyc, "pin": PIN["rx"], "value": lvl} for cyc, lvl in raw]
    return events


def base_commands(scn, inject_events=None, run_cycles=NO_RX_RUN):
    cmds = [
        {"cmd": "load", "core": 0, "bin": FW_BIN},
        {"cmd": "clock", "core": 0, "style": "int", "freq_hz": C.CORE_HZ},
        {"cmd": "poke", "name": "sfr_config", "value": "0x000"},
        {"cmd": "start", "cores": [0], "restart": True, "clkdiv_restart": True},
        fifo_write_cmd(scn),  # after start: start resets the BDMA FIFO (nec_rx pattern)
    ]
    monitors = [
        {"cmd": "monitor", "signal": "gpio_out", "bit": PIN["tx"]},
        {"cmd": "monitor", "signal": "gpio_out", "bit": PIN["rdy"]},
        {"cmd": "monitor", "signal": "gpio_out", "bit": PIN["don"]},
        {"cmd": "monitor", "signal": "gpio_in", "bit": PIN["rx"]},
    ]
    cmds += monitors
    if inject_events is not None:
        cmds.append({"cmd": "inject", "events": inject_events})
    cmds += [
        {"cmd": "run", "cycles": run_cycles, "stop_on_trap": True},
        {"cmd": "fifo_drain", "bank": 0},
    ]
    return cmds


def write_config(path, fclk_mhz, commands):
    cfg = {"fclk_mhz": fclk_mhz, "commands": commands}
    path.write_text(json.dumps(cfg, indent=2) + "\n")


def run_sim(config_rel):
    cmd = ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
           "-v", f"{ROOT}:/work", "-w", "/work", IMAGE, config_rel]
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if p.returncode != 0:
        raise RuntimeError(f"sim failed ({p.returncode}) for {config_rel}:\n{p.stdout}\n{p.stderr}")
    return p.stdout


def parse_log(log):
    mon = {"tx": [], "rdy": [], "don": [], "rx": []}
    drain = []
    for line in log.splitlines():
        m = MON_RE.match(line)
        if m:
            cyc, sig, bit, old, new = int(m[1]), m[2], m[3], int(m[4]), int(m[5])
            key = {"gpio_out": {18: "rdy", 20: "tx", 17: "don"}, "gpio_in": {19: "rx"}}.get(sig, {}).get(int(bit) if bit else -1)
            if key:
                mon[key].append((cyc, old, new))
            continue
        d = DRAIN_RE.match(line)
        if d:
            drain.append(int(d[2], 16))
    return mon, drain


def calibrate(scn):
    """Measure READY rise cycle for an RX scenario (no injects)."""
    name = f"cal_{scn['name']}"
    cmds = base_commands(scn, inject_events=None, run_cycles=CAL_RUN)
    write_config(CONFIGS / f"aegis_{name}.jsonc", C.FCLK_MHZ, cmds)
    log = run_sim(f"configs/aegis_{name}.jsonc")
    m = READY_RE.search(log)
    if not m:
        raise RuntimeError(f"calibration failed for {scn['name']}: READY never rose\n{log}")
    return int(m[1])


def freeze(scn, ready_cycle):
    rx_start = ready_cycle + RX_MARGIN
    if scn["kind"] in ("reject", "ping"):
        events = None
        run_cycles = NO_RX_RUN
    elif scn["kind"] == "xfer_rx_timeout":
        events = [{"cycle": 0, "pin": PIN["rx"], "value": 1}]  # idle high, no data
        run_cycles = NO_RX_RUN
    else:
        cells = 10 * len(scn["rx"]) + (2 if scn["kind"] == "xfer_badstop" else 0)
        events = rx_events(scn, rx_start)
        run_cycles = rx_start + cells * U.BIT + TAIL_SLACK
    cmds = base_commands(scn, inject_events=events, run_cycles=run_cycles)
    write_config(CONFIGS / f"aegis_{scn['name']}.jsonc", C.FCLK_MHZ, cmds)
    expected = {k: (v.hex() if isinstance(v, bytes) else v) for k, v in scn.items()}
    expected["ready_cycle"] = ready_cycle
    expected["rx_start"] = rx_start if events else None
    expected["fifo_words"] = len(header_words(scn)) + len(payload_words(scn))
    expected["result_words"] = (0 if scn["kind"] in ("reject", "ping")
                                else (len(scn["payload"]) + 3) // 4) + 1
    SCEN_DIR.mkdir(parents=True, exist_ok=True)
    (SCEN_DIR / f"{scn['name']}.expected.json").write_text(json.dumps(expected, indent=2) + "\n")
    return expected


def verify(scn, log):
    """Independent verification of one run log against scenario expectations."""
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    mon, drain = parse_log(log)
    if "payload" in scn and isinstance(scn["payload"], str):
        scn = dict(scn)
        scn["payload"] = bytes.fromhex(scn["payload"])
        if scn.get("expect_rx") is not None:
            scn["expect_rx"] = bytes.fromhex(scn["expect_rx"])
        if scn.get("rx") is not None:
            scn["rx"] = bytes.fromhex(scn["rx"])

    # 1. status/data words from FIFO drain
    exp_result = scn["result_words"]
    check("fifo_drain_count", len(drain) == exp_result,
          f"got {len(drain)} words, expected {exp_result}")
    status = None
    data_bytes = b""
    if drain:
        status = drain[-1]
        tid = (status >> 16) & 0xFFFF
        code = (status >> 8) & 0xFF
        done = status & 0xFF
        check("status_txn_id", tid == (scn["txn_id"] & 0xFFFF), f"txn_id=0x{tid:04x}")
        check("status_code", code == scn["expect_status"], f"code={code} expected {scn['expect_status']}")
        check("bytes_done", done == scn["expect_done"], f"done={done} expected {scn['expect_done']}")
        if scn["kind"] in ("xfer", "xfer_badstop"):
            npay = (len(scn["payload"]) + 3) // 4
            data_bytes = U.unpack_payload(drain[:npay], len(scn["payload"]))
            check("rx_data", data_bytes == scn["expect_rx"],
                  f"rx={data_bytes!r} expected {scn['expect_rx']!r}")

    # 2. independent UART decode of TX waveform
    frames, anomalies = U.decode_uart_frames(mon["tx"])
    if scn["kind"] in ("xfer", "xfer_badstop", "xfer_rx_timeout"):
        tx_bytes = bytes(b for _s, b, ok in frames)
        check("tx_decode_bytes", tx_bytes == scn["payload"],
              f"tx={tx_bytes!r} expected {scn['payload']!r}")
        check("tx_frames_clean", all(ok for _s, _b, ok in frames) and not anomalies,
              f"frames={len(frames)} anomalies={anomalies}")
        # READY/DONE handshake
        rdy_rise = [c for c, o, n in mon["rdy"] if o == 0 and n == 1]
        rdy_fall = [c for c, o, n in mon["rdy"] if o == 1 and n == 0]
        check("ready_pulse", len(rdy_rise) == 1 and len(rdy_fall) == 1
              and rdy_rise[0] < rdy_fall[0], f"rise={rdy_rise} fall={rdy_fall}")
        don_rise = [c for c, o, n in mon["don"] if o == 0 and n == 1]
        check("done_single_rise", len(don_rise) == 1, f"done_rise={don_rise}")
    else:
        check("tx_silent", len(frames) == 0, f"frames={frames} anomalies={anomalies}")
        rdy_any = [c for c, o, n in mon["rdy"]]
        check("ready_silent", len(rdy_any) == 0, f"rdy transitions={rdy_any}")
        don_rise = [c for c, o, n in mon["don"] if o == 0 and n == 1]
        check("done_single_rise", len(don_rise) == 1, f"done_rise={don_rise}")

    passed = all(ok for _n, ok, _d in checks)
    return {"scenario": scn["name"], "pass": passed,
            "checks": [{"name": n, "pass": ok, "detail": d} for n, ok, d in checks]}


def run_scenario_twice(scn):
    cfg = f"configs/aegis_{scn['name']}.jsonc"
    log1 = run_sim(cfg)
    log2 = run_sim(cfg)
    d = EVID / scn["name"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "run1.log").write_text(log1)
    (d / "run2.log").write_text(log2)
    deterministic = log1 == log2
    # verify against run1 (identical to run2 when deterministic)
    scn_full = json.loads((SCEN_DIR / f"{scn['name']}.expected.json").read_text())
    verdict = verify(scn_full, log1)
    verdict["deterministic_double_run"] = deterministic
    if not deterministic:
        verdict["pass"] = False
        verdict["checks"].append({"name": "determinism", "pass": False,
                                  "detail": "run1.log != run2.log"})
    (d / "verdict.json").write_text(json.dumps(verdict, indent=2) + "\n")
    return verdict


def all_main():
    fw = ROOT / FW_BIN
    if not fw.exists():
        sys.exit(f"error: firmware missing ({FW_BIN}); run `make fw` first")
    SCEN_DIR.mkdir(parents=True, exist_ok=True)
    frozen = {}
    for scn in scenario_table():
        if scn["kind"] in ("xfer", "xfer_badstop"):
            r = calibrate(scn)
            print(f"[calibrate] {scn['name']}: READY rise at cycle {r}")
        else:
            r = None
        frozen[scn["name"]] = freeze(scn, r) if r is not None else freeze(scn, 0)

    results = []
    for scn in scenario_table():
        v = run_scenario_twice(scn)
        results.append(v)
        mark = "PASS" if v["pass"] else "FAIL"
        print(f"[{mark}] {scn['name']}")
        for c in v["checks"]:
            if not c["pass"]:
                print(f"    FAIL {c['name']}: {c['detail']}")
    n_pass = sum(1 for v in results if v["pass"])
    print(f"\nP1 scenarios: {n_pass}/{len(results)} PASS")
    sys.exit(0 if n_pass == len(results) else 1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "all":
        all_main()
    else:
        sys.exit(f"unknown command {cmd!r}; use 'all'")
