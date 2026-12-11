#!/usr/bin/env python3
"""AEGIS-BIO P2 scenario orchestrator — SPI protocol end-to-end.

Mirrors host/gen_scenarios.py phases (calibrate -> freeze -> run x2 -> verify)
but for SPI0 master (mode 0, MSB-first, full-duplex). MISO is driven by the
host as an SPI slave whose bit timing is derived from a CALIBRATION run's
measured SCK edges (firmware is deterministic, so edges reproduce exactly).

Usage: python3 host/gen_spi_scenarios.py all
"""
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import aegis_const as C  # noqa: E402
import uart_codec as U   # noqa: E402  (transaction word formats are protocol-agnostic)
import spi_codec as S    # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIGS = ROOT / "configs"
SCEN_DIR = ROOT / "host" / "scenarios"
EVID = ROOT / "evidence" / "p2"
IMAGE = "bio-sim:latest"
FW_BIN = "sw/aegis_spi/aegis_spi.bin"

PIN = {"sck": C.PIN_SPI_SCK, "mosi": C.PIN_SPI_MOSI, "miso": C.PIN_SPI_MISO,
       "cs": C.PIN_SPI_CS, "rdy": C.PIN_READY, "don": C.PIN_DONE}
CAL_RUN = 400000          # calibration: cover full SPI transfer + drain
TAIL_SLACK = 60000

MON_RE = re.compile(r"\[mon\] cyc=(\d+) \(\d+ ps\)  (\w+)(?:\[(\d+)\])?: (\d+) -> (\d+)")


def scenario_table():
    return [
        dict(name="spi_accept_08", kind="xfer", txn_id=0x1101, magic=0xA5,
             proto=C.PROTO_SPI, endpoint=C.ENDPOINT_SPI, op=C.OP_SPI_XFER,
             payload=b"SPI-P1!!", rx=b"SPI-OK!!",
             expect_status=C.ST_OK, expect_done=8, expect_rx=b"SPI-OK!!"),
        dict(name="spi_boundary_16", kind="xfer", txn_id=0x1102, magic=0xA5,
             proto=C.PROTO_SPI, endpoint=C.ENDPOINT_SPI, op=C.OP_SPI_XFER,
             payload=b"0123456789ABCDEF", rx=b"FEDCBA9876543210",
             expect_status=C.ST_OK, expect_done=16, expect_rx=b"FEDCBA9876543210"),
        dict(name="spi_reject_proto", kind="reject", txn_id=0x2101, magic=0xA5,
             proto=C.PROTO_UART, endpoint=C.ENDPOINT_SPI, op=C.OP_SPI_XFER,
             payload=b"", length_override=8,  # proto is the ONLY deviation
             expect_status=C.ST_ERR_BAD_PROTOCOL, expect_done=0,
             expect_rx=None),
        dict(name="spi_reject_magic", kind="reject", txn_id=0x2102, magic=0xA4,
             proto=C.PROTO_SPI, endpoint=C.ENDPOINT_SPI, op=C.OP_SPI_XFER,
             payload=b"", expect_status=C.ST_ERR_BAD_MAGIC, expect_done=0,
             expect_rx=None),
        dict(name="spi_reject_len17", kind="reject", txn_id=0x2103, magic=0xA5,
             proto=C.PROTO_SPI, endpoint=C.ENDPOINT_SPI, op=C.OP_SPI_XFER,
             payload=b"", length_override=17,
             expect_status=C.ST_ERR_BAD_LENGTH, expect_done=0, expect_rx=None),
        dict(name="spi_reject_len0", kind="reject", txn_id=0x2104, magic=0xA5,
             proto=C.PROTO_SPI, endpoint=C.ENDPOINT_SPI, op=C.OP_SPI_XFER,
             payload=b"", length_override=0,
             expect_status=C.ST_ERR_BAD_LENGTH, expect_done=0, expect_rx=None),
        dict(name="spi_reject_timeout", kind="reject", txn_id=0x2105, magic=0xA5,
             proto=C.PROTO_SPI, endpoint=C.ENDPOINT_SPI, op=C.OP_SPI_XFER,
             payload=b"", length_override=4, timeout_override=C.MAX_TIMEOUT_QUANTA + 1,
             expect_status=C.ST_ERR_BAD_TIMEOUT, expect_done=0, expect_rx=None),
        dict(name="spi_reject_endpoint", kind="reject", txn_id=0x2106, magic=0xA5,
             proto=C.PROTO_SPI, endpoint=C.ENDPOINT, op=C.OP_SPI_XFER,
             payload=b"", expect_status=C.ST_ERR_BAD_ENDPOINT, expect_done=0,
             expect_rx=None),
    ]


