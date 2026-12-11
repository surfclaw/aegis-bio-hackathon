"""Deterministic lock-step client for the patched bio-sim driven protocol."""
import socket
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
sys.path.insert(0, str(ROOT / "host" / "v12"))
import spi_codec
import uart_codec
import model

STEP = 256
OUTPUT_PINS = (17, 18, 20, 21, 22, 24, 26, 27)
CANCEL_PINS = {
    worker: model.SPEC["pins"][f"{worker}_CANCEL"]
    for worker in ("UART", "SPI")
}
RESULT_WORKERS = {
    model.SPEC["banks"][f"{worker}_RESULT"]: worker
    for worker in ("UART", "SPI")
}


class DriverError(RuntimeError):
    pass


class FlowControlError(DriverError):
    pass


class DrivenClient:
    def __init__(self, sock, transcript):
        self.sock = sock
        self.reader = sock.makefile("rb")
        self.transcript = transcript
        self.cycle = 0
        self.output = None
        self.transitions = {pin: [] for pin in OUTPUT_PINS}
        greeting = self._readline()
        self._log("< " + greeting)
        if "bio-sim ready (driven)" not in greeting:
            raise DriverError(f"unexpected simulator greeting: {greeting}")
        self.output = self._get_number("gpio_out")

    def _log(self, line):
        self.transcript.write(line + "\n")
        self.transcript.flush()

    def _readline(self):
        data = self.reader.readline()
        if not data:
            raise DriverError("simulator disconnected")
        return data.decode("ascii", errors="strict").rstrip("\r\n")

    def _send(self, line):
        self._log("> " + line)
        self.sock.sendall((line + "\n").encode("ascii"))

    def _reply(self):
        while True:
            line = self._readline()
            self._log("< " + line)
            if not line.startswith("#"):
                return line

    def _exchange(self, line):
        self._send(line)
        return self._reply()

    def command_no_reply(self, line):
        self._send(line)

    def _get_number(self, signal):
        reply = self._exchange(f"get {signal}")
        fields = reply.split()
        if len(fields) != 3 or fields[0] != "val" or fields[1] != signal:
            raise DriverError(f"malformed get reply: {reply}")
        return int(fields[2], 16)

    def get(self, signal):
        return self._get_number(signal)

    def peek(self, name):
        reply = self._exchange(f"peek {name}")
        fields = reply.split()
        if len(fields) != 3 or fields[0] != "val" or fields[1] != name:
            raise DriverError(f"malformed peek reply: {reply}")
        return int(fields[2], 16)

    def poke(self, name, value):
        reply = self._exchange(f"poke {name} 0x{value & 0xFFFFFFFF:08x}")
        if reply != "ok":
            raise DriverError(f"malformed poke reply: {reply}")
        self._sample_output()

    def set_pin(self, pin, value):
        self.command_no_reply(f"set {pin} {1 if value else 0}")

    def set_cancel(self, worker, asserted):
        self.set_pin(CANCEL_PINS[worker], asserted)

    def inject(self, relative_cycle, pin, value):
        self.command_no_reply(f"inject {relative_cycle} {pin} {1 if value else 0}")

    def _sample_output(self):
        current = self._get_number("gpio_out")
        for pin in OUTPUT_PINS:
            old = (self.output >> pin) & 1
            new = (current >> pin) & 1
            if old != new:
                stamp = self.cycle
                events = self.transitions[pin]
                if events and stamp <= events[-1][0]:
                    stamp = events[-1][0] + 1
                events.append((stamp, old, new))
        self.output = current

    def run(self, cycles):
        before = {pin: len(events) for pin, events in self.transitions.items()}
        reply = self._exchange(f"run {cycles}")
        if reply != f"ran {cycles}":
            raise DriverError(f"malformed run reply: {reply}")
        self.cycle += cycles
        self._sample_output()
        return {
            pin: self.transitions[pin][before[pin]:]
            for pin in OUTPUT_PINS
        }

    def advance(self, cycles, step=STEP):
        remaining = cycles
        while remaining > 0:
            amount = min(step, remaining)
            self.run(amount)
            remaining -= amount

    def advance_until(self, predicate, max_cycles, step=STEP):
        elapsed = 0
        while not predicate(self.output) and elapsed < max_cycles:
            amount = min(step, max_cycles - elapsed)
            self.run(amount)
            elapsed += amount
        return predicate(self.output)

    def wait_pin(self, pin, value, max_cycles=2_000_000):
        return self.advance_until(
            lambda gpio: ((gpio >> pin) & 1) == value, max_cycles
        )

    def wait_done_transition(self, worker, max_cycles=2_000_000):
        pin = 17 if worker == "UART" else 27
        low_seen = ((self.output >> pin) & 1) == 0
        elapsed = 0
        while elapsed < max_cycles:
            changes = self.run(min(STEP, max_cycles - elapsed))[pin]
            for _, _, new in changes:
                if new == 0:
                    low_seen = True
                elif low_seen:
                    return True
            elapsed += min(STEP, max_cycles - elapsed)
        return False

    def fifo_level(self, bank):
        return (self.peek("sfr_flevel") >> (4 * bank)) & 0xF

    def fifo_write(self, bank, words, enforce=True):
        words = tuple(int(word) & 0xFFFFFFFF for word in words)
        if not words:
            raise ValueError("fifo_write requires at least one word")
        level = self.fifo_level(bank)
        if enforce and level + len(words) > 8:
            raise FlowControlError(
                f"bank {bank}: level {level} + write {len(words)} exceeds 8"
            )
        args = " ".join(f"0x{word:08x}" for word in words)
        reply = self._exchange(f"fifo_write {bank} {args}")
        if reply != f"wrote {bank} {len(words)}":
            raise DriverError(f"malformed fifo_write reply: {reply}")
        self._sample_output()

    def fifo_read(self, bank, count):
        reply = self._exchange(f"fifo_read {bank} {count}")
        fields = reply.split()
        if len(fields) != 3 or fields[0] != "drain":
            raise DriverError(f"malformed fifo_read reply: {reply}")
        actual = int(fields[2], 10)
        if int(fields[1], 10) != bank or actual != count:
            raise DriverError(f"requested {count} from bank {bank}, got {reply}")
        words = []
        for _ in range(count):
            sample = self._readline()
            self._log("< " + sample)
            fields = sample.split()
            if len(fields) != 2 or fields[0] != "sample":
                raise DriverError(f"malformed fifo sample: {sample}")
            words.append(int(fields[1], 16))
        return tuple(words)

    def wait_fifo_level(self, bank, count, max_cycles=2_000_000):
        elapsed = 0
        while self.fifo_level(bank) < count and elapsed < max_cycles:
            self.run(STEP)
            elapsed += STEP
        return self.fifo_level(bank) >= count

    def read_result(self, bank, count, max_cycles=2_000_000):
        if not self.wait_fifo_level(bank, count, max_cycles):
            raise DriverError(f"result bank {bank} did not reach {count} words")
        words = self.fifo_read(bank, count)
        if words and ((words[-1] >> 8) & 0xFF) == model.ERR_CANCELLED:
            worker = RESULT_WORKERS.get(bank)
            if worker is not None:
                self.set_cancel(worker, False)
        return words

    def submit(self, worker, w0, w1, w2, payload=()):
        request_bank = model.SPEC["banks"][f"{worker}_REQUEST"]
        words = (w0, w1, w2, *payload)
        self.fifo_write(request_bank, words)

    def drive_uart_rx(self, data, pin=19):
        events = uart_codec.uart_tx_events(
            bytes(data), self.cycle + 32, uart_codec.BIT
        )
        for cycle, value in events:
            self.inject(cycle - self.cycle, pin, value)

    def drive_spi_response(self, response, cancel_after_bytes=None, pin=23):
        response = bytes(response)
        bits = spi_codec.bytes_to_bits_msb(response)
        if not self.wait_pin(26, 1):
            raise DriverError("SPI READY did not assert")
        if not self.wait_pin(24, 0):
            raise DriverError("SPI CS did not assert")
        self.set_pin(pin, bits[0])
        bit_index = 1
        falling_edges = 0
        while not ((self.output >> 27) & 1):
            before = len(self.transitions[21])
            self.run(STEP)
            new_events = self.transitions[21][before:]
            for _, old, new in new_events:
                if old == 1 and new == 0:
                    falling_edges += 1
                    if bit_index < len(bits):
                        self.inject(1, pin, bits[bit_index])
                        bit_index += 1
                    if (cancel_after_bytes is not None and
                            falling_edges == cancel_after_bytes * 8):
                        self.set_cancel("SPI", True)
                        cancel_after_bytes = None
        return falling_edges

    def service_transfers(self, plans, max_cycles=2_000_000, wait_for=()):
        workers = tuple(dict.fromkeys((*plans, *wait_for)))
        started = {worker: False for worker in plans}
        cancelled = {worker: False for worker in plans}
        done_low_seen = {
            worker: ((self.output >> (17 if worker == "UART" else 27)) & 1) == 0
            for worker in workers
        }
        done_complete = {worker: False for worker in workers}
        rx_start = {}
        spi_bits = {
            worker: spi_codec.bytes_to_bits_msb(bytes(plan.get("miso", b"")))
            for worker, plan in plans.items() if worker == "SPI"
        }
        spi_bit_index = {worker: 0 for worker in spi_bits}
        spi_falls = {worker: 0 for worker in spi_bits}
        initial_cycle = self.cycle

        while not all(done_complete.values()):
            if self.cycle - initial_cycle >= max_cycles:
                raise DriverError("transfer did not finish before cycle limit")
            changes = self.run(min(STEP, max_cycles - (self.cycle - initial_cycle)))
            for worker in workers:
                done_pin = 17 if worker == "UART" else 27
                for _, _, new in changes[done_pin]:
                    if new == 0:
                        done_low_seen[worker] = True
                    elif done_low_seen[worker]:
                        done_complete[worker] = True
                if worker not in plans:
                    if (not done_complete[worker] and
                            ((self.output >> done_pin) & 1) and
                            self.fifo_level(model.SPEC["banks"][f"{worker}_RESULT"])):
                        done_complete[worker] = True
                    continue
                plan = plans[worker]
                if worker == "UART":
                    if not started[worker] and ((self.output >> 18) & 1):
                        started[worker] = True
                        rx_start[worker] = self.cycle
                        if plan.get("rx") is not None:
                            rx = plan["rx"]
                            cancel_after = plan.get("cancel_after_bytes")
                            if cancel_after is not None:
                                rx = rx[:cancel_after + 1]
                            self.drive_uart_rx(rx)
                    cancel_after = plan.get("cancel_after_bytes")
                    if (cancel_after is not None and not cancelled[worker] and
                            worker in rx_start and
                            self.cycle - rx_start[worker] >=
                            cancel_after * 10 * uart_codec.BIT + uart_codec.BIT // 2):
                        self.set_cancel("UART", True)
                        cancelled[worker] = True
                else:
                    bits = spi_bits[worker]
                    if not started[worker] and ((self.output >> 24) & 1) == 0:
                        if not ((self.output >> 26) & 1):
                            raise DriverError("SPI CS asserted before READY")
                        started[worker] = True
                        self.set_pin(23, bits[0])
                        spi_bit_index[worker] = 1
                    if started[worker]:
                        for _, old, new in changes[21]:
                            if old == 1 and new == 0:
                                spi_falls[worker] += 1
                                if spi_bit_index[worker] < len(bits):
                                    self.inject(1, 23, bits[spi_bit_index[worker]])
                                    spi_bit_index[worker] += 1
                                cancel_after = plan.get("cancel_after_bytes")
                                if (cancel_after is not None and
                                        not cancelled[worker] and
                                        spi_falls[worker] == cancel_after * 8):
                                    self.set_cancel("SPI", True)
                                    cancelled[worker] = True
        return self.cycle - initial_cycle

    def restart_core(self, core):
        mask = 1 << core
        enabled = self.peek("sfr_ctrl") & 0xF
        self.poke("sfr_ctrl", (enabled | mask) | (mask << 4) | (mask << 8))

    def restart_core_and_clear(self, core, request_bank, result_bank):
        self.restart_core(core)
        self.poke("sfr_fifo_clr", (1 << request_bank) | (1 << result_bank))

    def stop(self):
        try:
            self._send("stop")
        finally:
            self.sock.shutdown(socket.SHUT_RDWR)
            self.sock.close()
