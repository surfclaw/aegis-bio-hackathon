"""Independent UART 8N1 codec + AEGIS transaction words (host side).

This module is the INDEPENDENT reference: it shares no code with the firmware.
Waveform time unit = fclk cycles (bio-sim monitor cycle counter).
"""
import aegis_const as C

BIT = C.BIT_FCLK  # fclk cycles per UART bit (560 @ 70MHz fclk / 7MHz core)


def uart_tx_events(data: bytes, start_cycle: int, bit_fclk: int = BIT):
    """Return [(cycle, level)] edges to transmit `data` (8N1, LSB-first, idle 1).

    Each byte is a full frame: start bit 0, 8 data bits LSB-first, stop bit 1.
    First event is the byte-0 start-bit falling edge at start_cycle; levels are absolute.
    """
    cells = []
    for byte in data:
        cells.append(0)  # start bit
        cells.extend((byte >> b) & 1 for b in range(8))
        cells.append(1)  # stop bit
    events = [(start_cycle, cells[0])]
    for k in range(1, len(cells)):
        if cells[k] != cells[k - 1]:
            events.append((start_cycle + k * bit_fclk, cells[k]))
    return events


def uart_tx_events_bad_stop(data: bytes, bad_index: int, start_cycle: int,
                            bit_fclk: int = BIT):
    """Like uart_tx_events but byte `bad_index` has its stop bit held low."""
    assert 0 <= bad_index < len(data)
    cells = []
    for i, byte in enumerate(data):
        cells.append(0)  # start bit
        cells.extend((byte >> b) & 1 for b in range(8))
        cells.append(1 if i != bad_index else 0)  # stop bit
    # return line to idle after two extra bit cells
    tail = 2
    cells.extend([1] * tail)
    events = [(start_cycle, cells[0])]
    for k in range(1, len(cells)):
        if cells[k] != cells[k - 1]:
            events.append((start_cycle + k * bit_fclk, cells[k]))
    return events


def decode_uart_frames(transitions, bit_fclk: int = BIT, max_frames: int = 64):
    """Decode UART frames from [(cycle, old, new)] pin transitions.

    Returns (frames, anomalies): frames = [(start_cycle, byte, ok)],
    anomalies = list of human-readable strings. Independent of firmware.
    """
    if not transitions:
        return [], []
    events = sorted(transitions)
    initial = events[0][1]  # level before first transition

    def level_at(t):
        lvl = initial
        for cyc, _old, new in events:
            if cyc > t:
                break
            lvl = new
        return lvl

    frames, anomalies = [], []
    # candidate falling edges: transition old=1 -> new=0
    fallings = [cyc for cyc, old, new in events if old == 1 and new == 0]
    pos = 0
    while pos < len(fallings) and len(frames) < max_frames:
        start = fallings[pos]
        cells = [level_at(start + k * bit_fclk + bit_fclk // 2) for k in range(10)]
        # start bit must be 0
        if cells[0] != 0:
            anomalies.append(f"falling edge at {start}: start cell not 0")
            pos += 1
            continue
        byte = 0
        for b in range(8):
            if cells[1 + b]:
                byte |= 1 << b
        stop_ok = cells[9] == 1
        frames.append((start, byte, stop_ok))
        if not stop_ok:
            anomalies.append(f"frame at {start}: byte=0x{byte:02x} stop bit low")
        # skip falling edges inside this frame's span. The next frame's start edge
        # may land up to ~half a bit before start+10*bit (firmware frame period is
        # 10*bit + small inter-byte overhead, and the observed start edge lags the
        # firmware's counter-read by a few fclk cycles), so resume half a bit early.
        limit = start + 10 * bit_fclk - bit_fclk // 2
        pos += 1
        while pos < len(fallings) and fallings[pos] < limit:
            pos += 1
    return frames, anomalies


def header_word0(op, proto, endpoint, magic=C.MAGIC):
    return ((magic & 0xFF) << 24) | ((op & 0xF) << 20) | ((proto & 0xF) << 16) | ((endpoint & 0xF) << 12)


def header_word1(txn_id, length):
    return ((txn_id & 0xFFFF) << 16) | (length & 0xFFFF)


def pack_payload(data: bytes):
    """Pack bytes LSB-first into 32-bit words (zero-padded)."""
    words = []
    for i in range(0, len(data), 4):
        chunk = data[i:i + 4].ljust(4, b"\x00")
        words.append(int.from_bytes(chunk, "little"))
    return words


def unpack_payload(words, nbytes):
    out = bytearray()
    for w in words:
        out += w.to_bytes(4, "little")
    return bytes(out[:nbytes])


def status_word(txn_id, status_code, bytes_done):
    return ((txn_id & 0xFFFF) << 16) | ((status_code & 0xFF) << 8) | (bytes_done & 0xFF)