def header_words(scn):
    w0 = U.header_word0(scn["op"], scn["proto"], scn["endpoint"], magic=scn["magic"])
    if "length_override" in scn:
        length = scn["length_override"]
    else:
        length = 0 if scn["kind"] == "reject" else len(scn["payload"])
    w1 = U.header_word1(scn["txn_id"], length)
    w2 = scn.get("timeout_override", C.MAX_TIMEOUT_QUANTA)
    return [w0, w1, w2]


def payload_words(scn):
    # Reject scenarios normally carry no payload (firmware never pops it).
    # But a length_override/timeout_override reject may be ACCEPTED by a
    # mutation that bypasses the check -- the fixture must still provide the
    # payload words such a mutant would pop, else the mutant blocks on an
    # empty FIFO and the negative control is confounded (P2-MUT-2 finding).
    if scn["kind"] == "reject" and "length_override" not in scn:
        return []
    if scn["kind"] == "reject":
        n = (scn["length_override"] + 3) // 4
        return [0xA5A50000 | i for i in range(n)]  # deterministic filler
    return U.pack_payload(scn["payload"])


def base_commands(scn, inject_events=None, run_cycles=CAL_RUN, with_miso_monitor=False):
    cmds = [
        {"cmd": "load", "core": 0, "bin": FW_BIN},
        {"cmd": "clock", "core": 0, "style": "int", "freq_hz": C.CORE_HZ},
        {"cmd": "poke", "name": "sfr_config", "value": "0x000"},
        {"cmd": "start", "cores": [0], "restart": True, "clkdiv_restart": True},
        {"cmd": "fifo_write", "bank": 0, "data": header_words(scn) + payload_words(scn)},
    ]
    mon_pins = [("gpio_out", PIN["sck"]), ("gpio_out", PIN["cs"]),
                ("gpio_out", PIN["rdy"]), ("gpio_out", PIN["don"])]
    if with_miso_monitor:
        mon_pins.append(("gpio_out", PIN["mosi"]))
    mon_pins.append(("gpio_in", PIN["miso"]))
    for sig, bit in mon_pins:
        cmds.append({"cmd": "monitor", "signal": sig, "bit": bit})
    if inject_events is not None:
        cmds.append({"cmd": "inject", "events": inject_events})
    cmds += [
        {"cmd": "run", "cycles": run_cycles, "stop_on_trap": True},
        {"cmd": "fifo_drain", "bank": 0},
    ]
    return cmds


def write_config(path, commands):
    path.write_text(json.dumps({"fclk_mhz": C.FCLK_MHZ, "commands": commands}, indent=2) + "\n")


def run_sim(config_rel):
    cmd = ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
           "-v", f"{ROOT}:/work", "-w", "/work", IMAGE, config_rel]
    p = __import__("subprocess").run(cmd, capture_output=True, text=True, cwd=ROOT)
    if p.returncode != 0:
        raise RuntimeError(f"sim failed ({p.returncode}) for {config_rel}:\n{p.stdout}\n{p.stderr}")
    return p.stdout


