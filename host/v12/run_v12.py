#!/usr/bin/env python3
"""Run the deterministic AEGIS-BIO v1.2 driven-mode suite."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import socket
import subprocess
import sys
import time
import traceback


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import driver
import model
import spi_codec
import uart_codec

CONFIG = ROOT / "configs" / "v12_uart_spi.jsonc"
IMAGE = os.environ.get("AEGIS_SIM_IMAGE", "bio-sim:aegis-p5")
REQUEST = {name: model.SPEC["banks"][f"{name}_REQUEST"] for name in ("UART", "SPI")}
RESULT = {name: model.SPEC["banks"][f"{name}_RESULT"] for name in ("UART", "SPI")}
DONE = {"UART": 17, "SPI": 27}
READY = {"UART": 18, "SPI": 26}
PINS = {"UART": {"tx": 20, "rx": 19}, "SPI": {"sck": 21, "mosi": 22, "miso": 23, "cs": 24}}


class SimSession:
    def __init__(self, test_dir, config=CONFIG):
        self.test_dir = Path(test_dir)
        self.config = Path(config)
        self.name = f"aegis12-{os.getpid()}-{self.test_dir.name.lower().replace('_', '-')}"
        self.proc = None
        self.client = None
        self.log_file = None

    def __enter__(self):
        port_sock = socket.socket()
        port_sock.bind(("127.0.0.1", 0))
        port = port_sock.getsockname()[1]
        port_sock.close()
        self.log_file = (self.test_dir / "simulator.log").open("w", encoding="utf-8")
        command = [
            "docker", "run", "--rm", "--name", self.name,
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-v", f"{ROOT}:/work", "-w", "/work",
            "-p", f"127.0.0.1:{port}:5555",
            IMAGE, self.config.relative_to(ROOT).as_posix(),
        ]
        self.proc = subprocess.Popen(
            command, cwd=ROOT, stdout=self.log_file, stderr=subprocess.STDOUT
        )
        listening = False
        for _ in range(200):
            if self.proc.poll() is not None:
                raise RuntimeError(f"simulator exited with {self.proc.returncode}")
            try:
                listening = "[serve] listening on 0.0.0.0:5555" in (
                    self.test_dir / "simulator.log"
                ).read_text(encoding="utf-8")
            except OSError:
                listening = False
            if listening:
                break
            time.sleep(0.05)
        if not listening:
            raise RuntimeError("simulator did not report its driven-mode listener")
        try:
            sock = socket.create_connection(("127.0.0.1", port), timeout=2)
            sock.settimeout(30)
            self.client = driver.DrivenClient(
                sock, (self.test_dir / "transcript.log").open("w", encoding="utf-8")
            )
        except Exception:
            try:
                sock.close()
            except UnboundLocalError:
                pass
            raise
        _pre = int(os.environ.get("AEGIS_PREIDLE", "0"))
        while _pre > 0:
            _n = min(_pre, 1_000_000); self.client.run(_n); _pre -= _n
        return self.client

    def __exit__(self, exc_type, exc, tb):
        if self.client is not None:
            try:
                self.client.stop()
            except (OSError, driver.DriverError):
                pass
            try:
                self.client.transcript.close()
            except OSError:
                pass
        if self.proc is not None:
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "stop", self.name], check=False,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    self.proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.proc.terminate()
                    self.proc.wait(timeout=5)
        if self.log_file is not None:
            self.log_file.close()


def _pack_header(worker, txn_id, op, proto, endpoint, length, timeout, magic=None):
    w0 = model.header_word0(op, proto, endpoint,
                           model.MAGIC if magic is None else magic)
    w1 = model.header_word1(txn_id, length)
    return w0, w1, timeout


def _event_slice(client, pin, start):
    return list(client.transitions[pin][start:])


def _wire_check(client, worker, tx_data, start_counts, initial_gpio,
                initial_cycle, expected_bytes=None):
    if worker == "UART":
        transitions = _event_slice(client, PINS[worker]["tx"], start_counts["tx"])
        frames, anomalies = uart_codec.decode_uart_frames(transitions)
        decoded = bytes(byte for _, byte, _ in frames)
        target = bytes(tx_data if expected_bytes is None else expected_bytes)
        if anomalies or decoded != target:
            raise AssertionError(
                f"UART TX decode mismatch: expected={target.hex()} observed={decoded.hex()} "
                f"anomalies={anomalies}"
            )
        return {"decoded_tx": decoded.hex(), "frames": len(frames)}

    sck = _event_slice(client, PINS[worker]["sck"], start_counts["sck"])
    mosi = _event_slice(client, PINS[worker]["mosi"], start_counts["mosi"])
    sck_level = (initial_gpio >> PINS[worker]["sck"]) & 1
    mosi_level = (initial_gpio >> PINS[worker]["mosi"]) & 1
    sck.insert(0, (initial_cycle, sck_level, sck_level))
    mosi.insert(0, (initial_cycle, mosi_level, mosi_level))
    decoded, nbits, anomalies = spi_codec.decode_spi_mosi(sck, mosi)
    target = bytes(tx_data if expected_bytes is None else expected_bytes)
    if anomalies or decoded != target or nbits != 8 * len(target):
        raise AssertionError(
            f"SPI MOSI decode mismatch: expected={target.hex()} observed={decoded.hex()} "
            f"bits={nbits} anomalies={anomalies}"
        )
    return {"decoded_mosi": decoded.hex(), "bits": nbits}


def perform(client, worker, txn_id, op, proto, endpoint, length, timeout,
            tx_data=b"", rx_data=b"", mode="normal", cancel_after_bytes=None,
            magic=None, idle_cancel_hold_cycles=0):
    w0, w1, w2 = _pack_header(
        worker, txn_id, op, proto, endpoint, length, timeout, magic=magic
    )
    input_words = model.pack_payload(tx_data)[:model.payload_words(w0, w1)]
    status = model.policy(worker, w0, w1, w2)
    initial_gpio = client.output
    initial_cycle = client.cycle
    counts = {
        "tx": len(client.transitions[20]),
        "sck": len(client.transitions[21]),
        "mosi": len(client.transitions[22]),
    }
    if idle_cancel_hold_cycles:
        client.set_cancel(worker, True)
    if worker == "UART" and mode == "timeout":
        client.set_pin(PINS["UART"]["rx"], True)
    client.submit(worker, w0, w1, w2, input_words)
    request_write_completion_cycle = client.cycle
    done_transition_start = len(client.transitions[DONE[worker]])
    if idle_cancel_hold_cycles:
        client.advance(idle_cancel_hold_cycles)
        result_level = client.fifo_level(RESULT[worker])
        if worker == "UART":
            wire_unchanged = len(client.transitions[PINS["UART"]["tx"]]) == counts["tx"]
            pins_idle = (client.output >> PINS["UART"]["tx"]) & 1
        else:
            wire_unchanged = (
                len(client.transitions[PINS["SPI"]["sck"]]) == counts["sck"] and
                len(client.transitions[PINS["SPI"]["mosi"]]) == counts["mosi"]
            )
            pins_idle = (
                ((client.output >> PINS["SPI"]["cs"]) & 1) and
                not ((client.output >> PINS["SPI"]["sck"]) & 1) and
                not ((client.output >> PINS["SPI"]["mosi"]) & 1)
            )
        if ((client.output >> READY[worker]) & 1) or result_level or \
                not wire_unchanged or not pins_idle:
            raise AssertionError(
                f"{worker} started or returned a result while cancel was high"
            )
        client.set_cancel(worker, False)
    accepted_xfer = status == model.STATUS["OK"] and op != model.OP_PING

    if accepted_xfer:
        if mode == "timeout" and worker != "UART":
            raise ValueError("timeout mode is UART-only")
        plan = {}
        if worker == "UART":
            plan["rx"] = None if mode == "timeout" else bytes(rx_data)
        else:
            plan["miso"] = bytes(rx_data)
        if mode == "cancel":
            plan["cancel_after_bytes"] = cancel_after_bytes or 1
        client.service_transfers({worker: plan})
    elif not client.wait_done_transition(worker):
        raise driver.DriverError(f"{worker} DONE did not rise")

    data_count = model.payload_words(w0, w1) if accepted_xfer else 0
    observed = client.read_result(RESULT[worker], data_count + 1)
    status_word = observed[-1]
    observed_id = (status_word >> 16) & 0xFFFF
    observed_status = (status_word >> 8) & 0xFF
    bytes_done = status_word & 0xFF
    if observed_id != txn_id:
        raise AssertionError(f"transaction id {txn_id} returned as {observed_id}")
    if ((client.output >> DONE[worker]) & 1) != 1:
        raise AssertionError(f"{worker} DONE is low after status push")
    done_rises = [
        cycle for cycle, old, new in
        client.transitions[DONE[worker]][done_transition_start:]
        if old == 0 and new == 1
    ]
    if not done_rises:
        raise AssertionError(f"{worker} status push had no observed DONE rising edge")
    status_available_cycle = done_rises[0]
    idle_pins = None
    if mode == "cancel":
        if worker == "UART":
            idle_pins = {
                "tx_high": (client.output >> PINS["UART"]["tx"]) & 1,
                "ready_low": (client.output >> READY["UART"]) & 1 == 0,
            }
        else:
            idle_pins = {
                "cs_high": (client.output >> PINS["SPI"]["cs"]) & 1,
                "sck_low": (client.output >> PINS["SPI"]["sck"]) & 1 == 0,
                "mosi_low": (client.output >> PINS["SPI"]["mosi"]) & 1 == 0,
                "ready_low": (client.output >> READY["SPI"]) & 1 == 0,
            }
        if not all(idle_pins.values()):
            raise AssertionError(f"{worker} pins not idle after cancellation: {idle_pins}")

    status_override = None
    received = bytes(rx_data)
    if mode == "timeout":
        status_override, received = model.STATUS["ERR_RX_TIMEOUT"], b""
    elif mode == "cancel":
        status_override = model.ERR_CANCELLED
        if not 0 <= bytes_done < length:
            raise AssertionError(f"cancel bytes_done={bytes_done}, length={length}")
        received = bytes(rx_data[:bytes_done])
    expected = model.predict(
        worker, w0, w1, w2, received=received, status_override=status_override
    )
    if observed_status != expected.status:
        raise AssertionError(
            f"status mismatch: expected={expected.status} observed={observed_status}"
        )
    if tuple(observed[:-1]) != expected.data_words:
        raise AssertionError(
            f"data mismatch: expected={expected.data_words} observed={observed[:-1]}"
        )
    if status_word != expected.status_word:
        raise AssertionError(
            f"status word mismatch: expected=0x{expected.status_word:08x} "
            f"observed=0x{status_word:08x}"
        )

    wire = None
    if accepted_xfer:
        wire_bytes = bytes(tx_data)
        if worker == "SPI" and mode == "cancel":
            wire_bytes = wire_bytes[:bytes_done]
        wire = _wire_check(
            client, worker, tx_data, counts, initial_gpio, initial_cycle, wire_bytes
        )
    else:
        pins = (PINS[worker]["tx"],) if worker == "UART" else (
            PINS[worker]["sck"], PINS[worker]["mosi"]
        )
        for pin in pins:
            key = "tx" if pin == 20 else "sck" if pin == 21 else "mosi"
            if len(client.transitions[pin]) != counts[key]:
                raise AssertionError(f"rejected {worker} transaction toggled pin {pin}")

    return {
        "txn_id": txn_id,
        "status": observed_status,
        "bytes_done": bytes_done,
        "data_words": [f"0x{x:08x}" for x in observed[:-1]],
        "status_word": f"0x{status_word:08x}",
        "request_write_completion_cycle": request_write_completion_cycle,
        "status_available_cycle": status_available_cycle,
        "status_latency_cycles": status_available_cycle -
        request_write_completion_cycle,
        "wire": wire,
        "idle_pins": idle_pins,
        "idle_cancel_waited": bool(idle_cancel_hold_cycles),
    }


def _valid_fields(worker, txn_id, length, timeout=1_000_000):
    if worker == "UART":
        return _pack_header(worker, txn_id, model.OP_UART_XFER,
                            model.PROTO_UART, model.EP_UART, length, timeout)
    return _pack_header(worker, txn_id, model.OP_SPI_XFER,
                        model.PROTO_SPI, model.EP_SPI, length, timeout)


def case_stream(client, worker, seed):
    rng = random.Random(seed)
    results = []
    endpoint = model.EP_UART if worker == "UART" else model.EP_SPI
    proto = model.PROTO_UART if worker == "UART" else model.PROTO_SPI
    op = model.OP_UART_XFER if worker == "UART" else model.OP_SPI_XFER
    txn_id = 1
    for length in range(1, 17):
        tx_data = bytes(rng.randrange(256) for _ in range(length))
        rx_data = bytes(rng.randrange(256) for _ in range(length))
        results.append(perform(
            client, worker, txn_id, op, proto, endpoint, length, 1_000_000,
            tx_data=tx_data, rx_data=rx_data,
        ))
        txn_id += 1

    rejects = [
        ("bad_opcode", model.OP_UART_XFER + model.OP_SPI_XFER + 2, proto, endpoint, 4, 0),
        ("bad_protocol", op, model.PROTO_SPI if worker == "UART" else model.PROTO_UART,
         endpoint, 5, 0),
        ("bad_endpoint", op, proto, 3, 7, 0),
        ("bad_length_zero", op, proto, endpoint, 0, 0),
        ("bad_length_17", op, proto, endpoint, 17, 0),
        ("bad_timeout", op, proto, endpoint, 4, model.SPEC["limits"]["max_timeout_quanta"] + 1),
    ]
    for _, bad_op, bad_proto, bad_ep, length, timeout in rejects:
        tx_data = bytes(rng.randrange(256) for _ in range(max(length, 0)))
        results.append(perform(
            client, worker, txn_id, bad_op, bad_proto, bad_ep, length, timeout,
            tx_data=tx_data,
        ))
        txn_id += 1
    results.append(perform(
        client, worker, txn_id, model.OP_PING, proto, model.EP_UART, 0, 0
    ))
    if len(results) < 20:
        raise AssertionError(f"only {len(results)} {worker} transactions")
    return {"count": len(results), "results": results,
            "per_bank_order": [item["txn_id"] for item in results]}


def case_t1(client):
    return case_stream(client, "UART", 0xA51201)


def case_t2(client):
    return case_stream(client, "SPI", 0xA51202)


def case_t3(client):
    client.advance(4096)
    bad = perform(
        client, "UART", 1, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        4, 0, magic=0x44,
    )
    client.restart_core_and_clear(0, REQUEST["UART"], RESULT["UART"])
    client.advance(4096)
    rng = random.Random(0xA51203)
    tx_data = bytes(rng.randrange(256) for _ in range(3))
    rx_data = bytes(rng.randrange(256) for _ in range(3))
    good = perform(
        client, "UART", 2, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        3, 1_000_000, tx_data=tx_data, rx_data=rx_data,
    )
    return {
        "count": 2,
        "bad_magic": bad,
        "recovery": good,
        "limitation": "Bad-magic headers have no trusted payload length; the worker reports once and stops reading its request bank until the host restarts the core and clears both banks.",
    }


def case_t4(client):
    timeout_result = perform(
        client, "UART", 1, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        2, 100_000, tx_data=b"\x12\x34", mode="timeout",
    )
    rng = random.Random(0xA51204)
    tx_data = bytes(rng.randrange(256) for _ in range(1))
    rx_data = bytes(rng.randrange(256) for _ in range(1))
    recovery = perform(
        client, "UART", 2, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        1, 1_000_000, tx_data=tx_data, rx_data=rx_data,
    )
    return {"count": 2, "timeout": timeout_result, "recovery": recovery}


def case_t5(client):
    client.advance(4096)
    rng = random.Random(0xA51205)
    tx_data = bytes(rng.randrange(256) for _ in range(4))
    rx_data = bytes(rng.randrange(256) for _ in range(4))
    idle_cancel = perform(
        client, "UART", 1, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        4, 1_000_000, tx_data=tx_data, rx_data=rx_data,
        idle_cancel_hold_cycles=1024,
    )
    tx_data = bytes(rng.randrange(256) for _ in range(8))
    rx_data = bytes(rng.randrange(256) for _ in range(8))
    uart_cancel = perform(
        client, "UART", 2, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        8, 1_000_000, tx_data=tx_data, rx_data=rx_data, mode="cancel",
        cancel_after_bytes=1,
    )
    uart_recovery = perform(
        client, "UART", 3, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        3, 1_000_000, tx_data=b"NEW", rx_data=b"OK!",
    )
    tx_data = bytes(rng.randrange(256) for _ in range(8))
    miso = bytes(rng.randrange(256) for _ in range(8))
    spi_cancel = perform(
        client, "SPI", 3, model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI,
        8, 1_000_000, tx_data=tx_data, rx_data=miso, mode="cancel",
        cancel_after_bytes=1,
    )
    spi_recovery = perform(
        client, "SPI", 4, model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI,
        3, 1_000_000, tx_data=b"SPI", rx_data=b"YES",
    )
    return {
        "count": 5,
        "idle_cancel_asserted_while_idle_harmless": idle_cancel["idle_cancel_waited"],
        "idle_cancel_next_transaction": idle_cancel,
        "uart_cancel": uart_cancel,
        "uart_recovery": uart_recovery,
        "spi_cancel": spi_cancel,
        "spi_recovery": spi_recovery,
    }


def case_t5b(client):
    client.advance(4096)
    rng = random.Random(0xA5125B)
    uart_tx = bytes(rng.randrange(256) for _ in range(2))
    uart_rx = bytes(rng.randrange(256) for _ in range(2))
    uart = perform(
        client, "UART", 1, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        2, 1_000_000, tx_data=uart_tx, rx_data=uart_rx,
        idle_cancel_hold_cycles=50_000,
    )
    spi_tx = bytes(rng.randrange(256) for _ in range(2))
    spi_rx = bytes(rng.randrange(256) for _ in range(2))
    spi = perform(
        client, "SPI", 1, model.OP_SPI_XFER, model.PROTO_SPI, model.EP_SPI,
        2, 1_000_000, tx_data=spi_tx, rx_data=spi_rx,
        idle_cancel_hold_cycles=50_000,
    )
    if uart["status"] != model.STATUS["OK"] or spi["status"] != model.STATUS["OK"]:
        raise AssertionError("held requests did not complete successfully after cancel release")
    return {
        "count": 2,
        "same_request_resumed_after_cancel_release": True,
        "uart": uart,
        "spi": spi,
    }


def case_t6(client):
    w0, w1, w2 = _valid_fields("UART", 1, 8)
    client.submit("UART", w0, w1, w2, model.pack_payload(b"RESET123"))
    if not client.wait_pin(READY["UART"], 1):
        raise driver.DriverError("UART did not reach RX before reset")
    client.restart_core_and_clear(0, REQUEST["UART"], RESULT["UART"])
    client.advance(4096)
    if client.fifo_level(REQUEST["UART"]) or client.fifo_level(RESULT["UART"]):
        raise AssertionError("UART banks were not empty after reset and clear")
    if ((client.output >> PINS["UART"]["tx"]) & 1) != 1 or \
            ((client.output >> READY["UART"]) & 1) != 0:
        raise AssertionError("UART pins did not return to idle after reset")
    tx_data, rx_data = b"NEXT", b"PASS"
    recovery = perform(
        client, "UART", 2, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        4, 1_000_000, tx_data=tx_data, rx_data=rx_data,
    )
    return {"count": 2, "reset_mid_transfer": True, "recovery": recovery}


def case_t7(client):
    expected = []
    for txn_id in range(1, 10):
        w0, w1, w2 = _pack_header(
            "UART", txn_id, model.OP_PING, model.PROTO_UART, model.EP_UART, 0, 0
        )
        expected.append(model.predict("UART", w0, w1, w2).status_word)
        client.submit("UART", w0, w1, w2)
        if (not client.wait_fifo_level(RESULT["UART"], txn_id) or
                not client.wait_pin(DONE["UART"], 1)):
            raise driver.DriverError(f"PING {txn_id} did not finish")
    if client.fifo_level(RESULT["UART"]) != 9:
        raise AssertionError("result bank did not reach its physical level 9")
    w0, w1, w2 = _pack_header(
        "UART", 10, model.OP_PING, model.PROTO_UART, model.EP_UART, 0, 0
    )
    client.submit("UART", w0, w1, w2)
    client.advance(4096)
    if (client.output >> DONE["UART"]) & 1:
        raise AssertionError("worker did not stall on the full result bank")
    first_nine = client.fifo_read(RESULT["UART"], 9)
    if first_nine != tuple(expected):
        raise AssertionError(f"backpressure order mismatch: {first_nine}")
    if not client.wait_pin(DONE["UART"], 1):
        raise driver.DriverError("worker did not resume after result drain")
    last = client.read_result(RESULT["UART"], 1)
    if last[0] != model.predict("UART", w0, w1, w2).status_word:
        raise AssertionError(f"last backpressure result mismatch: {last}")

    client.poke("sfr_ctrl", 0)
    client.poke("sfr_fifo_clr", 1 << REQUEST["UART"])
    attempted = tuple(0x1000 + i for i in range(12))
    client.fifo_write(REQUEST["UART"], attempted, enforce=False)
    level = client.fifo_level(REQUEST["UART"])
    kept = client.fifo_read(REQUEST["UART"], 9)
    if level != 9 or kept != attempted[:9]:
        raise AssertionError(f"uncontrolled host overflow: level={level} words={kept}")
    return {
        "result_backpressure": {"transactions": 10, "ordered": True},
        "flow_control_negative_control": {
            "attempted": 12, "level_readback": level,
            "kept": list(kept), "dropped": list(attempted[9:]),
        },
    }


def _t8_schedule(worker, rng):
    schedule = (
        ["valid"] * 180 + ["reject"] * 60 + ["ping"] * 24 +
        ["cancel"] * 24 + (["rx_timeout"] * 12 if worker == "UART" else ["bad_timeout"] * 12)
    )
    rng.shuffle(schedule)
    return schedule


def _t8_transaction(worker, txn_id, category, rng):
    endpoint = model.EP_UART if worker == "UART" else model.EP_SPI
    proto = model.PROTO_UART if worker == "UART" else model.PROTO_SPI
    op = model.OP_UART_XFER if worker == "UART" else model.OP_SPI_XFER
    mode = "normal"
    cancel_after = None
    timeout = 1_000_000

    if category == "ping":
        op = model.OP_PING
        proto = rng.randrange(16)
        endpoint = model.EP_UART
        length = 0
        timeout = 0
    elif category in ("reject", "bad_timeout"):
        reject = category if category == "bad_timeout" else rng.choice((
            "bad_opcode", "bad_protocol", "bad_endpoint", "bad_length_zero",
            "bad_length_17", "bad_timeout",
        ))
        length = rng.randint(1, 16)
        timeout = 0
        if reject == "bad_opcode":
            op = 6
        elif reject == "bad_protocol":
            proto = model.PROTO_SPI if worker == "UART" else model.PROTO_UART
        elif reject == "bad_endpoint":
            endpoint = 3
        elif reject == "bad_length_zero":
            length = 0
        elif reject == "bad_length_17":
            length = 17
        elif reject == "bad_timeout":
            timeout = model.SPEC["limits"]["max_timeout_quanta"] + 1
    else:
        length = rng.randint(1, 16)
        if category == "cancel":
            length = max(length, 4)
            cancel_after = rng.randint(1, length - 2)
            mode = "cancel"
        elif category == "rx_timeout":
            length = rng.randint(1, 4)
            timeout = 100_000
            mode = "timeout"
        else:
            timeout = 1_000_000

    tx_data = bytes(rng.randrange(256) for _ in range(max(length, 0)))
    rx_data = bytes(rng.randrange(256) for _ in range(max(length, 0)))
    w0, w1, w2 = _pack_header(
        worker, txn_id, op, proto, endpoint, length, timeout
    )
    payload = model.pack_payload(tx_data)[:model.payload_words(w0, w1)]
    return {
        "worker": worker,
        "txn_id": txn_id,
        "category": category,
        "w0": w0,
        "w1": w1,
        "w2": w2,
        "tx_data": tx_data,
        "rx_data": rx_data,
        "payload": payload,
        "mode": mode,
        "cancel_after": cancel_after,
    }


def case_t8(client):
    client.advance(4096)
    rng = random.Random(0xA51208)
    schedules = {
        worker: _t8_schedule(worker, rng) for worker in ("UART", "SPI")
    }
    counts = {worker: {} for worker in schedules}
    orders = {worker: [] for worker in schedules}
    wire_checks = 0

    for txn_id in range(1, 301):
        transactions = {
            worker: _t8_transaction(
                worker, txn_id, schedules[worker][txn_id - 1], rng
            )
            for worker in ("UART", "SPI")
        }
        initial_gpio = client.output
        initial_cycle = client.cycle
        start_counts = {
            "UART": {
                "tx": len(client.transitions[PINS["UART"]["tx"]]),
            },
            "SPI": {
                "sck": len(client.transitions[PINS["SPI"]["sck"]]),
                "mosi": len(client.transitions[PINS["SPI"]["mosi"]]),
            },
        }
        plans = {}
        accepted = {}
        for worker, item in transactions.items():
            if worker == "UART" and item["mode"] == "timeout":
                client.set_pin(PINS["UART"]["rx"], True)
            client.submit(worker, item["w0"], item["w1"], item["w2"], item["payload"])
            accepted[worker] = (
                model.policy(worker, item["w0"], item["w1"], item["w2"])
                == model.STATUS["OK"] and
                ((item["w0"] >> 20) & 0xF) != model.OP_PING
            )
            if accepted[worker]:
                plan = {}
                if worker == "UART":
                    plan["rx"] = None if item["mode"] == "timeout" else item["rx_data"]
                else:
                    plan["miso"] = item["rx_data"]
                if item["mode"] == "cancel":
                    plan["cancel_after_bytes"] = item["cancel_after"]
                plans[worker] = plan

        client.service_transfers(plans, wait_for=("UART", "SPI"))

        for worker, item in transactions.items():
            count = model.payload_words(item["w0"], item["w1"]) if accepted[worker] else 0
            observed = client.read_result(RESULT[worker], count + 1)
            status_word = observed[-1]
            observed_id = (status_word >> 16) & 0xFFFF
            observed_status = (status_word >> 8) & 0xFF
            bytes_done = status_word & 0xFF
            if observed_id != txn_id:
                raise AssertionError(
                    f"T8 {worker} order/id mismatch: expected {txn_id}, got {observed_id}"
                )
            if ((client.output >> DONE[worker]) & 1) != 1:
                raise AssertionError(f"T8 {worker} DONE is low after status push")

            status_override = None
            received = item["rx_data"]
            if item["mode"] == "timeout":
                status_override = model.STATUS["ERR_RX_TIMEOUT"]
                received = b""
            elif item["mode"] == "cancel":
                status_override = model.ERR_CANCELLED
                if not 0 <= bytes_done < (item["w1"] & 0xFFFF):
                    raise AssertionError(
                        f"T8 {worker} cancel bytes_done={bytes_done}"
                    )
                received = item["rx_data"][:bytes_done]
            expected = model.predict(
                worker, item["w0"], item["w1"], item["w2"],
                received=received, status_override=status_override,
            )
            if observed_status != expected.status:
                raise AssertionError(
                    f"T8 {worker} status mismatch for {item['category']}: "
                    f"{observed_status} != {expected.status}"
                )
            if tuple(observed[:-1]) != expected.data_words:
                raise AssertionError(f"T8 {worker} data mismatch for {item['category']}")
            if status_word != expected.status_word:
                raise AssertionError(f"T8 {worker} status word mismatch")

            if accepted[worker]:
                expected_wire = item["tx_data"]
                if worker == "SPI" and item["mode"] == "cancel":
                    expected_wire = expected_wire[:bytes_done]
                _wire_check(
                    client, worker, item["tx_data"], start_counts[worker],
                    initial_gpio, initial_cycle, expected_wire,
                )
                wire_checks += 1
                if item["mode"] == "cancel":
                    if worker == "UART":
                        idle = (((client.output >> PINS["UART"]["tx"]) & 1) == 1 and
                                ((client.output >> READY["UART"]) & 1) == 0)
                    else:
                        idle = (
                            ((client.output >> PINS["SPI"]["cs"]) & 1) == 1 and
                            ((client.output >> PINS["SPI"]["sck"]) & 1) == 0 and
                            ((client.output >> PINS["SPI"]["mosi"]) & 1) == 0 and
                            ((client.output >> READY["SPI"]) & 1) == 0
                        )
                    if not idle:
                        raise AssertionError(f"T8 {worker} cancel did not return pins to idle")
            else:
                pins = ((PINS["UART"]["tx"],) if worker == "UART" else
                        (PINS["SPI"]["sck"], PINS["SPI"]["mosi"]))
                if any(len(client.transitions[pin]) != start_counts[worker][
                        "tx" if pin == PINS["UART"]["tx"] else
                        "sck" if pin == PINS["SPI"]["sck"] else "mosi"]
                       for pin in pins):
                    raise AssertionError(f"T8 rejected {worker} transaction toggled pins")
            orders[worker].append(observed_id)
            counts[worker][item["category"]] = counts[worker].get(item["category"], 0) + 1

    for worker in orders:
        if orders[worker] != list(range(1, 301)):
            raise AssertionError(f"T8 {worker} per-bank result order mismatch")
    return {
        "transactions_per_worker": {worker: len(orders[worker]) for worker in orders},
        "categories": counts,
        "wire_decodes": wire_checks,
        "per_bank_order": {worker: [orders[worker][0], orders[worker][-1]]
                           for worker in orders},
    }


def run_t8_twice(test_dir):
    transcripts = []
    observations = []
    started = time.monotonic()
    for run in ("run1", "run2"):
        run_dir = test_dir / run
        run_dir.mkdir(parents=True, exist_ok=True)
        observations.append(run_in_sim(run_dir, case_t8))
        transcripts.append((run_dir / "transcript.log").read_bytes())
    hashes = [hashlib.sha256(data).hexdigest() for data in transcripts]
    if transcripts[0] != transcripts[1]:
        raise AssertionError(f"T8 deterministic transcript mismatch: {hashes}")
    return {
        "runs": observations,
        "transcript_bytes": len(transcripts[0]),
        "sha256": hashes,
        "wall_seconds": round(time.monotonic() - started, 3),
    }


def _t9_reject_recovery(client):
    client.advance(4096)
    bad = perform(
        client, "UART", 1, model.OP_UART_XFER, model.PROTO_SPI, model.EP_UART,
        5, 0, tx_data=b"ABCDE",
    )
    recovery = perform(
        client, "UART", 2, model.OP_PING, model.PROTO_UART, model.EP_UART, 0, 0,
    )
    return {"reject": bad, "recovery": recovery}


def _t9_ping(client):
    client.advance(4096)
    return perform(
        client, "UART", 1, model.OP_PING, model.PROTO_UART, model.EP_UART, 0, 0,
    )


def _t9_cancel(client):
    client.advance(4096)
    return perform(
        client, "UART", 1, model.OP_UART_XFER, model.PROTO_UART, model.EP_UART,
        4, 1_000_000, tx_data=b"CANC", rx_data=b"1234", mode="cancel",
        cancel_after_bytes=1,
    )


def run_t9(test_dir):
    controls = {}
    for name, scenario in (
        ("normal_discard_skip_control", _t9_reject_recovery),
        ("normal_txn_id_control", _t9_ping),
        ("normal_cancel_control", _t9_cancel),
    ):
        run_dir = test_dir / name
        run_dir.mkdir(parents=True, exist_ok=True)
        controls[name] = run_in_sim(run_dir, scenario)

    mutants = (
        ("discard_skip", "sw/aegis12_mut_discard_skip/aegis12_mut_discard_skip.bin",
         _t9_reject_recovery),
        ("txn_id", "sw/aegis12_mut_txn_id/aegis12_mut_txn_id.bin", _t9_ping),
        ("cancel_ignored", "sw/aegis12_mut_cancel_ignored/aegis12_mut_cancel_ignored.bin",
         _t9_cancel),
    )
    outcomes = {}
    for name, binary, scenario in mutants:
        run_dir = test_dir / f"mutant_{name}"
        run_dir.mkdir(parents=True, exist_ok=True)
        config = config_with_bins(f"T9_mutant_{name}", core0_bin=binary)
        try:
            run_in_sim(run_dir, scenario, config)
        except Exception:
            failure = traceback.format_exc()
            (run_dir / "failure.txt").write_text(failure, encoding="utf-8")
            outcomes[name] = {
                "detected": True,
                "failure": failure.splitlines()[-1] if failure.splitlines() else "unknown",
                "failure_log": str(run_dir / "failure.txt"),
            }
        else:
            outcomes[name] = {"detected": False}
            raise AssertionError(f"T9 suite did not reject {name} mutant")
    return {"normal_controls": controls, "mutants": outcomes}


def config_with_bins(test_name, core0_bin=None, core1_bin=None):
    cfg = json.loads(CONFIG.read_text())
    for command in cfg["commands"]:
        if command["cmd"] == "load" and command["core"] == 0 and core0_bin:
            command["bin"] = core0_bin
        if command["cmd"] == "load" and command["core"] == 1 and core1_bin:
            command["bin"] = core1_bin
    output = ROOT / "build" / f"{test_name}.jsonc"
    output.write_text(json.dumps(cfg, indent=2) + "\n")
    return output


def run_in_sim(test_dir, callback, config=CONFIG):
    with SimSession(test_dir, config) as client:
        return callback(client)


def execute_case(name, callback, output_root=None):
    test_dir = (output_root or (ROOT / "evidence" / "p5" / "v12")) / name
    test_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        observed = callback(test_dir)
        status = "PASS"
        error = None
    except Exception:
        observed = {}
        status = "FAIL"
        error = traceback.format_exc()
    verdict = {
        "test": name,
        "verdict": status,
        "expected": "model-predicted outputs, transaction correspondence, ordering, and independent wire decode",
        "observed": observed,
        "wall_seconds": round(time.monotonic() - started, 3),
        "transcript": str(test_dir / "transcript.log"),
        "simulator_log": str(test_dir / "simulator.log"),
    }
    transcript_paths = sorted(test_dir.rglob("transcript.log"))
    if transcript_paths:
        verdict["transcripts"] = [str(path) for path in transcript_paths]
        verdict["transcript"] = str(transcript_paths[0])
    if error:
        verdict["error"] = error
        (test_dir / "failure.txt").write_text(error)
    (test_dir / "verdict.json").write_text(json.dumps(verdict, indent=2) + "\n")
    return verdict


def _single_sim_case(name, test_fn):
    return lambda test_dir: run_in_sim(test_dir, test_fn)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--only",
        nargs="+",
        choices=["T1", "T2", "T3", "T4", "T5", "T5b", "T6", "T7", "T8", "T9"],
    )
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args()
    cases = {
        "T1": _single_sim_case("T1", case_t1),
        "T2": _single_sim_case("T2", case_t2),
        "T3": _single_sim_case("T3", case_t3),
        "T4": _single_sim_case("T4", case_t4),
        "T5": _single_sim_case("T5", case_t5),
        "T5b": _single_sim_case("T5b", case_t5b),
        "T6": _single_sim_case("T6", case_t6),
        "T7": _single_sim_case("T7", case_t7),
        "T8": run_t8_twice,
        "T9": run_t9,
    }
    names = args.only if args.only else list(cases)
    output_root = args.output_root or (ROOT / "evidence" / "p5" / "v12")
    results = [
        execute_case(name, cases[name], output_root=output_root)
        for name in names
    ]
    lines = ["| test | expected | observed | verdict | log path |",
             "|---|---|---|---|---|"]
    for result in results:
        observed = json.dumps(result["observed"], sort_keys=True)
        lines.append(
            f"| {result['test']} | model + independent codec | `{observed}` | "
            f"{result['verdict']} | `{result['transcript']}` |"
        )
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "SUMMARY.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if all(result["verdict"] == "PASS" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