def parse_log(log):
    """Return {name: [(cyc, old, new)]} for sck/mosi/cs/rdy/don/miso + drain words.

    Progress-bar \\r corruption: match cyc/pin/transition anywhere in the line.
    """
    mon = {k: [] for k in ("sck", "mosi", "cs", "rdy", "don", "miso")}
    drain = []
    pinmap = {("gpio_out", 21): "sck", ("gpio_out", 22): "mosi", ("gpio_out", 24): "cs",
              ("gpio_out", 18): "rdy", ("gpio_out", 17): "don", ("gpio_in", 23): "miso"}
    for line in log.replace("\r", "\n").split("\n"):
        d = re.search(r"\[fifo_drain\]\s+\[(\d+)\] = 0x([0-9a-fA-F]+)", line)
        if d:
            drain.append(int(d.group(2), 16))
            continue
        if "cyc=" not in line or "->" not in line:
            continue
        mc = re.search(r"cyc=(\d+)", line)
        mp = re.search(r"(gpio_(?:out|in))\[(\d+)\]", line)
        mt = re.search(r"(\d) -> (\d)", line)
        if mc and mp and mt:
            key = pinmap.get((mp.group(1), int(mp.group(2))))
            if key:
                mon[key].append((int(mc.group(1)), int(mt.group(1)), int(mt.group(2))))
    return mon, drain


def calibrate(scn):
    """Run with MISO idle; measure SCK edges + READY rise. Returns edge data."""
    name = f"spical_{scn['name']}"
    cmds = base_commands(scn, inject_events=[{"cycle": 0, "pin": PIN["miso"], "value": 1}],
                         run_cycles=CAL_RUN, with_miso_monitor=True)
    write_config(CONFIGS / f"aegis_{name}.jsonc", cmds)
    log = run_sim(f"configs/aegis_{name}.jsonc")
    mon, _drain = parse_log(log)
    pairs = S.spi_edges_from_transitions(mon["sck"])
    if not pairs:
        raise RuntimeError(f"SPI calibration failed for {scn['name']}: no SCK edges\n{log[-3000:]}")
    return {"pairs": pairs, "mon_sck": mon["sck"], "log": log}


def freeze(scn, cal):
    if scn["kind"] == "reject":
        events = None
        run_cycles = 120000
        pairs = []
        nbits = 0
    else:
        pairs = cal["pairs"]
        nbits = len(scn["payload"]) * 8
    if scn["kind"] == "xfer" and len(pairs) < nbits:
        raise RuntimeError(f"{scn['name']}: {len(pairs)} SCK cycles < {nbits} needed")
    if scn["kind"] != "reject":
        raw = S.miso_slave_events(pairs[:nbits], scn["rx"])
        events = [{"cycle": e["cycle"], "pin": PIN["miso"], "value": e["value"]} for e in raw]
        last_fall = pairs[nbits - 1][1]
        run_cycles = last_fall + S.PERIOD + TAIL_SLACK
    cmds = base_commands(scn, inject_events=events, run_cycles=run_cycles, with_miso_monitor=True)
    write_config(CONFIGS / f"aegis_{scn['name']}.jsonc", cmds)
    expected = {k: (v.hex() if isinstance(v, bytes) else v) for k, v in scn.items()}
    expected["sck_pairs"] = [[r, f] for r, f in pairs[:nbits]] if scn["kind"] == "xfer" else []
    expected["run_cycles"] = run_cycles
    # reject: firmware pops only the 3-word header and pushes 1 status word;
    # any filler payload words (length_override fixtures) stay queued, so the
    # drain holds fillers + status. status word is always drained LAST.
    if scn["kind"] == "reject":
        expected["result_words"] = 1 + len(payload_words(scn))
    else:
        expected["result_words"] = (len(scn["payload"]) + 3) // 4 + 1
    SCEN_DIR.mkdir(parents=True, exist_ok=True)
    (SCEN_DIR / f"{scn['name']}.expected.json").write_text(json.dumps(expected, indent=2) + "\n")
    return expected


def verify(scn, log):
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    scn = dict(scn)
    for k in ("payload", "expect_rx", "rx"):
        if isinstance(scn.get(k), str):
            scn[k] = bytes.fromhex(scn[k])
    mon, drain = parse_log(log)

    # 1. FIFO drain: data words + status
    exp_result = scn["result_words"]
    check("fifo_drain_count", len(drain) == exp_result,
          f"got {len(drain)} words, expected {exp_result}")
    if drain:
        status = drain[-1]
        tid = (status >> 16) & 0xFFFF
        code = (status >> 8) & 0xFF
        done = status & 0xFF
        check("status_txn_id", tid == (scn["txn_id"] & 0xFFFF), f"txn_id=0x{tid:04x}")
        check("status_code", code == scn["expect_status"], f"code={code} expected {scn['expect_status']}")
        check("bytes_done", done == scn["expect_done"], f"done={done} expected {scn['expect_done']}")
        if scn["kind"] == "xfer":
            npay = (len(scn["payload"]) + 3) // 4
            rx_bytes = U.unpack_payload(drain[:npay], len(scn["payload"]))
            check("rx_data", rx_bytes == scn["expect_rx"],
                  f"rx={rx_bytes!r} expected {scn['expect_rx']!r}")

    # 2. independent SPI decode of MOSI from SCK/MOSI transitions
    mosi_bytes, nbits, anomalies = S.decode_spi_mosi(mon["sck"], mon["mosi"])
    if scn["kind"] == "xfer":
        check("mosi_decode_bytes", mosi_bytes == scn["payload"],
              f"mosi={mosi_bytes!r} expected {scn['payload']!r}")
        check("sck_bit_count", nbits == len(scn["payload"]) * 8,
              f"sck bits={nbits} expected {len(scn['payload']) * 8}")
        check("decode_clean", not anomalies, f"anomalies={anomalies}")
        # CS: exactly one high->low and one low->high
        cs_fall = [c for c, o, n in mon["cs"] if o == 1 and n == 0]
        cs_rise = [c for c, o, n in mon["cs"] if o == 0 and n == 1]
        check("cs_single_pulse", len(cs_fall) == 1 and len(cs_rise) == 1
              and cs_fall[0] < cs_rise[0], f"fall={cs_fall} rise={cs_rise}")
        rdy_rise = [c for c, o, n in mon["rdy"] if o == 0 and n == 1]
        rdy_fall = [c for c, o, n in mon["rdy"] if o == 1 and n == 0]
        check("ready_pulse", len(rdy_rise) == 1 and len(rdy_fall) == 1
              and rdy_rise[0] < rdy_fall[0], f"rise={rdy_rise} fall={rdy_fall}")
        don_rise = [c for c, o, n in mon["don"] if o == 0 and n == 1]
        check("done_single_rise", len(don_rise) == 1, f"done_rise={don_rise}")
    else:
        check("sck_silent", len(mon["sck"]) == 0, f"sck transitions={mon['sck']}")
        # CS init rise (firmware sets idle-high at boot) is not protocol activity;
        # reject must show no CS falling edge (no transfer assertion).
        cs_fall = [c for c, o, n in mon["cs"] if o == 1 and n == 0]
        check("cs_no_assert", len(cs_fall) == 0, f"cs falling edges={cs_fall}")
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
        sys.exit(f"error: firmware missing ({FW_BIN}); run `make fw-spi` first")
    SCEN_DIR.mkdir(parents=True, exist_ok=True)
    cals = {}
    for scn in scenario_table():
        if scn["kind"] == "xfer":
            cals[scn["name"]] = calibrate(scn)
            print(f"[calibrate] {scn['name']}: {len(cals[scn['name']]['pairs'])} SCK cycles")
        else:
            cals[scn["name"]] = None
    for scn in scenario_table():
        freeze(scn, cals[scn["name"]])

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
    print(f"\nP2 SPI scenarios: {n_pass}/{len(results)} PASS")
    sys.exit(0 if n_pass == len(results) else 1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "all":
        all_main()
    else:
        sys.exit(f"unknown command {cmd!r}; use 'all'")
